"""企业合并 service：预览与执行都在同一套校验规则下。

执行顺序（单事务）：
1. 按 id 升序 SELECT ... FOR UPDATE 锁定主记录与全部被合并记录（固定加锁顺序避免死锁）；
2. 校验阻断条件（已合并 / uscc 冲突 / 会籍重叠），任一命中即抛 MergeError，事务不写入任何数据；
3. 计算字段取值（field_choices > 主记录非空值 > 第一个非空值）；
4. primary 联系人降级（合并后 primary 多于一位时，保留主记录原有的那一位，
   主记录没有 primary 时按 contact.id 升序保留第一位，其余降为 staff）；
5. 7 张关联表 company_id 改指主记录；
6. 被合并记录写 merged_into_id + 软删除；
7. 调用变更历史 record_change(action=merge) 桩。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from crm import audit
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

# 合并时允许用 field_choices 指定取值来源的字段。
MERGEABLE_FIELDS: tuple[str, ...] = ("name", "uscc", "address", "industry", "website")

RELATED_MODELS: dict[str, Any] = {
    "contacts": Contact,
    "memberships": Membership,
    "interactions": Interaction,
    "leads": Lead,
    "opportunities": Opportunity,
    "contracts": Contract,
    "payment_plans": PaymentPlan,
}

MAX_DUPLICATES = 5
ACTIVE_MEMBERSHIP_STATUS = "active"

# 仅测试用的插桩：并发测试用它把「已持锁、尚未提交」的窗口拉长；
# 生产代码路径该变量恒为 None。
_AFTER_LOCK_HOOK: Callable[[], None] | None = None


def set_after_lock_hook(hook: Callable[[], None] | None) -> None:
    global _AFTER_LOCK_HOOK
    _AFTER_LOCK_HOOK = hook


class MergeError(Exception):
    """带业务码的合并错误；由 API 层转成对应 HTTP 状态码。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 409,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = dict(details or {})

    def as_detail(self) -> dict:
        payload = {"code": self.code, "message": self.message}
        payload.update(self.details)
        return payload


@dataclass
class MergeOutcome:
    master_id: uuid.UUID
    merged_ids: list[uuid.UUID]
    rows_migrated: dict[str, int]
    field_sources: dict[str, dict]
    demoted_primary_contacts: int
    changed_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    return True


def _normalize_ids(master_id: uuid.UUID, duplicate_ids: Sequence[uuid.UUID]) -> list[uuid.UUID]:
    ids: list[uuid.UUID] = []
    for duplicate_id in duplicate_ids:
        if duplicate_id == master_id:
            raise MergeError(
                "CRM_MERGE_INVALID_REQUEST",
                "duplicate_ids 不能包含 master_id",
                status_code=400,
            )
        if duplicate_id not in ids:
            ids.append(duplicate_id)
    if not ids:
        raise MergeError("CRM_MERGE_INVALID_REQUEST", "duplicate_ids 至少 1 个", status_code=400)
    if len(ids) > MAX_DUPLICATES:
        raise MergeError(
            "CRM_MERGE_INVALID_REQUEST",
            "duplicate_ids 最多 " + str(MAX_DUPLICATES) + " 个",
            status_code=400,
        )
    return ids


def _load_records(
    session: Session,
    *,
    ids: Iterable[uuid.UUID],
    org_id: uuid.UUID,
    lock: bool,
) -> dict[uuid.UUID, Company]:
    id_list = sorted(set(ids))
    stmt = (
        select(Company)
        .where(Company.id.in_(id_list), Company.org_id == org_id)
        .order_by(Company.id.asc())
    )
    if lock:
        stmt = stmt.with_for_update()
    records = {company.id: company for company in session.execute(stmt).scalars().all()}
    missing = [company_id for company_id in id_list if company_id not in records]
    if missing:
        raise MergeError(
            "CRM_MERGE_NOT_FOUND",
            "企业不存在或不属于当前组织",
            status_code=404,
            details={"missing_ids": [str(item) for item in missing]},
        )
    return records


def _merged_blocker(records: Sequence[Company]) -> dict | None:
    already = [
        {
            "company_id": str(company.id),
            "merged_into_id": str(company.merged_into_id) if company.merged_into_id else None,
            "deleted": company.deleted_at is not None,
        }
        for company in records
        if company.merged_into_id is not None or company.deleted_at is not None
    ]
    if not already:
        return None
    return {
        "code": "CRM_MERGE_CONFLICT",
        "message": "存在已被合并或已删除的企业记录，不能重复合并",
        "companies": already,
    }


