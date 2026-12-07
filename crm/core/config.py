"""运行期配置。

所有配置与密钥只从环境变量读取（见 README「配置项」一节），
不读取任何随代码分发的配置文件中的口令。
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass

from crm.dedup.normalize import DEFAULT_ORG_SUFFIXES, configured_suffixes

# 演示/默认租户：全部为虚构标识，仅用于本地运行与测试。
FALLBACK_ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
FALLBACK_SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
FALLBACK_ACTOR_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _as_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _as_uuid(raw: str, default: uuid.UUID) -> uuid.UUID:
    if not raw:
        return default
    return uuid.UUID(raw)


@dataclass(frozen=True)
class Settings:
    """一次性快照的配置对象；每次调用 load_settings() 重新读环境变量。"""

    database_url: str
    iam_mock: bool
    default_org_id: uuid.UUID
    default_site_id: uuid.UUID
    default_actor_id: uuid.UUID
    org_suffixes: tuple[str, ...]
    similarity_threshold: float
    max_candidates: int
    max_duplicates: int


def load_settings() -> Settings:
    database_url = _env("DATABASE_URL")
    if not database_url:
        raise RuntimeError("缺少环境变量 DATABASE_URL（postgresql+psycopg://...）")
    suffixes_raw = _env("CRM_ORG_SUFFIXES")
    suffixes = configured_suffixes() if suffixes_raw else DEFAULT_ORG_SUFFIXES
    return Settings(
        database_url=database_url,
        iam_mock=_as_bool(os.environ.get("CRM_IAM_MOCK"), True),
        default_org_id=_as_uuid(_env("CRM_DEFAULT_ORG_ID"), FALLBACK_ORG_ID),
        default_site_id=_as_uuid(_env("CRM_DEFAULT_SITE_ID"), FALLBACK_SITE_ID),
        default_actor_id=_as_uuid(_env("CRM_DEFAULT_ACTOR_ID"), FALLBACK_ACTOR_ID),
        org_suffixes=suffixes,
        similarity_threshold=float(_env("CRM_SIMILARITY_THRESHOLD") or 0.6),
        max_candidates=int(_env("CRM_MAX_CANDIDATES") or 10),
        max_duplicates=int(_env("CRM_MAX_DUPLICATES") or 5),
    )
