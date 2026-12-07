"""preview 接口：只读、行数预估、字段冲突与阻断清单。"""
from __future__ import annotations

import uuid
from datetime import date

from tests.factories import add_full_set, make_company
from tests.support import row_counts, snapshot

MASTER_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
DUP1_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000002")
DUP2_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000003")


def _seed_three(db):
    master = make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP1_ID)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", None, company_id=DUP2_ID)
    add_full_set(db, master, contacts=2, primary=1, membership_window=(date(2027, 1, 1), date(2027, 3, 31)))
    add_full_set(db, dup1, contacts=1, primary=1, membership_window=(date(2027, 4, 1), date(2027, 6, 30)))
    add_full_set(db, dup2, contacts=3, primary=2, membership_window=(date(2027, 7, 1), date(2027, 9, 30)))
    db.commit()
    return master, dup1, dup2


def test_preview_is_read_only_and_reports_rows(db, client):
    master, dup1, dup2 = _seed_three(db)
    before = snapshot(db)
    response = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)]},
    )
    assert response.status_code == 200
    payload = response.json()
    after = snapshot(db)
    assert payload["dry_run"] is True
    assert payload["can_merge"] is True
    assert payload["rows_to_migrate"] == row_counts(db, [DUP1_ID, DUP2_ID])
    assert payload["total_rows_to_migrate"] == sum(payload["rows_to_migrate"].values())
    assert payload["rows_to_migrate"]["contacts"] == 4
    assert payload["contacts_primary_to_demote"] == 3
    assert before == after  # preview 不写库


def test_preview_reports_field_conflicts(db, client):
    make_company(
        db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID,
        address="北京市朝阳区虚构路 9 号", industry="企业服务",
    )
    make_company(
        db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP1_ID,
        address="北京市海淀区虚构路 1 号", industry="数字科技",
    )
    db.commit()

    response = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)]},
    )
    assert response.status_code == 200
    payload = response.json()
    conflicts = {item["field"]: item for item in payload["field_conflicts"]}
    assert "address" in conflicts and "industry" in conflicts
    assert conflicts["address"]["default_source_id"] == str(MASTER_ID)  # 主记录非空 → 默认取主记录
    assert payload["resolved_fields"]["address"]["value"] == "北京市朝阳区虚构路 9 号"
    assert payload["resolved_fields"]["address"]["rule"] == "master_value"


def test_preview_falls_back_to_first_non_empty_when_master_empty(db, client):
    make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID, address=None)
    make_company(db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP1_ID, address="北京市海淀区虚构路 1 号")
    db.commit()

    payload = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)]},
    ).json()
    assert payload["resolved_fields"]["address"]["value"] == "北京市海淀区虚构路 1 号"
    assert payload["resolved_fields"]["address"]["rule"] == "first_non_empty"
    assert payload["resolved_fields"]["address"]["source_id"] == str(DUP1_ID)


def test_preview_lists_blockers_without_raising(db, client):
    make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", "91310115MA1DEMO334", company_id=DUP1_ID)
    db.commit()

    response = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)]},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["can_merge"] is False
    assert [blocker["code"] for blocker in payload["blockers"]] == ["CRM_MERGE_USCC_CONFLICT"]


def test_preview_unknown_master_returns_404(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=DUP1_ID)
    db.commit()
    response = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)]},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "CRM_MERGE_NOT_FOUND"