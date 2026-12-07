"""初始表结构：企业主档 + 7 张关联表 + pg_trgm 扩展与核心名 GIN 索引。

Revision ID: 0001_initial
Revises:
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", UUID, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def _tenant_columns() -> list[sa.Column]:
    return [
        sa.Column("org_id", UUID, nullable=False),
        sa.Column("site_id", UUID, nullable=False),
    ]


def upgrade() -> None:
    # 相似度评分依赖 pg_trgm，扩展在库级别创建一次。
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "companies",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("core_name", sa.String(255), nullable=False),
        sa.Column("uscc", sa.String(32), nullable=True),
        sa.Column("address", sa.String(255), nullable=True),
        sa.Column("industry", sa.String(64), nullable=True),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("merged_into_id", UUID, nullable=True),
        sa.ForeignKeyConstraint(["merged_into_id"], ["companies.id"], name="fk_companies_merged_into_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_companies"),
    )
    op.create_index("ix_companies_org_id", "companies", ["org_id"])
    op.create_index("ix_companies_site_id", "companies", ["site_id"])
    op.create_index("ix_companies_merged_into_id", "companies", ["merged_into_id"])
    op.create_index("ix_companies_org_deleted", "companies", ["org_id", "deleted_at"])
    op.create_index(
        "ix_companies_core_name_trgm",
        "companies",
        ["core_name"],
        postgresql_using="gin",
        postgresql_ops={"core_name": "gin_trgm_ops"},
    )

    op.create_table(
        "contacts",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("title", sa.String(120), nullable=True),
        sa.Column("contact_level", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_contacts_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_contacts"),
    )
    op.create_index("ix_contacts_org_id", "contacts", ["org_id"])
    op.create_index("ix_contacts_site_id", "contacts", ["site_id"])
    op.create_index("ix_contacts_company_id", "contacts", ["company_id"])

    op.create_table(
        "memberships",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("plan_name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_memberships_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
    )
    op.create_index("ix_memberships_org_id", "memberships", ["org_id"])
    op.create_index("ix_memberships_site_id", "memberships", ["site_id"])
    op.create_index("ix_memberships_company_id", "memberships", ["company_id"])

    op.create_table(
        "interactions",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_interactions_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_interactions"),
    )
    op.create_index("ix_interactions_org_id", "interactions", ["org_id"])
    op.create_index("ix_interactions_site_id", "interactions", ["site_id"])
    op.create_index("ix_interactions_company_id", "interactions", ["company_id"])

    op.create_table(
        "leads",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_leads_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_leads"),
    )
    op.create_index("ix_leads_org_id", "leads", ["org_id"])
    op.create_index("ix_leads_site_id", "leads", ["site_id"])
    op.create_index("ix_leads_company_id", "leads", ["company_id"])

    op.create_table(
        "opportunities",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_opportunities_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_opportunities"),
    )
    op.create_index("ix_opportunities_org_id", "opportunities", ["org_id"])
    op.create_index("ix_opportunities_site_id", "opportunities", ["site_id"])
    op.create_index("ix_opportunities_company_id", "opportunities", ["company_id"])

    op.create_table(
        "contracts",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("contract_no", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("signed_on", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_contracts_company_id_companies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_contracts"),
    )
    op.create_index("ix_contracts_org_id", "contracts", ["org_id"])
    op.create_index("ix_contracts_site_id", "contracts", ["site_id"])
    op.create_index("ix_contracts_company_id", "contracts", ["company_id"])

    op.create_table(
        "payment_plans",
        sa.Column("id", UUID, primary_key=True),
        *_tenant_columns(),
        *_audit_columns(),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("contract_id", UUID, nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_payment_plans_company_id_companies", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["contract_id"], ["contracts.id"], name="fk_payment_plans_contract_id_contracts", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_payment_plans"),
    )
    op.create_index("ix_payment_plans_org_id", "payment_plans", ["org_id"])
    op.create_index("ix_payment_plans_site_id", "payment_plans", ["site_id"])
    op.create_index("ix_payment_plans_company_id", "payment_plans", ["company_id"])
    op.create_index("ix_payment_plans_contract_id", "payment_plans", ["contract_id"])


def downgrade() -> None:
    op.drop_table("payment_plans")
    op.drop_table("contracts")
    op.drop_table("opportunities")
    op.drop_table("leads")
    op.drop_table("interactions")
    op.drop_table("memberships")
    op.drop_table("contacts")
    op.drop_table("companies")
