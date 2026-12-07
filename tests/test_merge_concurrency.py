"""AC3：两个并发请求合并同一从记录 —— 一个成功、一个 409、无重复迁移。

并发是真的：两个线程各自开独立数据库会话，都执行
SELECT ... FOR UPDATE（按 id 升序）；先到者持锁并提交，后到者在锁上等待，
拿到锁后读到 merged_into_id 已写入，抛 CRM_MERGE_CONFLICT。
_AFTER_LOCK_HOOK 只用于把「已持锁未提交」的窗口从毫秒级拉长到可观测，
不改变业务逻辑。
"""
from __future__ import annotations

import threading
import time
import uuid
from datetime import date

from fastapi.testclient import TestClient

from crm.app import create_app
from crm.services import merge as merge_module
from tests.factories import add_full_set, make_company
from tests.support import row_counts, total_row_counts

MASTER_ID = uuid.UUID("dddddddd-0000-4000-8000-000000000001")
DUP_ID = uuid.UUID("dddddddd-0000-4000-8000-000000000002")


def _seed(db):
    master = make_company(db, "华夏智联科技有限公司", "91110101MA01DEMO1X", company_id=MASTER_ID)
    duplicate = make_company(db, "华夏智联（北京）股份有限公司", "91110101MA01DEMO1X", company_id=DUP_ID)
    add_full_set(db, master, contacts=1, primary=1, membership_window=(date(2027, 1, 1), date(2027, 3, 31)))
    add_full_set(db, duplicate, contacts=1, primary=1, membership_window=(date(2027, 4, 1), date(2027, 6, 30)))
    db.commit()


def test_two_concurrent_merge_requests_one_succeeds_one_conflicts(db):
    _seed(db)
    totals_before = total_row_counts(db)
    timings: dict[str, float] = {}
    result_lock = threading.Lock()
    outcome_lock = threading.Lock()

    app = create_app()

    def hook() -> None:
        # 只有「第一个拿到行锁」的请求拉长窗口，模拟真实业务里的长事务。
        # 注意：TestClient 在独立线程里跑 ASGI 应用，不能用线程名区分请求。
        with result_lock:
            if "a_locked" in timings:
                return
            timings["a_locked"] = time.perf_counter()
        time.sleep(0.6)

    def call(name: str) -> None:
        body = {"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP_ID)], "confirm": True}
        with TestClient(app) as client:
            with result_lock:
                timings[name + "_start"] = time.perf_counter()
            response = client.post("/api/crm/companies/merge", json=body)
            with result_lock:
                timings[name + "_end"] = time.perf_counter()
                results[name] = (response.status_code, response.json())
        # 后到者在先到者提交后才可能结束

    merge_module.set_after_lock_hook(hook)
    results: dict[str, tuple[int, dict]] = {}
    try:
        thread_a = threading.Thread(target=call, args=("A",), name="merge-A")
        thread_b = threading.Thread(target=call, args=("B",), name="merge-B")
        thread_a.start()
        deadline = time.perf_counter() + 15
        while "a_locked" not in timings:
            if time.perf_counter() > deadline:
                raise AssertionError(
                    "线程 A 未能在 15s 内拿到行锁，并发窗口未建立；已有响应=" + repr(results)
                )
            time.sleep(0.005)
        thread_b.start()
        thread_a.join(timeout=30)
        thread_b.join(timeout=30)
    finally:
        merge_module.set_after_lock_hook(None)

    assert not thread_a.is_alive() and not thread_b.is_alive(), "并发线程未在 30s 内结束"

    statuses = sorted([results["A"][0], results["B"][0]])
    assert statuses == [200, 409], results
    assert timings["B_start"] < timings["A_end"], "两个请求没有真正重叠"
    assert timings["a_locked"] < timings["B_end"]

    conflict = results["A"][1] if results["A"][0] == 409 else results["B"][1]
    assert conflict["detail"]["code"] == "CRM_MERGE_CONFLICT"

    db.expire_all()
    assert row_counts(db, [DUP_ID]) == {
        "contacts": 0,
        "memberships": 0,
        "interactions": 0,
        "leads": 0,
        "opportunities": 0,
        "contracts": 0,
        "payment_plans": 0,
    }
    assert total_row_counts(db) == totals_before  # 没有重复迁移、也没有丢行
    counts = row_counts(db, [MASTER_ID])
    assert counts == totals_before