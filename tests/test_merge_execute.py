"""AC2：合并 1 主 2 从后 7 张表全部改指主记录，preview 预估 = 实际迁移。"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select

from crm import audit
from crm.models import Company, Contact
from tests.factories import add_contact, add_full_set, make_company
from tests.support import row_counts, total_row_counts

MASTER_ID = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000001")
DUP1_ID = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")
DUP2_ID = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000003")


def _seed(db):
    master = make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID, industry="企业服务")
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP1_ID, industry="数字科技")
    dup2 = make_company(db, "华夏智联数字科技产业发展有限公司", None, company_id=DUP2_ID)
    expected = {}
    expected["master"] = add_full_set(db, master, contacts=2, primary=1, membership_window=(date(2027, 1, 1), date(2027, 3, 31)))
    expected["dup1"] = add_full_set(db, dup1, contacts=1, primary=1, membership_window=(date(2027, 4, 1), date(2027, 6, 30)))
    expected["dup2"] = add_full_set(db, dup2, contacts=3, primary=2, membership_window=(date(2027, 7, 1), date(2027, 9, 30)))
    db.commit()
    return master, dup1, dup2, expected


def test_merge_moves_rows_of_all_seven_tables_and_preview_matches(db, client):
    master, dup1, dup2, expected = _seed(db)
    dup_ids = [DUP1_ID, DUP2_ID]
    total_before = total_row_counts(db)

    preview = client.post(
        "/api/crm/companies/merge/preview",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(item) for item in dup_ids]},
    ).json()
    assert preview["can_merge"] is True

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(item) for item in dup_ids], "confirm": True},
    )
    assert response.status_code == 200
    payload = response.json()

    assert payload["rows_migrated"] == preview["rows_to_migrate"]
    assert payload["total_rows_migrated"] == preview["total_rows_to_migrate"]

    db.expire_all()
    # 7 张表中仍指向从记录的行数为 0。
    assert row_counts(db, dup_ids) == {key: 0 for key in preview["rows_to_migrate"]}
    # 主记录行数 = 三家之和。
    master_counts = row_counts(db, [MASTER_ID])
    for table in preview["rows_to_migrate"]:
        assert master_counts[table] == expected["master"][table] + expected["dup1"][table] + expected["dup2"][table]
    assert total_before == total_row_counts(db)

    duplicates = db.execute(select(Company).where(Company.id.in_(dup_ids))).scalars().all()
    assert {item.merged_into_id for item in duplicates} == {MASTER_ID}
    assert all(item.deleted_at is not None for item in duplicates)
    master_row = db.get(Company, MASTER_ID)
    assert master_row.merged_into_id is None and master_row.deleted_at is None


def test_merge_applies_field_choices_and_default_fill(db, client):
    master = make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID, address=None, industry="企业服务")
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP1_ID, address="北京市海淀区虚构路 1 号", industry=None)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", None, company_id=DUP2_ID, address="上海市浦东新区样例路 2 号")
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={
            "master_id": str(MASTER_ID),
            "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)],
            "field_choices": {"address": str(DUP2_ID)},
            "confirm": True,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    db.expire_all()
    master_row = db.get(Company, MASTER_ID)
    assert master_row.address == "上海市浦东新区样例路 2 号"   # 显式选择优先
    assert master_row.industry == "企业服务"                   # 未指定 → 主记录值
    assert payload["field_sources"]["address"]["rule"] == "field_choices"
    assert payload["field_sources"]["industry"]["rule"] == "master_value"


def test_merge_name_choice_updates_core_name(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联数字科技产业发展有限公司", company_id=DUP1_ID)
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={
            "master_id": str(MASTER_ID),
            "duplicate_ids": [str(DUP1_ID)],
            "field_choices": {"name": str(DUP1_ID)},
            "confirm": True,
        },
    )
    assert response.status_code == 200
    db.expire_all()
    master_row = db.get(Company, MASTER_ID)
    assert master_row.name == "华夏智联数字科技产业发展有限公司"
    assert master_row.core_name == "华夏智联数字科技产业发展"


def test_merge_demotes_duplicate_primary_contacts(db, client):
    master = make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", company_id=DUP2_ID)
    add_contact(db, master, "主记录主联系人", level="primary")
    add_contact(db, dup1, "从记录主联系人甲", level="primary")
    add_contact(db, dup1, "从记录员工甲", level="staff")
    add_contact(db, dup2, "从记录主联系人乙", level="primary")
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)], "confirm": True},
    )
    assert response.status_code == 200
    assert response.json()["demoted_primary_contacts"] == 2

    db.expire_all()
    contacts = db.execute(select(Contact).where(Contact.company_id == MASTER_ID).order_by(Contact.name)).scalars().all()
    assert len(contacts) == 4
    primaries = [item.name for item in contacts if item.contact_level == "primary"]
    assert primaries == ["主记录主联系人"]


def test_merge_keeps_single_duplicate_primary_when_master_has_none(db, client):
    """主记录没有 primary、某个从记录只有一位 primary 时不降级，合并后仍有 1 位。"""
    master = make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", company_id=DUP2_ID)
    add_contact(db, dup1, "从记录唯一主联系人", level="primary")
    add_contact(db, dup1, "从记录员工甲", level="staff")
    add_contact(db, dup2, "从记录员工乙", level="staff")
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)], "confirm": True},
    )
    assert response.status_code == 200
    assert response.json()["demoted_primary_contacts"] == 0

    db.expire_all()
    contacts = db.execute(select(Contact).where(Contact.company_id == MASTER_ID)).scalars().all()
    primaries = [item.name for item in contacts if item.contact_level == "primary"]
    assert primaries == ["从记录唯一主联系人"]


def test_merge_keeps_master_primary_when_duplicates_have_many(db, client):
    """主记录有 primary、从记录有多名 primary 时，保留主记录原 primary，其余降 staff。"""
    master = make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", company_id=DUP2_ID)
    add_contact(db, master, "主记录原主联系人", level="primary")
    add_contact(db, dup1, "从记录主联系人甲", level="primary")
    add_contact(db, dup1, "从记录主联系人乙", level="primary")
    add_contact(db, dup2, "从记录主联系人丙", level="primary")
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)], "confirm": True},
    )
    assert response.status_code == 200
    assert response.json()["demoted_primary_contacts"] == 3

    db.expire_all()
    contacts = db.execute(select(Contact).where(Contact.company_id == MASTER_ID)).scalars().all()
    primaries = [item.name for item in contacts if item.contact_level == "primary"]
    assert primaries == ["主记录原主联系人"]


def test_merge_without_any_master_primary_keeps_lowest_contact_id(db, client):
    """主记录与各从记录都没有 primary 之外的锚点时，按 contact.id 升序保留第一位。"""
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    dup1 = make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    dup2 = make_company(db, "华夏智联（上海）股份有限公司", company_id=DUP2_ID)
    first = add_contact(db, dup1, "候选主联系人甲", level="primary")
    second = add_contact(db, dup2, "候选主联系人乙", level="primary")
    expected = min(first, second, key=lambda item: item.id)
    db.commit()

    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID), str(DUP2_ID)], "confirm": True},
    )
    assert response.status_code == 200
    assert response.json()["demoted_primary_contacts"] == 1

    db.expire_all()
    contacts = db.execute(select(Contact).where(Contact.company_id == MASTER_ID)).scalars().all()
    primaries = [item.name for item in contacts if item.contact_level == "primary"]
    assert primaries == [expected.name]


def test_merge_requires_confirm_true(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.commit()
    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": False},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CRM_MERGE_CONFIRM_REQUIRED"


def test_merge_calls_record_change_with_merge_action(db, client, monkeypatch):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.commit()

    captured = []

    def fake_record_change(session, **kwargs):
        captured.append(kwargs)

    monkeypatch.setattr(audit, "record_change", fake_record_change)
    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP1_ID)], "confirm": True},
    )
    assert response.status_code == 200
    assert captured and captured[0]["action"] == "merge"
    assert captured[0]["entity_id"] == MASTER_ID


def test_merge_rejects_more_than_five_duplicates(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    db.commit()
    response = client.post(
        "/api/crm/companies/merge",
        json={
            "master_id": str(MASTER_ID),
            "duplicate_ids": [str(uuid.uuid4()) for _ in range(6)],
            "confirm": True,
        },
    )
    assert response.status_code == 422  # pydantic 校验 duplicate_ids 1–5


def test_merge_rejects_master_in_duplicate_ids(db, client):
    make_company(db, "华夏智联科技有限公司", company_id=MASTER_ID)
    make_company(db, "华夏智联（北京）股份有限公司", company_id=DUP1_ID)
    db.commit()
    response = client.post(
        "/api/crm/companies/merge",
        json={"master_id": str(MASTER_ID), "duplicate_ids": [str(MASTER_ID), str(DUP1_ID)], "confirm": True},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CRM_MERGE_INVALID_REQUEST"
