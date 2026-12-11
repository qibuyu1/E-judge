"""v9.9.4（审计 52/53）：中文否定漏判 + 主体核验失败只说"服务内部错误"。

真实查询复现（第 52 项）：中国石油天然气股份有限公司的公开材料里有
「公司不属于失信被执行人」这类表述，`_keyword_is_negated` 只认
「不存在/未发生/未被/没有/无」，「不属于/并非/不是」一个都不认，
于是这句话被判成"公司是失信被执行人"，一条 medium 决策卡就这样进了
一份 AAA 央企的尽调报告。

第 53 项：用已退市的 300104 查询时，管线正确拒绝了（拿不到可核验的主体），
但 `user_safe_error` 里没有 `ResearchUnavailableError` 的分支，
用户看到的是「服务内部错误，请稍后重试；如持续失败请联系管理员」。
用户照着这句话能做的只有一件事：再点一次。
"""

from __future__ import annotations

from web_app import risk_engine
from web_app.report_service import ResearchUnavailableError
from web_app.task_manager import _DEFAULT_SAFE_ERROR, user_safe_error

DENIAL_PHRASES = (
    "公司不属于失信被执行人",
    "公司并非失信被执行人",
    "公司不是失信被执行人",
    "公司未属于失信被执行人名单",
    "该等情形不构成失信",
)


def test_buzaiyu_bingfei_bushi_are_all_denials() -> None:
    for phrase in DENIAL_PHRASES:
        assert risk_engine._keyword_is_negated(phrase, "失信") is True, phrase


def test_denied_judicial_status_contributes_no_risk_weight() -> None:
    for phrase in DENIAL_PHRASES:
        assert risk_engine._status_factor(phrase) == 0.0, phrase


def test_denied_keyword_is_not_counted_as_active() -> None:
    for phrase in DENIAL_PHRASES:
        assert risk_engine._has_active(phrase, ("失信", "被执行")) is False, phrase


def test_affirmative_statement_is_still_active() -> None:
    """否定词收宽了，但不能把肯定句一起吃掉。"""
    affirmatives = (
        "公司被列为失信被执行人",
        "公司及其法定代表人被限制高消费",
        "中国石油天然气股份有限公司被列为失信被执行人",
        "公司存在失信被执行记录",
    )
    for phrase in affirmatives:
        assert risk_engine._has_active(phrase, ("失信", "限制高消费")) is True, phrase
        assert risk_engine._status_factor(phrase) == 1.0, phrase


def test_non_operating_occupation_is_still_a_fact() -> None:
    """「非经营性资金占用」里的「非」不能把「占用」判成否定。"""
    assert risk_engine._keyword_is_negated("存在非经营性资金占用", "占用") is False


def test_identity_failure_tells_the_user_what_to_fix() -> None:
    exc = ResearchUnavailableError(
        "无法从公开来源稳定核验该企业主体，请输入更完整的企业名称或代码。",
        code="IDENTITY_NOT_VERIFIED",
    )
    message = user_safe_error(exc)
    assert message != _DEFAULT_SAFE_ERROR
    assert "名称" in message or "代码" in message


def test_no_relevant_sources_has_its_own_message() -> None:
    identity = user_safe_error(
        ResearchUnavailableError("拿不到主体", code="IDENTITY_NOT_VERIFIED")
    )
    sources = user_safe_error(
        ResearchUnavailableError("没证据", code="NO_RELEVANT_SOURCES")
    )
    assert identity != sources


def test_uncoded_research_error_falls_back_safely() -> None:
    message = user_safe_error(ResearchUnavailableError("内部路径 D:/secret/path 崩了"))
    assert message != _DEFAULT_SAFE_ERROR
    assert "secret" not in message


def test_research_error_message_never_echoes_exception_text() -> None:
    exc = ResearchUnavailableError(
        "sk-livedemo1234567890 调用失败", code="IDENTITY_NOT_VERIFIED"
    )
    message = user_safe_error(exc)
    assert "sk-livedemo" not in message
