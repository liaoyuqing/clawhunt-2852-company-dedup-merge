"""pytest 入口：只认真实 PostgreSQL（TEST_DATABASE_URL），迁移用 alembic 跑。"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if not TEST_DATABASE_URL:
    raise RuntimeError(
        "需要设置 TEST_DATABASE_URL，例如 postgresql+psycopg://<用户>:<口令>@<主机>:5432/<库名>（PostgreSQL 16 + pg_trgm）"
    )

# 应用与 alembic 都只读 DATABASE_URL，这里把它指向测试库。
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("CRM_IAM_MOCK", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from crm.app import create_app  # noqa: E402
from crm.core.db import get_engine, get_session_factory  # noqa: E402

TABLES = (
    "payment_plans",
    "contracts",
    "opportunities",
    "leads",
    "interactions",
    "memberships",
    "contacts",
    "companies",
)


@pytest.fixture(scope="session", autouse=True)
def migrated_schema() -> None:
    """跑一次 alembic upgrade head，证明交付的迁移脚本可从零建库。"""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError("alembic upgrade head 失败:\n" + (result.stdout or "") + "\n" + (result.stderr or ""))


@pytest.fixture()
def db():
    """每个用例前清空 8 张表，交出一个独立会话。"""
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE"))
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client():
    with TestClient(create_app()) as test_client:
        yield test_client
