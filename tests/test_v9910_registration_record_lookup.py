"""v9.9.10 上市公司统一社会信用代码与登记状态必须能稳定拿到（审计外第 48 项）"""

from __future__ import annotations

from web_app.query_utils import parse_entity_query
from web_app.report_service import _enrich_profile_fields, _followup_needs
from web_app.schemas import ResearchExtraction, SearchSource
from web_app.search_service import build_followup_plans

TARGET = "贵州茅台酒股份有限公司"

RECORD_PAGE_TEXT = (
    "工商信息 统一社会信用代码：9152000071430580XT 组织机构代码：71430580X "
    "注册号：520000000068765 经营状态：开业 成立日期：1999-11-20 "
    "法定代表人：陈华 注册资本：125619.78 万人民币"
)


def _source(source_id: str, purpose: str, text: str = "") -> SearchSource:
    return SearchSource(
        id=source_id,
        title=f"{TARGET}工商信息",
        url=f"https://www.tianyancha.com/company/{source_id}",
        text=text or f"{TARGET} 工商登记信息",
        reliability=0.76,
        fetched=True,
        search_purpose=purpose,
    )


def _complete_profile() -> ResearchExtraction:
    """除统一社会信用代码外字段都在，用来隔离"只缺信用代码"这一种情形。"""
    extraction = ResearchExtraction()
    profile = extraction.profile
    profile.company_name = TARGET
    profile.stock_code = "600519"
    profile.legal_person = "陈华"
    profile.registered_address = "贵州省仁怀市茅台镇"
    profile.registered_capital = "125619.78万人民币"
    profile.company_status = "存续"
    profile.established_date = "1999-11-20"
    profile.controlling_shareholder = "中国贵州茅台酒厂(集团)有限责任公司"
    profile.actual_controller = "贵州省人民政府国有资产监督管理委员会"
    profile.business_scope = "茅台酒及系列酒的生产与销售"
    profile.main_products = "茅台酒"
    return extraction


def test_registration_followup_is_restricted_to_record_carriers():
    plans = build_followup_plans(
        parse_entity_query("600519"),
        TARGET,
        need_profile=True,
        need_relationships=False,
        need_risk=False,
    )
    domains = tuple(plans[0].include_domains or ())
    assert "tianyancha.com" in domains
    assert "qcc.com" in domains
    assert "aiqicha.baidu.com" in domains


def test_registration_followup_query_drops_the_stock_code_hint():
    """带上 "600519" 会把结果拉向公告和年报 PDF，登记页反而排不进来。"""
    plans = build_followup_plans(
        parse_entity_query("600519"),
        TARGET,
        need_profile=True,
        need_relationships=False,
        need_risk=False,
    )
    assert "600519" not in plans[0].query
    assert TARGET in plans[0].query


def test_missing_credit_code_alone_requests_a_profile_followup():
    extraction = _complete_profile()
    sources = [_source(f"S{index}", "工商档案") for index in range(3)]
    need_profile, _, _ = _followup_needs(extraction, sources, set())
    assert need_profile is True


def test_present_credit_code_does_not_trigger_another_profile_followup():
    extraction = _complete_profile()
    extraction.profile.credit_code = "9152000071430580XT"
    sources = [_source(f"S{index}", "工商档案") for index in range(3)]
    need_profile, _, _ = _followup_needs(extraction, sources, set())
    assert need_profile is False


def test_record_page_text_fills_credit_code_and_status():
    extraction = _complete_profile()
    extraction.profile.credit_code = ""
    extraction.profile.company_status = ""
    source = _source("R9", "工商法定字段定向补全", text=RECORD_PAGE_TEXT)
    _enrich_profile_fields(extraction, [source])
    assert extraction.profile.credit_code == "9152000071430580XT"
    assert extraction.profile.company_status == "开业"
