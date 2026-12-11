"""批次 A：事实归属、否定词边界、金额量级（审计第 2/3/4 条）。

每条用例对应 `docs/audit-phase2.md` 里的实测复现，断言的是"审计描述的错误不再发生"。
"""

import pytest

from web_app.deepseek_client import _amount_parts
from web_app.evidence_parser import explicit_risk_signals
from web_app.query_utils import parse_entity_query
from web_app.risk_engine import _amount_multiplier, _amount_to_yuan, _extract_amount_from_text, _keyword_is_negated
from web_app.schemas import IdentityResolution, SearchSource


def source(sid: str, title: str, text: str, purpose: str = "司法执行与监管风险", reliability: float = 0.9):
    return SearchSource(
        id=sid,
        title=title,
        url=f"https://example.com/{sid}",
        snippet=text,
        text=text,
        source_type="tavily_search_result",
        provider="tavily",
        search_purpose=purpose,
        search_score=0.9,
        reliability=reliability,
        fetched=True,
    )


def signals_for(target: str, title: str, text: str):
    entity = parse_entity_query(target)
    identity = IdentityResolution(company_name=target, source_ids=["S1"], confidence=0.95, verified=True)
    return explicit_risk_signals(entity, identity, [source("S1", title, text)])


# --- 审计第 2 条：别家的失信不能记到目标公司头上 -------------------------------


def test_other_company_default_record_is_not_attributed_to_target():
    """标题是河北某某置业的诉讼公告，正文只提一句目标公司作关联方备查。"""
    signals = signals_for(
        "河南华英农业发展股份有限公司",
        "河北某某置业有限公司重大诉讼公告",
        "河北某某置业有限公司被列为失信被执行人，执行标的1.2亿元。"
        "本行客户名单中提及河南华英农业发展股份有限公司（仅作为关联方备查）。",
    )
    assert signals == []


def test_target_company_in_same_clause_still_produces_signal():
    """同名同句的主体，仍然要正常产出信号。"""
    signals = signals_for(
        "河南华英农业发展股份有限公司",
        "河南华英农业发展股份有限公司公告",
        "河南华英农业发展股份有限公司被列为失信被执行人，案号(2024)豫01执123号。",
    )
    assert any("失信" in signal.title for signal in signals)


# --- 审计第 3 条：否定只在同一分句、关键词之前生效 -----------------------------


def test_mitigation_clause_does_not_erase_default_record():
    """'对公司经营无重大影响' 是修饰影响程度，不是否认失信存在。"""
    signals = signals_for(
        "河南华英农业发展股份有限公司",
        "河南华英农业发展股份有限公司关于被列为失信被执行人的公告",
        "河南华英农业发展股份有限公司被列为失信被执行人，该事项对公司经营无重大影响。",
    )
    assert any("失信" in signal.title for signal in signals)


def test_negation_before_keyword_in_same_clause_still_suppresses():
    """真正的否认仍然要把信号压掉。"""
    signals = signals_for(
        "河南华英农业发展股份有限公司",
        "河南华英农业发展股份有限公司澄清公告",
        "河南华英农业发展股份有限公司未被列入失信被执行人名单。",
    )
    assert not any("失信" in signal.title for signal in signals)


def test_mitigation_clause_does_not_erase_litigation_after_negated_clause():
    """'公司无重大诉讼，系失信被执行人'：前半句否认诉讼，后半句是事实陈述。"""
    signals = signals_for(
        "河南华英农业发展股份有限公司",
        "河南华英农业发展股份有限公司公告",
        "河南华英农业发展股份有限公司无重大诉讼，系失信被执行人。",
    )
    titles = " ".join(signal.title for signal in signals)
    assert "失信" in titles
    assert "重大诉讼" not in titles


@pytest.mark.parametrize(
    ("text", "keyword", "expected"),
    [
        ("公司涉及诉讼5000万元，对公司无重大影响", "诉讼", False),
        ("公司无重大诉讼", "诉讼", True),
        ("公司未被列入失信被执行人名单", "失信被执行人", True),
        ("公司不存在重大诉讼", "诉讼", True),
        ("报告期内公司无重大违规，受到行政处罚", "行政处罚", False),
        ("公司已被列为失信被执行人，尚未清偿", "失信被执行人", False),
    ],
)
def test_keyword_negation_respects_clause_boundary(text, keyword, expected):
    assert _keyword_is_negated(text, keyword) is expected


# --- 审计第 4 条：金额单位不能丢 ------------------------------------------------


def test_amount_unit_multiplier_handles_compound_units():
    assert _amount_multiplier("万亿元") == pytest.approx(1e12)
    assert _amount_multiplier("千万元") == pytest.approx(1e7)
    assert _amount_multiplier("百万元") == pytest.approx(1e6)
    assert _amount_multiplier("亿元") == pytest.approx(1e8)
    assert _amount_multiplier("万元") == pytest.approx(1e4)
    assert _amount_multiplier("千元") == pytest.approx(1e3)
    assert _amount_multiplier(None) == pytest.approx(1.0)


def test_amount_to_yuan_keeps_compound_unit_orders_of_magnitude():
    assert _amount_to_yuan(1.2, "亿元") == pytest.approx(120_000_000.0)
    assert _amount_to_yuan(3000, "万元") == pytest.approx(30_000_000.0)
    assert _amount_to_yuan(1.2, "千万元") == pytest.approx(12_000_000.0)
    assert _amount_to_yuan(2.5, "万亿元") == pytest.approx(2.5e12)


def test_extract_amount_from_text_keeps_compound_unit_orders_of_magnitude():
    assert _extract_amount_from_text("涉案金额1.2亿元") == pytest.approx(120_000_000.0)
    assert _extract_amount_from_text("涉案金额3,000万元") == pytest.approx(30_000_000.0)
    assert _extract_amount_from_text("涉案金额1.2千万元") == pytest.approx(12_000_000.0)
    assert _extract_amount_from_text("涉案金额2.5万亿元") == pytest.approx(2.5e12)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.2亿元", (1.2, "亿元")),
        ("3,000万元", (3000.0, "万元")),
        ("2.5 亿", (2.5, "亿")),
        ("1.2千万元", (1.2, "千万")),
        (5000, (5000.0, None)),
        (None, (None, None)),
    ],
)
def test_model_amount_keeps_its_unit(raw, expected):
    """模型把单位写进 amount 字段时，单位必须回填到 amount_unit。"""
    assert _amount_parts(raw) == expected
