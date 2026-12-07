"""测试断言辅助：行数统计与数据库快照对比。"""
from __future__ import annotations

import uuid
from typing import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crm.models import COMPANY_RELATED_MODELS, Company


def row_counts(session: Session, company_ids: Sequence[uuid.UUID]) -> dict[str, int]:
    ids = list(company_ids)
    return {
        model.__tablename__: int(
            session.execute(
                select(func.count()).select_from(model).where(model.company_id.in_(ids))
            ).scalar_one()
        )
        for model in COMPANY_RELATED_MODELS
    }


def total_row_counts(session: Session) -> dict[str, int]:
    return {
        model.__tablename__: int(session.execute(select(func.count()).select_from(model)).scalar_one())
        for model in COMPANY_RELATED_MODELS
    }


def snapshot(session: Session) -> dict:
    session.expire_all()
    companies = [
        (
            str(company.id),
            company.name,
            company.core_name,
            company.uscc,
            company.address,
            company.industry,
            company.website,
            str(company.merged_into_id) if company.merged_into_id else None,
            company.deleted_at.isoformat() if company.deleted_at else None,
        )
        for company in session.execute(select(Company).order_by(Company.id)).scalars().all()
    ]
    return {"companies": companies, "row_totals": total_row_counts(session)}


def merged_ids(session: Session) -> list[str]:
    return [
        str(company.id)
        for company in session.execute(
            select(Company).where(Company.merged_into_id.is_not(None)).order_by(Company.id)
        ).scalars()
    ]
