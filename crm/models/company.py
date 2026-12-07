"""企业主档：name 与规范化核心名 core_name 同时落库，供 pg_trgm 相似度检索。"""
from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, validates

from crm.dedup.normalize import normalize_core_name
from crm.models.base import AuditMixin, Base, TenantMixin, UUIDPrimaryKeyMixin


class Company(UUIDPrimaryKeyMixin, TenantMixin, AuditMixin, Base):
    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    core_name: Mapped[str] = mapped_column(String(255), nullable=False)
    uscc: Mapped[str | None] = mapped_column(String(32), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(64), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 被合并指向的主记录；非空即表示本记录已并入他人。
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    __table_args__ = (
        # core_name 的 pg_trgm GIN 索引：支持 % / similarity() 的相似检索。
        Index(
            "ix_companies_core_name_trgm",
            "core_name",
            postgresql_using="gin",
            postgresql_ops={"core_name": "gin_trgm_ops"},
        ),
        Index("ix_companies_org_deleted", "org_id", "deleted_at"),
    )

    @validates("name")
    def _keep_core_name_in_sync(self, _key: str, value: str) -> str:
        """name 一变就重算 core_name，避免出现未经规范化的核心名。"""
        self.core_name = normalize_core_name(value)
        return value
