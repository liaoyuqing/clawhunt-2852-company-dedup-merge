"""接口出入参模型（pydantic v2）。"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DuplicateCheckRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    uscc: str | None = Field(default=None, max_length=32)
    exclude_company_id: uuid.UUID | None = None


class Candidate(BaseModel):
    company_id: str
    name: str
    score: int
    reasons: list[str]


class DuplicateCheckResponse(BaseModel):
    query: dict
    candidates: list[Candidate]
    total: int
    limit: int


class CompanyBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    core_name: str
    uscc: str | None = None
    merged_into_id: uuid.UUID | None = None


class CompanyDuplicatesResponse(BaseModel):
    company: CompanyBrief
    candidates: list[Candidate]
    total: int


class MergePreviewRequest(BaseModel):
    master_id: uuid.UUID
    duplicate_ids: list[uuid.UUID] = Field(min_length=1, max_length=5)
    field_choices: dict[str, uuid.UUID] = Field(default_factory=dict)


class MergeRequest(MergePreviewRequest):
    confirm: bool = Field(default=False, description="必须为 true 才执行合并")


class MergePreviewResponse(BaseModel):
    master_id: str
    duplicate_ids: list[str]
    rows_to_migrate: dict[str, int]
    total_rows_to_migrate: int
    field_conflicts: list[dict]
    resolved_fields: dict
    contacts_primary_to_demote: int
    blockers: list[dict]
    can_merge: bool
    dry_run: bool


class MergeResponse(BaseModel):
    master_id: str
    merged_ids: list[str]
    rows_migrated: dict[str, int]
    total_rows_migrated: int
    field_sources: dict
    demoted_primary_contacts: int
    changed_at: datetime
