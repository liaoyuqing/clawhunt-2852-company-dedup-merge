"""S2-IAM（身份、角色与数据范围）对接桩。

对接点：
- 正式实现由 API 网关校验 JWT 后注入 ActorContext（actor_id / org_id / site_id / permissions）；
- 本工单先用请求头模拟：X-Actor-Id、X-Org-Id、X-Site-Id、X-Permissions（逗号分隔权限码）；
- CRM_IAM_MOCK=1（默认）时，未带 X-Permissions 的请求按演示身份授予全部 CRM 权限；
  CRM_IAM_MOCK=0 时只认请求头，缺权限即 403。
权限码：crm.company.read / crm.company.write / crm.company.merge。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from crm.core.config import Settings, load_settings

READ_PERMISSION = "crm.company.read"
WRITE_PERMISSION = "crm.company.write"
MERGE_PERMISSION = "crm.company.merge"

DEFAULT_PERMISSIONS = frozenset({READ_PERMISSION, WRITE_PERMISSION, MERGE_PERMISSION})


@dataclass(frozen=True)
class ActorContext:
    actor_id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID
    permissions: frozenset[str]
    mock: bool

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def _parse_uuid(raw: str | None, fallback: uuid.UUID, name: str) -> uuid.UUID:
    if not raw:
        return fallback
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:  # pragma: no cover - 由 API 层转为 400
        raise ValueError("请求头 " + name + " 不是合法 UUID") from exc


def resolve_actor(
    *,
    actor_header: str | None,
    permissions_header: str | None,
    org_header: str | None,
    site_header: str | None,
    settings: Settings | None = None,
) -> ActorContext:
    cfg = settings or load_settings()
    actor_id = _parse_uuid(actor_header, cfg.default_actor_id, "X-Actor-Id")
    org_id = _parse_uuid(org_header, cfg.default_org_id, "X-Org-Id")
    site_id = _parse_uuid(site_header, cfg.default_site_id, "X-Site-Id")

    raw_permissions = (permissions_header or "").strip()
    if raw_permissions:
        permissions = frozenset(item.strip() for item in raw_permissions.split(",") if item.strip())
    elif cfg.iam_mock:
        permissions = DEFAULT_PERMISSIONS
    else:
        permissions = frozenset()
    return ActorContext(actor_id=actor_id, org_id=org_id, site_id=site_id, permissions=permissions, mock=cfg.iam_mock)
