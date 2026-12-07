"""走一遍四个接口（真实 HTTP 栈 + 真实 PostgreSQL），打印 JSON 供人工核对。

用法（先执行 python -m scripts.seed）：
    python -m scripts.demo
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from crm.app import create_app
from scripts.seed import DUP2_ID, DUP_ID, MASTER_ID, SIM_A_ID, SIM_B_ID

BASE = "/api/crm/companies"


def show(title: str, response) -> dict:
    payload = response.json()
    print("\n### " + title + "  HTTP " + str(response.status_code))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return payload


def main() -> None:
    app = create_app()
    with TestClient(app) as client:
        show(
            "POST /duplicate-check（新建前提示）",
            client.post(BASE + "/duplicate-check", json={"name": "华夏智联科技有限公司", "uscc": "91110101MA01DEMO1X"}),
        )
        show("GET /{id}/duplicates", client.get(BASE + "/" + str(MASTER_ID) + "/duplicates"))
        preview = show(
            "POST /merge/preview",
            client.post(
                BASE + "/merge/preview",
                json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP_ID), str(DUP2_ID)]},
            ),
        )
        executed = show(
            "POST /merge",
            client.post(
                BASE + "/merge",
                json={
                    "master_id": str(MASTER_ID),
                    "duplicate_ids": [str(DUP_ID), str(DUP2_ID)],
                    "field_choices": {"address": str(DUP_ID)},
                    "confirm": True,
                },
            ),
        )
        show(
            "POST /merge 再次执行同一从记录（应 409）",
            client.post(
                BASE + "/merge",
                json={"master_id": str(MASTER_ID), "duplicate_ids": [str(DUP_ID)], "confirm": True},
            ),
        )
        print("\npreview.rows_to_migrate      = " + json.dumps(preview["rows_to_migrate"], ensure_ascii=False))
        print("merge.rows_migrated          = " + json.dumps(executed["rows_migrated"], ensure_ascii=False))
        print("预估与实际一致               = " + str(preview["rows_to_migrate"] == executed["rows_migrated"]))
        print("相似度候选（产业园发展→研究院）= " + str(SIM_A_ID) + " -> " + str(SIM_B_ID))
        show(
            "POST /duplicate-check 相似度 0.61 边界（产业园发展 vs 产业园研究院）",
            client.post(BASE + "/duplicate-check", json={"name": "华夏智联数字科技产业园研究院有限公司"}),
        )


if __name__ == "__main__":
    main()
