"""v9.8.0 回归：审计 16/17/18/19。

这四条都属于"证据文本判读"层面的错，共同特征是：输入换一种同样合法的写法，
结论就翻面。所以测试用例都直接钉在"同一事实的两种写法应当同分"上。
"""

from web_app.risk_engine import (
    RiskDimension,
    _contextual_cap,
    _is_negative_value,
    _personalized_suggestions,
    calculate_risk,
)
from web_app.schemas import AnnualFact

from tests.test_risk_engine import verified_extraction


def test_contextual_cap_takes_strictest_branch_not_first_match():
    """审计 16：一句话里既有关联交易又有诉讼时，取更严的那个上限。"""
    amount = 1.2e8
    with_related = _contextual_cap("关联交易纠纷引发诉讼，涉案金额1.2亿元", amount)
    without_related = _contextual_cap("合同纠纷引发诉讼，涉案金额1.2亿元", amount)
    # 删掉"关联交易"四字不应让上限变宽松——说明原先是被先命中的宽松分支截住了。
    assert with_related == without_related
    assert with_related >= 80


def test_contextual_cap_keeps_normal_and_disaster_fast_paths():
    """上限收敛不能把"正常担保"和灾难词这两个刻意的早退改掉。"""
    assert _contextual_cap("为关联方提供正常经营担保", 0) == 22
    assert _contextual_cap("被列为失信被执行人且已破产", 0) == 100


def test_prior_year_loss_phrase_is_not_current_year_loss():
    """审计 17：'上年同期亏损'修饰的是去年，不是当期。"""
    assert _is_negative_value("1.2亿元，上年同期亏损") is False
    assert _is_negative_value("净利润1.2亿元，去年同期亏损0.3亿元") is False
    # 真正的当期亏损仍要识别出来。
    assert _is_negative_value("亏损1.2亿元") is True
    assert _is_negative_value("净利润为-1.2亿元") is True


def test_two_profitable_years_do_not_claim_consecutive_losses():
    """审计 17 端到端：两年都盈利，不能出"连续2个年度亏损"的结论。"""
    extraction = verified_extraction()
    extraction.annual_facts.extend(
        [
            AnnualFact(year=2024, metric="净利润", value="1.2亿元，上年同期亏损", confidence=0.9),
            AnnualFact(year=2025, metric="净利润", value="1.5亿元，上年同期亏损", confidence=0.9),
        ]
    )
    result = calculate_risk(extraction)
    assert "连续" not in result.brief
    assert "亏损" not in result.brief


def test_mitigants_see_annual_fact_disaster_signals():
    """审计 18：年报里的"无法表示意见"必须挡住"未形成灾难性风险闭环"这句缓释。"""
    extraction = verified_extraction()
    extraction.annual_facts.append(
        AnnualFact(year=2025, metric="审计意见", value="无法表示意见", confidence=0.95)
    )
    result = calculate_risk(extraction)
    mitigants = " / ".join(result.credit_judgment["mitigants"])
    assert "未形成失信、破产或重大违约" not in mitigants


def _dimension(key: str, name: str, score: float) -> RiskDimension:
    return RiskDimension(name=name, key=key, score=score, weight=0.2, contribution=0, evidence="证据")


def test_grade_action_survives_suggestion_truncation():
    """审计 19：维度建议再多，也不能把分档结论挤掉。"""
    dimensions = [
        _dimension("judicial", "司法涉诉", 60),
        _dimension("equity", "股权与控制", 55),
        _dimension("transaction", "关联交易", 50),
        _dimension("disclosure", "信息披露", 45),
    ]
    for grade, expected in (("高", "暂停新增无保障信用敞口"), ("中", "有条件准入")):
        actions = _personalized_suggestions(verified_extraction(), grade, dimensions, 0.9)
        assert len(actions) <= 3
        assert any(expected in item for item in actions), actions


def test_low_grade_action_also_survives():
    dimensions = [_dimension("judicial", "司法涉诉", 40)]
    actions = _personalized_suggestions(verified_extraction(), "低", dimensions, 0.9)
    assert len(actions) <= 3
    assert any("常规" in item or "监测" in item for item in actions), actions
