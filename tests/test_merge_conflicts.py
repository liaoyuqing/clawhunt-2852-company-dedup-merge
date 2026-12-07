"""AC4 与阻断规则：uscc 冲突、会籍重叠、已合并、权限、事务零写入。"""
from __future__ import annotations

import uuid
from datetime import date

import pytest
import sqlalchemy
from sqlalchemy import update

from crm.core.config import FALLBACK_ACTOR_ID, FALLBACK_ORG_ID
from crm.models import Company
from crm.services.merge import MergeError, merge
from tests.factories import add_membership, make_company
from tests.support import snapshot

MASTER_ID = uuid.UUID("cccccccc-0000-4000-8000-000000000001")
DUP1_ID = uuid.UUID("cccccccc-0000-4000-8000-000000000002")
DUP2_ID = uuid.UUID("cccccccc-0000-4000-8000-000000000003")


def test_ac4_uscc_conflict_returns_409_and_writes_nothing(db, client):
    make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", "91310115MA1DEMO334", company_id=DUP1_ID)
    db.commit()
    before = snapshot(db)

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True},
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "CRM_MERGE_USCC_CONFLICT"
    assert detail["uscc_by_company"][str(MASTER_ID)] == "91110101MA01DEMO1X"
    assert detail["uscc_by_company"][str(DUP1_ID)] == "91310115MA1DEMO334"
    assert snapshot(db) == before  # 数据库无任何改动


def test_ac4_uscc_conflict_blocks_at_service_level(db):
    make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", "91310115MA1DEMO334", company_id=DUP1_ID)
    db.commit()

    with pytest.raises(MergeError) as excinfo:
        with db.begin():
            merge(
                db,
                master_id=MASTER_ID,
                duplicate_ids=[DUP1_ID],
                org_id=FALLBACK_ORG_ID,
                actor_id=FALLBACK_ACTOR_ID,
                confirm=True,
            )
    assert excinfo.value.code == "CRM_MERGE_USCC_CONFLICT"
    assert excinfo.value.status_code == 409


def test_membership_overlap_returns_409_with_conflicts(db, client):
    master = make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    add_membership(db, master, start=date(2027, 1, 1), end=date(2027, 12, 31))
    add_membership(db, dup1, start=date(2027, 6, 1), end=date(2028, 5, 31))
    db.commit()
    before = snapshot(db)

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True},
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "CRM_MERGE_MEMBERSHIP_OVERLAP"
    assert detail["conflicts"][0]["overlap_start"] == "2027-06-01"
    assert detail["conflicts"][0]["overlap_end"] == "2027-12-31"
    assert snapshot(db) == before


def test_already_merged_duplicate_returns_409(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.execute(update(Company).where(Company.id == DUP1_ID).values(merged_into_id=MASTER_ID))
    db.commit()
    before = snapshot(db)

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "CRM_MERGE_CONFLICT"
    assert snapshot(db) == before


def test_second_identical_request_returns_409(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.commit()
    body = {"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True}

    assert client.post("/api/crm/companies/merge", json=body).status_code == 200
    second = client.post("/api/crm/companies/merge", json=body)
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "CRM_MERGE_CONFLICT"


def test_merge_requires_merge_permission(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True},
        headers={"X-Permissions": "crm.company.read,crm.company.write"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "CRM_FORBIDDEN"
    assert response.json()["detail"]["required_permission"] == "crm.company.merge"


def test_merge_unknown_ids_return_404(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    db.commit()
    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(uuid.uuid4())], "confirm": True},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "CRM_MERGE_NOT_FOUND"
