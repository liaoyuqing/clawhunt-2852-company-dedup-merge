"""查重接口契约：duplicate-check 与 {id}/duplicates。"""
from __future__ import annotations

import uuid

from tests.factories import make_company


def test_duplicate_check_endpoint_returns_ranked_candidates(db, client):
    make_company(db, "华夏智联科技有限公司", uscc="91110101MA01DEMO1X")
    make_company(db, "华夏智联（北京）股份有限公司", uscc="91110101MA01DEMO1X")
    make_company(db, "鼎盛嘉禾贸易有限公司", uscc="91310115MA1DEMO334")
    db.commit()

    response = client.post(
        "/api/crm/companies/duplicate-check",
        json={"name": "华夏智联数字科技有限公司", "uscc": "91110101MA01DEMO1X"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["query"]["core_name"] == "华夏智联数字科技"
    assert payload["total"] == 2
    assert payload["limit"] == 10
    assert payload["candidates"][0]["score"] == 100
    assert payload["candidates"][0]["reasons"] == ["uscc_exact"]
    assert {"company_id", "name", "score", "reasons"} <= set(payload["candidates"][0])


def test_company_duplicates_endpoint_excludes_self(db, client):
    company = make_company(db, "华夏智联科技有限公司")
    other = make_company(db, "华夏智联科技股份有限公司")
    db.commit()

    response = client.get("/api/crm/companies/" + str(company.id) + "/duplicates")
    assert response.status_code == 200
    payload = response.json()
    assert payload["company"]["id"] == str(company.id)
    assert [item["company_id"] for item in payload["candidates"]] == [str(other.id)]
    assert payload["candidates"][0]["score"] == 95


def test_company_duplicates_unknown_id_returns_404(db, client):
    response = client.get("/api/crm/companies/" + str(uuid.uuid4()) + "/duplicates")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "CRM_COMPANY_NOT_FOUND"
