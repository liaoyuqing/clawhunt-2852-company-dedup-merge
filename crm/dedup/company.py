"""企业查重规则（S2-CRM-033 的核心评分逻辑）。

评分规则（取各命中规则中的最高分，reasons 记录全部命中原因）：
1. uscc（统一社会信用代码）完全相同   → 100 分，reason = uscc_exact
2. 核心名完全相同                     → 95 分，reason = core_name_exact
3. 核心名 pg_trgm 相似度 >= 0.6       → round(相似度 × 90)，reason = core_name_similarity:<sim>

候选最多返回 10 个，按分数降序（同分按名称升序，保证结果稳定）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from crm.dedup.normalize import DEFAULT_ORG_SUFFIXES, configured_suffixes, normalize_core_name
from crm.models import Company

USCC_SCORE = 100
CORE_NAME_EXACT_SCORE = 95
MIN_SIMILARITY = 0.6
SIMILARITY_SCORE_FACTOR = 90
MAX_CANDIDATES = 10

__all__ = [
    "DEFAULT_ORG_SUFFIXES",
    "MIN_SIMILARITY",
    "DedupHit",
    "find_duplicates",
    "find_duplicates_for_company",
    "normalize_core_name",
    "score_pair",
]


@dataclass(frozen=True)
class DedupHit:
    """一个查重候选。company_id 用字符串输出，便于 JSON 序列化。"""

    company_id: uuid.UUID
    name: str
    score: int
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "company_id": str(self.company_id),
            "name": self.name,
            "score": self.score,
            "reasons": list(self.reasons),
        }


def _clean_uscc(uscc: str | None) -> str:
    return (uscc or "").strip().upper()


def score_pair(
    *,
    query_core: str,
    query_uscc: str | None,
    cand_core: str,
    cand_uscc: str | None,
    similarity: float | None,
) -> tuple[int, list[str]]:
    """纯函数评分：不查库，便于单测与复用。

    返回 (score, reasons)；未命中任何规则时 score = 0、reasons 为空。
    """
    scores: list[int] = []
    reasons: list[str] = []

    q_uscc, c_uscc = _clean_uscc(query_uscc), _clean_uscc(cand_uscc)
    if q_uscc and c_uscc and q_uscc == c_uscc:
        scores.append(USCC_SCORE)
        reasons.append("uscc_exact")

    if query_core and cand_core and query_core == cand_core:
        scores.append(CORE_NAME_EXACT_SCORE)
        reasons.append("core_name_exact")

    if query_core and cand_core and query_core == cand_core:
        pass  # 核心名完全相同已按 95 分记因，不再重复记相似度原因
    elif similarity is not None and similarity >= MIN_SIMILARITY:
        scores.append(int(round(float(similarity) * SIMILARITY_SCORE_FACTOR)))
        reasons.append("core_name_similarity:" + format(float(similarity), ".4f"))

    return (max(scores) if scores else 0), reasons


def find_duplicates(
    session: Session,
    *,
    name: str,
    uscc: str | None = None,
    org_id: uuid.UUID,
    exclude_company_id: uuid.UUID | None = None,
    limit: int = MAX_CANDIDATES,
    threshold: float = MIN_SIMILARITY,
    suffixes: Sequence[str] | None = None,
) -> list[DedupHit]:
    """按规则查重，返回最多 limit 个候选（分数降序）。

    只查同一 org 下未删除、且未被合并的记录。
    """
    core = normalize_core_name(name, tuple(suffixes) if suffixes else None)
    clean_uscc = _clean_uscc(uscc)
    if not core and not clean_uscc:
        return []

    sim_expr = func.similarity(Company.core_name, core) if core else None
    stmt = select(Company.id, Company.name, Company.core_name, Company.uscc, sim_expr.label("sim")).where(
        Company.org_id == org_id,
        Company.deleted_at.is_(None),
        Company.merged_into_id.is_(None),
    )
    conditions = []
    if clean_uscc:
        conditions.append(func.upper(func.coalesce(Company.uscc, "")) == clean_uscc)
    if core:
        conditions.append(Company.core_name == core)
        # pg_trgm 相似度下推：只把可能达到阈值的行取回 Python 复核。
        conditions.append(func.similarity(Company.core_name, core) >= threshold)
    stmt = stmt.where(or_(*conditions))
    if exclude_company_id is not None:
        stmt = stmt.where(Company.id != exclude_company_id)

    hits: list[DedupHit] = []
    for row in session.execute(stmt).all():
        score, reasons = score_pair(
            query_core=core,
            query_uscc=clean_uscc,
            cand_core=row.core_name or "",
            cand_uscc=row.uscc,
            similarity=float(row.sim) if row.sim is not None else None,
        )
        if score <= 0:
            continue
        hits.append(DedupHit(company_id=row.id, name=row.name, score=score, reasons=reasons))

    hits.sort(key=lambda hit: (-hit.score, hit.name))
    return hits[: max(1, limit)]


def find_duplicates_for_company(
    session: Session,
    company: Company,
    *,
    limit: int = MAX_CANDIDATES,
    threshold: float = MIN_SIMILARITY,
    suffixes: Sequence[str] | None = None,
) -> list[DedupHit]:
    """对已有企业做查重（排除自身）。"""
    return find_duplicates(
        session,
        name=company.name,
        uscc=company.uscc,
        org_id=company.org_id,
        exclude_company_id=company.id,
        limit=limit,
        threshold=threshold,
        suffixes=suffixes,
    )
