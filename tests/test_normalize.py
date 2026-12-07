"""核心名规范化单测（不连库）。

核心名 = 规范化名称去掉括号内容与组织形式后缀；行业词（如「科技」「信息技术」）
属于字号/行业部分，保留在核心名里。
"""
from __future__ import annotations

import pytest

from crm.dedup.company import normalize_core_name


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("华夏智联科技有限公司", "华夏智联科技"),
        ("华夏智联股份有限公司", "华夏智联"),
        ("华夏智联有限责任公司", "华夏智联"),
        ("华夏智联集团有限公司", "华夏智联"),
        ("华夏智联科技分公司", "华夏智联科技"),
        ("华夏智联（北京）科技有限公司", "华夏智联科技"),
        ("华夏智联(上海)股份有限公司", "华夏智联"),
        ("华夏智联【杭州】科技有限公司", "华夏智联科技"),
        ("  华夏智联   数字科技 有限公司 ", "华夏智联数字科技"),
        ("华夏智联（北京）（海淀）科技有限公司", "华夏智联科技"),
        ("ACME Digital 有限公司", "acmedigital"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_core_name(raw, expected):
    assert normalize_core_name(raw) == expected


def test_normalize_is_stable_for_already_normalized_input():
    assert normalize_core_name("华夏智联科技") == normalize_core_name("华夏智联科技有限公司")


def test_env_suffix_table_can_be_overridden(monkeypatch):
    monkeypatch.setenv("CRM_ORG_SUFFIXES", "研究所,中心")
    assert normalize_core_name("华夏智联科技研究所") == "华夏智联科技"
    assert normalize_core_name("华夏智联科技") == "华夏智联科技"
