"""FastAPI 依赖：会话、请求上下文（IAM 桩）、权限校验。"""
from __future__ import annotations

from typing import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from crm.core.config import load_settings
from crm.core.db import SessionLocal
from crm.core.iam import ActorContext, resolve_actor


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_actor(request: Request) -> ActorContext:
    try:
        return resolve_actor(
            actor_header=request.headers.get("X-Actor-Id"),
            permissions_header=request.headers.get("X-Permissions"),
            org_header=request.headers.get("X-Org-Id"),
            site_header=request.headers.get("X-Site-Id"),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "CRM_INVALID_CONTEXT", "message": str(exc)},
        ) from exc


def require_permission(permission: str):
    def _dependency(actor: ActorContext = Depends(get_actor)) -> ActorContext:
        if not actor.has(permission):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "CRM_FORBIDDEN",
                    "message": "缺少权限码 " + permission,
                    "required_permission": permission,
                },
            )
        return actor

    return _dependency


def search_options() -> dict:
    settings = load_settings()
    return {"limit": settings.max_candidates, "threshold": settings.similarity_threshold}
