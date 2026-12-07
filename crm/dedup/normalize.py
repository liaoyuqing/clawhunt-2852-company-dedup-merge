"""核心名规范化（无任何外部依赖，可被 ORM 直接复用）。

核心名 = 规范化名称去掉括号内容与组织形式后缀。
- 括号内容：半角/全角圆括号、方括号、中文方头括号内的内容整体去掉（如地区的「（北京）」）；
- 组织形式后缀：见 DEFAULT_ORG_SUFFIXES，可用环境变量 CRM_ORG_SUFFIXES 覆盖（逗号分隔）；
- 其余：NFKC 归一（全角转半角）、去空白与常见分隔符、拉丁字母小写。
"""
from __future__ import annotations

import os
import re
import unicodedata

# 组织形式后缀表：按长度降序匹配，避免「有限公司」抢先匹配「股份有限公司」。
DEFAULT_ORG_SUFFIXES: tuple[str, ...] = (
    "集团股份有限公司",
    "股份有限公司",
    "集团有限责任公司",
    "有限责任公司",
    "集团有限公司",
    "有限公司",
    "分公司",
    "集团",
    "公司",
)

_BRACKET_RE = re.compile(r"[（(【\[][^）)】\]]*[）)】\]]")
_SEPARATOR_RE = re.compile(r"[\s\u3000·•・.,，、;；:：\-_/\\|]+")

_ENV_SUFFIX_VAR = "CRM_ORG_SUFFIXES"


def configured_suffixes() -> tuple[str, ...]:
    """读取环境变量覆盖的后缀表，并按长度降序返回（最长优先）。"""
    raw = os.environ.get(_ENV_SUFFIX_VAR, "").strip()
    items = [item.strip() for item in raw.split(",") if item.strip()] if raw else list(DEFAULT_ORG_SUFFIXES)
    return tuple(sorted(dict.fromkeys(items), key=len, reverse=True))


def normalize_core_name(name: str | None, suffixes: tuple[str, ...] | None = None) -> str:
    """返回用于查重比对的规范化核心名；输入为空时返回空串。"""
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", str(name)).strip()
    if not text:
        return ""
    # 1) 去掉括号及其内容（地区、备注等不参与核心名比对）。
    text = _BRACKET_RE.sub("", text)
    # 2) 去掉空白与分隔符。
    text = _SEPARATOR_RE.sub("", text)
    # 3) 拉丁字母统一小写（中文不受影响）。
    text = text.lower()
    # 4) 反复剥离组织形式后缀，最多两轮（如「集团有限公司」→「XX集团」）。
    table = suffixes if suffixes is not None else configured_suffixes()
    for _ in range(2):
        for suffix in table:
            if len(text) > len(suffix) and text.endswith(suffix):
                text = text[: -len(suffix)]
                break
        else:
            break
    return text


def format_core_name(name: str | None) -> str:
    """给日志/接口用的可读包装。"""
    return normalize_core_name(name)
