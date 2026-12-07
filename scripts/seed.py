"""写入演示数据（全部为虚构企业、虚构联系人）。

用法：
    python -m scripts.seed

前置：DATABASE_URL 指向已执行 alembic upgrade head 的库。
脚本会先清空 8 张业务表再写入，仅用于本地演示库。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import delete, func, select

from crm.core.config import FALLBACK_ACTOR_ID, FALLBACK_ORG_ID, FALLBACK_SITE_ID
from crm.core.db import SessionLocal
from crm.models import (
    Company,
    Contact,
    Contract,
    Interaction,
    Lead,
    Membership,
    Opportunity,
    PaymentPlan,
)

ORG = FALLBACK_ORG_ID
SITE = FALLBACK_SITE_ID
ACTOR = FALLBACK_ACTOR_ID

MASTER_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
DUP_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000002")
DUP2_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000003")
SIM_A_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000004")
SIM_B_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000005")
UNRELATED_ID = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000006")

COMPANIES = [
    (MASTER_ID, "华夏智联科技有限公司", "91110101MA01DEMO1X", "北京市朝阳区虚构路 9 号", "企业服务"),
    (DUP_ID, "华夏智联科技（北京）股份有限公司", "91110101MA01DEMO1X", "北京市海淀区虚构路 1 号", "数字科技"),
    (DUP2_ID, "华夏智联科技产业发展有限公司", None, None, None),
    (SIM_A_ID, "华夏智联数字科技产业园发展有限公司", None, None, None),
    (SIM_B_ID, "华夏智联数字科技产业园研究院有限公司", None, None, None),
    (UNRELATED_ID, "鼎盛嘉禾贸易有限公司", "91310115MA1DEMO334", None, "贸易"),
]

MEMBERSHIPS = {
    MASTER_ID: (date(2027, 1, 1), date(2027, 3, 31)),
    DUP_ID: (date(2027, 4, 1), date(2027, 6, 30)),
    DUP2_ID: (date(2027, 7, 1), date(2027, 9, 30)),
}


def main() -> None:
    with SessionLocal() as session:
        for model in (PaymentPlan, Contract, Opportunity, Lead, Interaction, Membership, Contact, Company):
            session.execute(delete(model))

        rows: dict[uuid.UUID, Company] = {}
        for company_id, name, uscc, address, industry in COMPANIES:
            company = Company(
                id=company_id,
                name=name,
                uscc=uscc,
                address=address,
                industry=industry,
                org_id=ORG,
                site_id=SITE,
                created_by=ACTOR,
            )
            session.add(company)
            rows[company_id] = company
        session.flush()

        for index, company_id in enumerate((MASTER_ID, DUP_ID, DUP2_ID)):
            session.add(
                Contact(
                    company_id=company_id,
                    name="联系人" + str(index + 1),
                    contact_level="primary" if index == 0 else "staff",
                    org_id=ORG,
                    site_id=SITE,
                    created_by=ACTOR,
                )
            )
        for company_id, (start, end) in MEMBERSHIPS.items():
            session.add(
                Membership(
                    company_id=company_id,
                    plan_name="产业会员年卡",
                    status="active",
                    start_date=start,
                    end_date=end,
                    seats=2,
                    amount_cents=12_800_000,
                    org_id=ORG,
                    site_id=SITE,
                    created_by=ACTOR,
                )
            )
        session.add(
            Interaction(
                company_id=MASTER_ID,
                channel="visit",
                subject="走访记录（虚构）",
                occurred_at=datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc),
                org_id=ORG,
                site_id=SITE,
                created_by=ACTOR,
            )
        )
        session.add(
            Lead(
                company_id=DUP_ID,
                title="资源对接待跟进（虚构）",
                source="event",
                status="new",
                org_id=ORG,
                site_id=SITE,
                created_by=ACTOR,
            )
        )
        session.add(
            Opportunity(
                company_id=DUP2_ID,
                title="会员升级商机（虚构）",
                stage="proposal",
                amount_cents=3_600_000,
                expected_close_date=date(2027, 5, 31),
                org_id=ORG,
                site_id=SITE,
                created_by=ACTOR,
            )
        )
        contract = Contract(
            company_id=MASTER_ID,
            contract_no="HT-DEMO0001",
            status="signed",
            amount_cents=9_900_000,
            signed_on=date(2026, 12, 1),
            org_id=ORG,
            site_id=SITE,
            created_by=ACTOR,
        )
        session.add(contract)
        session.flush()
        session.add(
            PaymentPlan(
                company_id=MASTER_ID,
                contract_id=contract.id,
                seq=1,
                amount_cents=3_300_000,
                due_date=date(2027, 2, 15),
                status="planned",
                org_id=ORG,
                site_id=SITE,
                created_by=ACTOR,
            )
        )
        session.commit()

        print("演示数据已写入：")
        for model in (Company, Contact, Membership, Interaction, Lead, Opportunity, Contract, PaymentPlan):
            count = session.execute(select(func.count()).select_from(model)).scalar_one()
            print("  " + model.__tablename__.ljust(14) + str(count))
        print("master_id     = " + str(MASTER_ID))
        print("duplicate_ids = " + str(DUP_ID) + ", " + str(DUP2_ID))


if __name__ == "__main__":
    main()
