"""测试数据工厂：全部为虚构企业、虚构联系人。"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from crm.core.config import FALLBACK_ACTOR_ID, FALLBACK_ORG_ID, FALLBACK_SITE_ID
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


def make_company(
    session: Session,
    name: str,
    uscc: str | None = None,
    *,
    company_id: uuid.UUID | None = None,
    address: str | None = None,
    industry: str | None = None,
    org_id: uuid.UUID = ORG,
) -> Company:
    company = Company(
        id=company_id or uuid.uuid4(),
        name=name,
        uscc=uscc,
        address=address,
        industry=industry,
        org_id=org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(company)
    session.flush()
    return company


def add_contact(session: Session, company: Company, name: str, level: str = "staff") -> Contact:
    contact = Contact(
        company_id=company.id,
        name=name,
        contact_level=level,
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(contact)
    session.flush()
    return contact


def add_membership(
    session: Session,
    company: Company,
    *,
    start: date,
    end: date,
    plan: str = "产业会员年卡",
    status: str = "active",
) -> Membership:
    membership = Membership(
        company_id=company.id,
        plan_name=plan,
        status=status,
        start_date=start,
        end_date=end,
        seats=2,
        amount_cents=12_800_000,
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(membership)
    session.flush()
    return membership


def add_interaction(session: Session, company: Company) -> Interaction:
    row = Interaction(
        company_id=company.id,
        channel="visit",
        subject="走访记录（虚构）",
        occurred_at=datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc),
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(row)
    session.flush()
    return row


def add_lead(session: Session, company: Company) -> Lead:
    row = Lead(
        company_id=company.id,
        title="资源对接待跟进（虚构）",
        source="event",
        status="new",
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(row)
    session.flush()
    return row


def add_opportunity(session: Session, company: Company) -> Opportunity:
    row = Opportunity(
        company_id=company.id,
        title="会员升级商机（虚构）",
        stage="proposal",
        amount_cents=3_600_000,
        expected_close_date=date(2027, 5, 31),
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(row)
    session.flush()
    return row


def add_contract(session: Session, company: Company, contract_no: str | None = None) -> Contract:
    row = Contract(
        company_id=company.id,
        contract_no=contract_no or ("HT-" + uuid.uuid4().hex[:8].upper()),
        status="signed",
        amount_cents=9_900_000,
        signed_on=date(2026, 12, 1),
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(row)
    session.flush()
    return row


def add_payment_plan(session: Session, company: Company, contract: Contract | None = None) -> PaymentPlan:
    row = PaymentPlan(
        company_id=company.id,
        contract_id=contract.id if contract else None,
        seq=1,
        amount_cents=3_300_000,
        due_date=date(2027, 2, 15),
        status="planned",
        org_id=company.org_id,
        site_id=SITE,
        created_by=ACTOR,
    )
    session.add(row)
    session.flush()
    return row


def add_full_set(session: Session, company: Company, *, contacts: int = 2, primary: int = 1, membership_window=None):
    """给企业挂上 7 张表各若干行，返回各表行数。"""
    for index in range(contacts):
        level = "primary" if index < primary else "staff"
        add_contact(session, company, "联系人" + str(index + 1), level=level)
    if membership_window is not None:
        add_membership(session, company, start=membership_window[0], end=membership_window[1])
    add_interaction(session, company)
    add_lead(session, company)
    add_opportunity(session, company)
    contract = add_contract(session, company)
    add_payment_plan(session, company, contract)
    return {
        "contacts": contacts,
        "memberships": 1 if membership_window is not None else 0,
        "interactions": 1,
        "leads": 1,
        "opportunities": 1,
        "contracts": 1,
        "payment_plans": 1,
    }
