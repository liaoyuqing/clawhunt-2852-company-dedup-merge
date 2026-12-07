"""企业查重 / 重复识别 / 合并预览 / 合并 四个接口。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from crm.api.deps import get_actor, get_session, require_permission, search_options
from crm.api.schemas import (
    Candidate,
    CompanyBrief,
    CompanyDuplicatesResponse,
    DuplicateCheckRequest,
    DuplicateCheckResponse,
    MergePreviewRequest,
    MergePreviewResponse,
    MergeRequest,
    MergeResponse,
)
from crm.core.iam import ActorContext, MERGE_PERMISSION, READ_PERMISSION
from crm.dedup.company import find_duplicates, find_duplicates_for_company, normalize_core_name
from crm.models import Company
from crm.services import merge as merge_service

router = APIRouter(prefix="/api/crm/companies", tags=["crm-companies"])


def _to_candidates(hits) -> list[Candidate]:
    return [Candidate(**hit.as_dict()) for hit in hits]


@router.post("/duplicate-check", response_model=DuplicateCheckResponse)
def duplicate_check(
    payload: DuplicateCheckRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_permission(READ_PERMISSION)),
) -> DuplicateCheckResponse:
    """新建企业前的查重提示。"""
    options = search_options()
    hits = find_duplicates(
        session,
        name=payload.name,
        uscc=payload.uscc,
        org_id=actor.org_id,
        exclude_company_id=payload.exclude_company_id,
        limit=options["limit"],
        threshold=options["threshold"],
    )
    core_name = normalize_core_name(payload.name)
    return DuplicateCheckResponse(
        query={
            "name": payload.name,
            "core_name": core_name,
            "uscc": (payload.uscc or "").strip().upper() or None,
        },
        candidates=_to_candidates(hits),
        total=len(hits),
        limit=options["limit"],
    )


@router.post("/merge/preview", response_model=MergePreviewResponse)
def merge_preview(
    payload: MergePreviewRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_permission(MERGE_PERMISSION)),
) -> MergePreviewResponse:
    """合并预览：返回各表将迁移的行数、字段冲突与阻断条件，不写库。"""
    result = merge_service.preview_merge(
        session,
        master_id=payload.master_id,
        duplicate_ids=payload.duplicate_ids,
        org_id=actor.org_id,
        field_choices=payload.field_choices,
    )
    return MergePreviewResponse(**result)


@router.post("/merge", response_model=MergeResponse)
def merge_companies(
    payload: MergeRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_permission(MERGE_PERMISSION)),
) -> MergeResponse:
    """执行合并（单事务）。"""
    outcome = merge_service.merge(
        session,
        master_id=payload.master_id,
        duplicate_ids=payload.duplicate_ids,
        org_id=actor.org_id,
        actor_id=actor.actor_id,
        field_choices=payload.field_choices,
        confirm=payload.confirm,
    )
    return MergeResponse(
        master_id=str(outcome.master_id),
        merged_ids=[str(item) for item in outcome.merged_ids],
        rows_migrated=outcome.rows_migrated,
        total_rows_migrated=sum(outcome.rows_migrated.values()),
        field_sources=outcome.field_sources,
        demoted_primary_contacts=outcome.demoted_primary_contacts,
        changed_at=outcome.changed_at,
    )


@router.get("/{company_id}/duplicates", response_model=CompanyDuplicatesResponse)
def company_duplicates(
    company_id: uuid.UUID,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_permission(READ_PERMISSION)),
) -> CompanyDuplicatesResponse:
    """对已有企业查重（排除自身）。"""
    company = session.execute(
        select(Company).where(
            Company.id == company_id,
            Company.org_id == actor.org_id,
            Company.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "CRM_COMPANY_NOT_FOUND", "message": "企业不存在"},
        )
    options = search_options()
    hits = find_duplicates_for_company(
        session,
        company,
        limit=options["limit"],
        threshold=options["threshold"],
    )
    return CompanyDuplicatesResponse(
        company=CompanyBrief.model_validate(company),
        candidates=_to_candidates(hits),
        total=len(hits),
    )
