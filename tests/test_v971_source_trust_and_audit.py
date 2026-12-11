"""v9.7.1：来源可信度的域标签边界，与非标准审计意见的判定（审计 5 / 6）。"""

import pytest

from web_app.risk_engine import _annual_fact_health_flags, calculate_risk
from web_app.schemas import AnnualFact, CompanyProfile, FieldEvidence, ResearchExtraction
from web_app.search_service import _reliability


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.gov.cn/zhengce/x", 0.98),
        ("https://zxgk.court.gov.cn/x", 0.98),
        ("https://www.cninfo.com.cn/a", 0.98),
        ("https://www1.sse.com.cn/a", 0.98),
        ("https://www.szse.cn/a", 0.98),
        ("https://www.bse.cn/a", 0.97),
        ("https://www.qcc.com/firm/1", 0.78),
        ("https://data.eastmoney.com/x", 0.76),
        ("https://aiqicha.baidu.com/x", 0.75),
        ("https://www.pku.edu.cn/x", 0.82),
    ],
)
def test_reliability_keeps_official_and_business_sources(url, expected):
    assert _reliability(url) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.gov.cn.evil.com/x", 0.54),
        ("https://cninfo.com.cn.attacker.io/x", 0.54),
        ("https://notqcc.com/firm/1", 0.54),
        ("https://gov-cn.example.com/x", 0.54),
        ("https://fakesse.com.cn/", 0.67),
    ],
)
def test_reliability_does_not_trust_spoofed_hosts(url, expected):
    """仿冒域名不能靠「子串命中」白拿官方可信度（审计 5）。"""
    assert _reliability(url) == pytest.approx(expected)


def audited_issuer(opinion: str) -> ResearchExtraction:
    return ResearchExtraction(
        profile=CompanyProfile(
            company_name="南京钢铁股份有限公司", short_name="南钢股份", stock_code="600282",
            credit_code="91320000714085405J", legal_person="黄一新",
            registered_address="江苏省南京市六合区卸甲甸", registered_capital="616509.1011万元",
            company_status="存续", industry="黑色金属冶炼和压延加工业",
            controlling_shareholder="南京南钢产业发展有限公司",
            actual_controller="中国中信集团有限公司",
            field_evidence={"company_name": FieldEvidence(source_ids=["OFFICIAL"], confidence=.98)},
        ),
        identity_verified=True, overall_confidence=.95,
        annual_facts=[
            AnnualFact(year=2025, metric="审计意见", value=opinion, source_ids=["AR"], confidence=.98),
            AnnualFact(year=2025, metric="归母净利润", value="28.67亿元", source_ids=["AR"], confidence=.98),
            AnnualFact(year=2025, metric="经营活动现金流", value="正向净流入", source_ids=["AR"], confidence=.95),
        ],
    )


def test_standard_audit_opinion_is_still_clean():
    assert _annual_fact_health_flags(audited_issuer("标准无保留意见"))["clean_audit"] is True


@pytest.mark.parametrize("opinion", ["非标准无保留意见", "保留意见", "带强调事项段的无保留意见"])
def test_non_standard_audit_opinion_is_not_a_clean_bill(opinion):
    """「非标准无保留意见」里含有「标准无保留意见」，不能因此判成干净审计（审计 6）。"""
    assert _annual_fact_health_flags(audited_issuer(opinion))["clean_audit"] is False


@pytest.mark.parametrize("opinion", ["非标准无保留意见", "保留意见"])
def test_non_standard_audit_opinion_does_not_pass_as_low_risk(opinion):
    """一份非标意见 + 正利润 + 正现金流，不能得出「低风险、可常规授信」。"""
    result = calculate_risk(audited_issuer(opinion))
    assert result.risk_level != "低风险", (result.risk_score, result.risk_level)
