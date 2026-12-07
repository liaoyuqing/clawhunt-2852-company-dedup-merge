"""数据库引擎与会话工厂（URL 来自环境变量，按 URL 缓存）。"""
from __future__ import annotations

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from crm.core.config import load_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_engine_url: str | None = None


def get_engine() -> Engine:
    global _engine, _session_factory, _engine_url
    url = load_settings().database_url
    if _engine is None or _engine_url != url:
        _engine = create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=10, future=True)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False, future=True)
        _engine_url = url
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


def SessionLocal() -> Session:
    return get_session_factory()()


def reset_engine() -> None:
    """测试在切换数据库后重建连接池。"""
    global _engine, _session_factory, _engine_url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    _engine_url = None