def _uscc_blocker(records: Sequence[Company]) -> dict | None:
    values: dict[str, str] = {}
    for company in records:
        uscc = (company.uscc or "").strip().upper()
        if uscc:
            values[str(company.id)] = uscc
    if len(set(values.values())) <= 1:
        return None
    return {
        "code": "CRM_MERGE_USCC_CONFLICT",
        "message": "待合并企业的统一社会信用代码不同，禁止合并",
        "uscc_by_company": values,
    }


def _membership_conflicts(session: Session, company_ids: Sequence[uuid.UUID]) -> list[dict]:
    """有效会籍（status=active 且未过期）跨企业日期区间重叠的清单。"""
    today = date.today()
    memberships = list(
        session.execute(
            select(Membership)
            .where(
                Membership.company_id.in_(list(company_ids)),
                Membership.deleted_at.is_(None),
                Membership.status == ACTIVE_MEMBERSHIP_STATUS,
                Membership.end_date >= today,
            )
            .order_by(Membership.start_date.asc(), Membership.end_date.asc(), Membership.id.asc())
        )
        .scalars()
        .all()
    )
    conflicts: list[dict] = []
    for index, left in enumerate(memberships):
        for right in memberships[index + 1 :]:
            if left.company_id == right.company_id:
                continue
            if left.start_date <= right.end_date and right.start_date <= left.end_date:
                conflicts.append(
                    {
                        "company_id": str(left.company_id),
                        "membership_id": str(left.id),
                        "plan_name": left.plan_name,
                        "start_date": left.start_date.isoformat(),
                        "end_date": left.end_date.isoformat(),
                        "conflicts_with": {
                            "company_id": str(right.company_id),
                            "membership_id": str(right.id),
                            "plan_name": right.plan_name,
                            "start_date": right.start_date.isoformat(),
                            "end_date": right.end_date.isoformat(),
                        },
                        "overlap_start": max(left.start_date, right.start_date).isoformat(),
                        "overlap_end": min(left.end_date, right.end_date).isoformat(),
                    }
                )
    return conflicts


def _membership_blocker(session: Session, company_ids: Sequence[uuid.UUID]) -> dict | None:
    conflicts = _membership_conflicts(session, company_ids)
    if not conflicts:
        return None
    return {
        "code": "CRM_MERGE_MEMBERSHIP_OVERLAP",
        "message": "合并后会产生日期重叠的有效会籍，禁止合并",
        "conflicts": conflicts,
    }


def _collect_blockers(session: Session, records: Sequence[Company], company_ids: Sequence[uuid.UUID]) -> list[dict]:
    blockers: list[dict] = []
    for candidate in (
        _merged_blocker(records),
        _uscc_blocker(records),
        _membership_blocker(session, company_ids),
    ):
        if candidate is not None:
            blockers.append(candidate)
    return blockers


