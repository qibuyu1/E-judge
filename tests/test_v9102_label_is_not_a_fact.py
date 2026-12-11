"""天眼查/企查查的空栏目头不能变成风险事实。

真实报告里「中国石油天然气股份有限公司」被判成失信被执行人，来源是两个：
2026 年跟踪评级报告 PDF 和天眼查详情页。天眼查页面在 0 条记录时同样渲染
「失信被执行人」「被执行人」「限制高消费」「股权冻结」这些**栏目名**，
而 `ADVERSE_SIGNAL_PATTERNS` 里的正则只要看到这四个词就出信号，
于是四张中风险决策卡全部来自空栏目。
"""

from __future__ import annotations

import re

from web_app.evidence_parser import (
    ADVERSE_SIGNAL_PATTERNS,
    _risk_match_is_asserted,
    explicit_risk_signals,
)
from web_app.query_utils import parse_entity_query
from web_app.schemas import IdentityResolution, SearchSource

TARGET = "中国石油天然气股份有限公司"


def _identity() -> IdentityResolution:
    return IdentityResolution(
        company_name=TARGET,
        short_name="中国石油",
        aliases=["中国石油", "中石油"],
        verified=True,
        confidence=0.95,
        source_ids=["S1"],
    )


def _source(text: str) -> SearchSource:
    return SearchSource(
        id="S1",
        title=f"{TARGET} - 天眼查",
        url="https://www.tianyancha.com/company/5104807",
        text=text,
        reliability=0.76,
        fetched=True,
    )


def _titles(text: str) -> set[str]:
    entity = parse_entity_query(TARGET)
    return {signal.title for signal in explicit_risk_signals(entity, _identity(), [_source(text)])}


def _pattern(title: str) -> re.Pattern[str]:
    for _, candidate, _, pattern in ADVERSE_SIGNAL_PATTERNS:
        if candidate == title:
            return pattern
    raise AssertionError(f"没有这条信号：{title}")


def test_empty_section_headings_do_not_become_findings():
    text = (
        f"{TARGET} 工商信息 失信被执行人 0 被执行人 0 "
        "限制高消费 0 股权冻结 0 司法案件 0 开庭公告 0"
    )
    assert _titles(text) == set()


def test_a_real_失信_record_is_still_captured():
    text = (
        f"{TARGET}被列为失信被执行人，执行案号（2021）京0108执1234号，"
        "执行标的100万元，执行法院：北京市海淀区人民法院"
    )
    assert "被列为失信被执行人" in _titles(text)


def test_case_element_alone_is_enough_for_being_executed():
    text = f"{TARGET} 被执行人 执行法院：北京市海淀区人民法院 立案日期 2021-03-01"
    assert "被执行风险" in _titles(text)


def test_assertion_verb_without_a_case_number_is_enough():
    text = f"{TARGET}已被列入失信被执行人名单"
    assert "被列为失信被执行人" in _titles(text)


def test_frozen_shares_need_an_assertion():
    assert "股权冻结" not in _titles(f"{TARGET} 股权冻结 0")
    asserted = _titles(f"{TARGET} 股权冻结 冻结股权数额：5000万元")
    assert "股权冻结" in asserted


def test_other_signals_are_not_gated():
    text = f"{TARGET}收到行政处罚决定书，罚款2万元"
    assert "行政处罚或监管措施" in _titles(text)


def test_helper_rejects_a_bare_heading():
    text = f"{TARGET} 失信被执行人 0"
    match = _pattern("被列为失信被执行人").search(text)
    assert match is not None
    assert _risk_match_is_asserted(text, match, "被列为失信被执行人") is False


def test_helper_accepts_an_assertion():
    text = f"{TARGET}被列为失信被执行人"
    match = _pattern("被列为失信被执行人").search(text)
    assert match is not None
    assert _risk_match_is_asserted(text, match, "被列为失信被执行人") is True
