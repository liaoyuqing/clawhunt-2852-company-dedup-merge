"""变更历史记录接口（S2-CRM 变更历史工单未合入前的空实现桩）。

正式工单合入后，这里替换为调用变更历史服务（同一事务内写入）；
调用方只依赖 record_change(...) 的签名，不感知实现。
"""
from __future__ import annotations

import uuid
from typing import Any, Mapping


def record_change(
    session: Any,
    *,
    action: str,
    entity: str,
    entity_id: uuid.UUID,
    org_id: uuid.UUID,
    actor_id: uuid.UUID,
    payload: Mapping[str, Any] | None = None,
) -> None:
    """记录一次业务变更。当前为空实现（no-op），返回 None。"""
    return None
