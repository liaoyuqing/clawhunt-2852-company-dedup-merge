"""7 张 company_id 关联表：合并时统一改指主记录。

金额一律以「分」存整数（*_cents），时间用带时区的时间戳。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from crm.models.base import AuditMixin, Base, TenantMixin, UUIDPrimaryKeyMixin


class _CompanyChild(UUIDPrimaryKeyMixin, TenantMixin, AuditMixin):
    """所有关联表的公共部分：指向企业的外键 + 租户 + 审计字段。"""

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )


class Contact(_CompanyChild, Base):
    __tablename__ = "contacts"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # primary / staff：合并时只保留主记录企业原有的 primary。
    contact_level: Mapped[str] = mapped_column(String(16), nullable=False, default="staff")


class Membership(_CompanyChild, Base):
    __tablename__ = "memberships"

    plan_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    seats: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class Interaction(_CompanyChild, Base):
    __tablename__ = "interactions"

    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Lead(_CompanyChild, Base):
    __tablename__ = "leads"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")


class Opportunity(_CompanyChild, Base):
    __tablename__ = "opportunities"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expected_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Contract(_CompanyChild, Base):
    __tablename__ = "contracts"

    contract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="signed")
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    signed_on: Mapped[date] = mapped_column(Date, nullable=False)


class PaymentPlan(_CompanyChild, Base):
    __tablename__ = "payment_plans"

    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contracts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="planned")
