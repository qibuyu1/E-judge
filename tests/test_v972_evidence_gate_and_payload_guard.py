from web_app.deepseek_client import DeepSeekResponseError, _normalize_payload
from web_app.risk_engine import calculate_risk
from web_app.schemas import (
    AnnualFact,
    CompanyProfile,
    DecisionAnalysis,
    FieldEvidence,
    IdentityResolution,
    ResearchExtraction,
)
from web_app.task_manager import task_manager

BARE_PROFILE = CompanyProfile(
    company_name="空证据测试企业",
    credit_code="91300000000000000X",
    legal_person="某负责人",
    registered_address="某地",
    registered_capital="1亿元",
    company_status="存续",
    established_date="2010-01-01",
    industry="制造业",
    business_scope="制造业相关业务",
    controlling_shareholder="某股东",
    actual_controller="某控制人",
    field_evidence={"company_name": FieldEvidence(source_ids=["S1"], confidence=.95)},
)


def bare_extraction() -> ResearchExtraction:
    """审计 7 的复现场景：工商画像填满，但司法与财务两个关键通道全空。"""
    return ResearchExtraction(
        profile=BARE_PROFILE,
        identity_verified=True,
        overall_confidence=.9,
        missing_fields=["司法涉诉信息", "财务数据"],
    )


# 审计 7：什么都没查到，不能渲染成"低风险可授信"


def test_empty_risk_channels_are_not_scorable():
    result = calculate_risk(bare_extraction())
    assert result.scorable is False
    assert result.risk_score is None
    assert result.risk_level == "证据不足"


def test_empty_risk_channels_do_not_claim_low_risk():
    result = calculate_risk(bare_extraction())
    assert result.risk_level != "低风险"
    assert "低风险" not in (result.brief or "")


def test_one_financial_fact_is_enough_to_stay_scorable():
    extraction = bare_extraction()
    extraction.annual_facts.append(
        AnnualFact(year=2025, metric="审计意见", value="标准无保留意见", confidence=.95)
    )
    result = calculate_risk(extraction)
    assert result.scorable is True
    assert result.risk_level == "低风险"


def test_one_judicial_event_is_enough_to_stay_scorable():
    from web_app.schemas import JudicialEvent

    extraction = bare_extraction()
    extraction.judicial_events.append(
        JudicialEvent(event_type="诉讼", title="买卖合同纠纷", severity=60, confidence=.9)
    )
    assert calculate_risk(extraction).scorable is True


# 审计 8：模型换个键名交白卷时，必须抛错让 repair/重试生效


def test_chinese_top_level_keys_are_rejected():
    payload = {"风险信号": [{"category": "司法执行", "title": "失信被执行人", "severity": 98}]}
    try:
        _normalize_payload(ResearchExtraction, payload)
    except DeepSeekResponseError:
        return
    raise AssertionError("中文顶层键没有被识别为无效响应")


def test_wrapped_payload_is_rejected():
    payload = {"extraction": {"risk_signals": []}}
    try:
        _normalize_payload(ResearchExtraction, payload)
    except DeepSeekResponseError:
        return
    raise AssertionError("被外层包住的响应没有被识别为无效响应")


def test_empty_object_is_rejected():
    try:
        _normalize_payload(ResearchExtraction, {})
    except DeepSeekResponseError:
        return
    raise AssertionError("空对象没有被识别为无效响应")


def test_decision_payload_with_chinese_keys_is_rejected():
    payload = {"决策卡片": [{"title": "暂停新增敞口", "action": "暂停"}]}
    try:
        _normalize_payload(DecisionAnalysis, payload)
    except DeepSeekResponseError:
        return
    raise AssertionError("决策阶段的中文顶层键没有被识别为无效响应")


def test_partial_but_correct_payload_still_passes():
    payload = {
        "risk_signals": [{"category": "司法执行", "title": "失信被执行人", "severity": 98}],
        "unknown_extra_key": "模型多写的字段不该影响解析",
    }
    normalized = _normalize_payload(ResearchExtraction, payload)
    assert len(normalized["risk_signals"]) == 1


def test_identity_payload_is_unaffected():
    normalized = _normalize_payload(IdentityResolution, {"company_name": "某企业", "verified": True})
    assert normalized["company_name"] == "某企业"
    assert normalized["verified"] is True


# 审计 9：报告不能留内存副本，否则"已删除"是假承诺


def test_task_manager_keeps_no_in_memory_report_copy():
    assert not hasattr(task_manager, "_reports")