def _count_rows_to_migrate(session: Session, duplicate_ids: Sequence[uuid.UUID]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key, model in RELATED_MODELS.items():
        counts[key] = int(
            session.execute(
                select(func.count()).select_from(model).where(model.company_id.in_(list(duplicate_ids)))
            ).scalar_one()
        )
    return counts


def _default_source(records_sorted: Sequence[Company], field_name: str) -> tuple[Company | None, Any]:
    """默认取值：主记录非空值优先，否则按 id 升序取第一个非空值。"""
    for company in records_sorted:
        value = getattr(company, field_name)
        if _has_value(value):
            return company, value
    return None, None


def _field_conflicts(records_sorted: Sequence[Company]) -> list[dict]:
    conflicts: list[dict] = []
    for field_name in MERGEABLE_FIELDS:
        values = [
            {"company_id": str(company.id), "value": getattr(company, field_name)}
            for company in records_sorted
            if _has_value(getattr(company, field_name))
        ]
        unique_values = {str(item["value"]).strip().lower() for item in values}
        if len(unique_values) <= 1:
            continue
        default_company, default_value = _default_source(records_sorted, field_name)
        conflicts.append(
            {
                "field": field_name,
                "values": values,
                "default_source_id": str(default_company.id) if default_company else None,
                "default_value": default_value,
            }
        )
    return conflicts


def _resolve_fields(
    records_sorted: Sequence[Company],
    master: Company,
    field_choices: Mapping[str, uuid.UUID] | None,
) -> tuple[dict[str, Any], dict[str, dict]]:
    """返回 (字段名 → 最终取值, 字段名 → 取值来源说明)。"""
    by_id = {company.id: company for company in records_sorted}
    resolved: dict[str, Any] = {}
    sources: dict[str, dict] = {}

    for field_name in MERGEABLE_FIELDS:
        default_company, default_value = _default_source(records_sorted, field_name)
        chosen_id = None
        if field_choices and field_name in field_choices:
            chosen_raw = field_choices[field_name]
            try:
                chosen_id = uuid.UUID(str(chosen_raw))
            except (TypeError, ValueError) as exc:
                raise MergeError(
                    "CRM_MERGE_INVALID_FIELD_CHOICE",
                    "field_choices." + field_name + " 不是合法记录 id",
                    status_code=400,
                ) from exc
            if chosen_id not in by_id:
                raise MergeError(
                    "CRM_MERGE_INVALID_FIELD_CHOICE",
                    "field_choices." + field_name + " 指向的记录不在本次合并范围内",
                    status_code=400,
                    details={"field": field_name, "source_id": str(chosen_id)},
                )
            chosen_value = getattr(by_id[chosen_id], field_name)
            if _has_value(chosen_value):
                resolved[field_name] = chosen_value
                sources[field_name] = {"source_id": str(chosen_id), "value": chosen_value, "rule": "field_choices"}
                continue
            # 显式选择的来源为空时回退默认规则，避免把主记录的值清空。
            resolved[field_name] = default_value
            sources[field_name] = {
                "source_id": str(default_company.id) if default_company else None,
                "value": default_value,
                "rule": "field_choices_empty_fallback",
            }
            continue

        resolved[field_name] = default_value
        sources[field_name] = {
            "source_id": str(default_company.id) if default_company else None,
            "value": default_value,
            "rule": "master_value" if default_company is not None and default_company.id == master.id else "first_non_empty",
        }

    return resolved, sources


def _validate_field_choices(field_choices: Mapping[str, uuid.UUID] | None) -> None:
    if not field_choices:
        return
    unknown = [name for name in field_choices if name not in MERGEABLE_FIELDS]
    if unknown:
        raise MergeError(
            "CRM_MERGE_INVALID_FIELD_CHOICE",
            "field_choices 含不可合并字段",
            status_code=400,
            details={"fields": unknown, "allowed_fields": list(MERGEABLE_FIELDS)},
        )


def _plan_primary_contacts(
    session: Session,
    *,
    master_id: uuid.UUID,
    duplicate_ids: Sequence[uuid.UUID],
) -> tuple[uuid.UUID | None, list[uuid.UUID]]:
    """决定合并后保留哪位 primary，返回 (保留的联系人 id, 需降为 staff 的 id 列表)。

    规则：合并后 primary 总数 <= 1 时不降级；多于一位时保留主记录企业原有的
    primary（主记录有多位时取 id 最小者），主记录没有 primary 时保留全部待合并
    primary 中 id 最小的一位，其余降为 staff。
    """
    rows = session.execute(
        select(Contact.id, Contact.company_id)
        .where(
            Contact.company_id.in_([master_id, *duplicate_ids]),
            Contact.contact_level == "primary",
            Contact.deleted_at.is_(None),
        )
        .order_by(Contact.id)
    ).all()
    if len(rows) <= 1:
        return (rows[0].id if rows else None), []
    master_primaries = [row.id for row in rows if row.company_id == master_id]
    keeper = master_primaries[0] if master_primaries else rows[0].id
    return keeper, [row.id for row in rows if row.id != keeper]


def preview_merge(
    session: Session,
    *,
    master_id: uuid.UUID,
    duplicate_ids: Sequence[uuid.UUID],
    org_id: uuid.UUID,
    field_choices: Mapping[str, uuid.UUID] | None = None,
) -> dict:
    """只读预览：各表将迁移的行数、字段冲突、阻断条件；不写库、不加锁。"""
    ids = _normalize_ids(master_id, duplicate_ids)
    _validate_field_choices(field_choices)
    records = _load_records(session, ids=[master_id, *ids], org_id=org_id, lock=False)
    master = records[master_id]
    duplicates = [records[item] for item in ids]
    records_sorted = [master, *sorted(duplicates, key=lambda company: company.id)]

    rows = _count_rows_to_migrate(session, ids)
    blockers = _collect_blockers(session, records_sorted, [master_id, *ids])
    _, primary_demote_ids = _plan_primary_contacts(session, master_id=master_id, duplicate_ids=ids)
    primary_to_demote = len(primary_demote_ids)
    _, field_sources = _resolve_fields(records_sorted, master, field_choices)

    return {
        "master_id": str(master_id),
        "duplicate_ids": [str(item) for item in ids],
        "rows_to_migrate": rows,
        "total_rows_to_migrate": sum(rows.values()),
        "field_conflicts": _field_conflicts(records_sorted),
        "resolved_fields": field_sources,
        "contacts_primary_to_demote": primary_to_demote,
        "blockers": blockers,
        "can_merge": not blockers,
        "dry_run": True,
    }


def merge(
    session: Session,
    *,
    master_id: uuid.UUID,
    duplicate_ids: Sequence[uuid.UUID],
    org_id: uuid.UUID,
    actor_id: uuid.UUID,
    field_choices: Mapping[str, uuid.UUID] | None = None,
    confirm: bool = False,
) -> MergeOutcome:
    """在一个事务内完成合并；调用方负责 commit（异常时回滚）。"""
    if confirm is not True:
        raise MergeError("CRM_MERGE_CONFIRM_REQUIRED", "必须显式传 confirm=true 才能执行合并", status_code=400)
    ids = _normalize_ids(master_id, duplicate_ids)
    _validate_field_choices(field_choices)

    records = _load_records(session, ids=[master_id, *ids], org_id=org_id, lock=True)
    if _AFTER_LOCK_HOOK is not None:
        _AFTER_LOCK_HOOK()

    master = records[master_id]
    duplicates = [records[item] for item in ids]
    records_sorted = [master, *sorted(duplicates, key=lambda company: company.id)]

    blockers = _collect_blockers(session, records_sorted, [master_id, *ids])
    if blockers:
        first = blockers[0]
        raise MergeError(
            first["code"],
            first["message"],
            details={key: value for key, value in first.items() if key not in {"code", "message"}},
        )

    resolved, sources = _resolve_fields(records_sorted, master, field_choices)
    expected_rows = _count_rows_to_migrate(session, ids)

    # 1) primary 联系人降级：仅在合并后 primary 多于一位时执行；保留主记录原有的
    #    那一位，主记录没有 primary 时按 contact.id 升序保留第一位，其余降为 staff。
    keeper_id, demote_ids = _plan_primary_contacts(session, master_id=master.id, duplicate_ids=ids)
    demoted = 0
    if demote_ids:
        demote_result = session.execute(
            update(Contact)
            .where(Contact.id.in_(demote_ids))
            .values(contact_level="staff", updated_at=func.now())
        )
        demoted = int(demote_result.rowcount or 0)

    # 2) 7 张关联表 company_id 改指主记录。
    rows_migrated: dict[str, int] = {}
    for key, model in RELATED_MODELS.items():
        result = session.execute(
            update(model)
            .where(model.company_id.in_(ids))
            .values(company_id=master.id, updated_at=func.now())
        )
        rows_migrated[key] = int(result.rowcount or 0)

    # 3) 主记录落地字段取值（name 变化会经 ORM 校验器同步 core_name）。
    for field_name, value in resolved.items():
        setattr(master, field_name, value)
    master.updated_at = _now()

    # 4) 被合并记录写 merged_into_id 并软删除。
    now = _now()
    for duplicate in duplicates:
        duplicate.merged_into_id = master.id
        duplicate.deleted_at = now
        duplicate.updated_at = now

    session.flush()

    changed_at = now
    audit.record_change(
        session,
        action="merge",
        entity="company",
        entity_id=master.id,
        org_id=org_id,
        actor_id=actor_id,
        payload={
            "master_id": str(master.id),
            "merged_ids": [str(item) for item in ids],
            "rows_migrated": rows_migrated,
            "expected_rows": expected_rows,
            "field_sources": sources,
        },
    )

    return MergeOutcome(
        master_id=master.id,
        merged_ids=list(ids),
        rows_migrated=rows_migrated,
        field_sources=sources,
        demoted_primary_contacts=demoted,
        changed_at=changed_at,
    )
