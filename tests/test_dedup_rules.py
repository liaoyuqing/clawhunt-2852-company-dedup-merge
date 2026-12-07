"""AC1：查重规则用例（>=10 条）。

边界用例的 pg_trgm 相似度由数据库实测得出（华夏智联数字科技产业...）：
- 0.5882（≈0.59，低于阈值）：「华夏智联数字科技产业发展」对比「华夏智联数字科技产业研究院」
- 0.6111（≈0.61，高于阈值）：「华夏智联数字科技产业园发展」对比「华夏智联数字科技产业园研究院」
"""
from __future__ import annotations

import pytest
from sqlalchemy import String, cast, func, select, update

from crm.dedup.company import find_duplicates, score_pair
from crm.models import Company
from tests.factories import ORG, make_company

THRESHOLD = 0.6


def _dedup(session, name, uscc=None, limit=10):
    return find_duplicates(session, name=name, uscc=uscc, org_id=ORG, limit=limit, threshold=THRESHOLD)


def test_case01_uscc_exact_scores_100(db):
    make_company(db, "鼎盛嘉禾贸易有限公司", uscc="91310115MA1DEMO334")
    hits = _dedup(db, "完全不同名字实业有限公司", uscc="91310115MA1DEMO334")
    assert len(hits) == 1
    assert hits[0].score == 100
    assert hits[0].reasons == ["uscc_exact"]


def test_case02_uscc_and_core_name_same_keeps_100_with_two_reasons(db):
    make_company(db, "华夏智联科技有限公司", uscc="91110101MA01DEMO1X")
    hits = _dedup(db, "华夏智联科技股份有限公司", uscc="91110101MA01DEMO1X")
    assert hits[0].score == 100
    assert hits[0].reasons == ["uscc_exact", "core_name_exact"]


def test_case03_only_org_suffix_diff_scores_95(db):
    make_company(db, "华夏智联科技产业发展有限公司")
    hits = _dedup(db, "华夏智联科技产业发展股份有限公司")
    assert hits[0].score == 95
    assert hits[0].reasons == ["core_name_exact"]


def test_case04_bracket_region_diff_scores_95(db):
    make_company(db, "华夏智联科技（北京）有限公司")
    hits = _dedup(db, "华夏智联科技(上海)有限公司")
    assert hits[0].score == 95
    assert hits[0].reasons == ["core_name_exact"]


def test_case05_width_and_space_diff_scores_95(db):
    make_company(db, "华夏智联科技　数字科技（北京）有限公司")
    hits = _dedup(db, "华夏智联科技数字科技(北京)有限公司")
    assert hits[0].score == 95


def test_case06_branch_suffix_diff_scores_95(db):
    make_company(db, "海纳百川信息技术有限公司")
    hits = _dedup(db, "海纳百川信息技术分公司")
    assert hits[0].score == 95
    assert hits[0].reasons == ["core_name_exact"]


def test_case07_similarity_059_below_threshold_is_not_returned(db):
    make_company(db, "华夏智联数字科技产业发展有限公司")
    sim = db.execute(
        select(func.similarity(cast("华夏智联数字科技产业发展", String), "华夏智联数字科技产业研究院"))
    ).scalar_one()
    assert 0.58 <= float(sim) < 0.6  # 实测 0.5882
    hits = _dedup(db, "华夏智联数字科技产业研究院有限公司")
    assert hits == []


def test_case08_similarity_061_above_threshold_scores_55(db):
    make_company(db, "华夏智联数字科技产业园发展有限公司")
    core = db.execute(
        select(func.similarity("华夏智联数字科技产业园发展", "华夏智联数字科技产业园研究院"))
    ).scalar_one()
    assert 0.6 <= float(core) < 0.62  # 实测 0.6111
    hits = _dedup(db, "华夏智联数字科技产业园研究院有限公司")
    assert len(hits) == 1
    assert hits[0].score == int(round(float(core) * 90)) == 55
    assert hits[0].reasons[0].startswith("core_name_similarity:")
    assert hits[0].reasons[0].endswith("0.6111")


def test_case09_unrelated_name_is_not_returned(db):
    make_company(db, "鼎盛嘉禾贸易有限公司")
    assert _dedup(db, "云启数字科技产业研究院有限公司") == []


def test_case10_empty_uscc_does_not_match(db):
    make_company(db, "鼎盛嘉禾贸易有限公司", uscc=None)
    hits = _dedup(db, "鼎盛嘉禾贸易有限公司", uscc="")
    assert hits[0].score == 95  # 只命中核心名，不命中 uscc
    assert "uscc_exact" not in hits[0].reasons


def test_case11_soft_deleted_and_merged_companies_are_excluded(db):
    deleted = make_company(db, "华夏智联科技有限公司")
    merged = make_company(db, "华夏智联科技股份有限公司")
    master = make_company(db, "华夏智联科技集团有限公司")
    db.execute(update(Company).where(Company.id == deleted.id).values(deleted_at=func.now()))
    db.execute(update(Company).where(Company.id == merged.id).values(merged_into_id=master.id))
    hits = _dedup(db, "华夏智联科技有限公司")
    assert [hit.company_id for hit in hits] == [master.id]


def test_case12_candidates_are_sorted_desc_and_capped_at_10(db):
    for index in range(12):
        make_company(db, "华夏智联科技（第" + str(index) + "分部）有限公司")
    make_company(db, "鼎盛嘉禾贸易有限公司", uscc="91310115MA1DEMO334")
    hits = _dedup(db, "华夏智联科技有限公司", uscc="91310115MA1DEMO334")
    assert len(hits) == 10
    scores = [hit.score for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert hits[0].score == 100
    assert sum(1 for hit in hits if hit.score == 95) == 9


def test_case13_reported_score_equals_pg_trgm_formula(db):
    target = make_company(db, "华夏智联数字科技产业园研究院有限公司")
    hits = _dedup(db, "华夏智联数字科技产业园发展有限公司")
    assert len(hits) == 1
    sim = db.execute(select(func.similarity(target.core_name, "华夏智联数字科技产业园发展"))).scalar_one()
    assert hits[0].score == int(round(float(sim) * 90))


def test_case14_score_pair_pure_function_contract():
    score, reasons = score_pair(
        query_core="华夏智联",
        query_uscc="91310115MA1DEMO334",
        cand_core="华夏智联",
        cand_uscc="91310115MA1DEMO334",
        similarity=1.0,
    )
    assert (score, reasons) == (100, ["uscc_exact", "core_name_exact"])
    assert score_pair(query_core="甲", query_uscc="", cand_core="乙", cand_uscc=None, similarity=0.59) == (0, [])
    assert score_pair(query_core="甲", query_uscc="", cand_core="乙", cand_uscc=None, similarity=0.61) == (55, ["core_name_similarity:0.6100"])
