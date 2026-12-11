"""v9.6 主体锁定加固回归测试。

对应 docs/audit-phase2.md 第五节 P1–P6 与第一节 #1：
信用代码、公司名、股票代码、注册地址、股东名单都可能指向错的那家公司。
"""

from __future__ import annotations

from web_app.evidence_parser import _issuer_legal_name, deterministic_identity
from web_app.listed_profile_resolver import ListedCompanyProfile, _fill_profile_from_visible_text
from web_app.profile_quality import profile_value_quality
from web_app.query_utils import parse_entity_query
from web_app.schemas import SearchSource

# 91320000714085405J 是南钢股份真实统一社会信用代码，校验位 J 由 GB32100 权重算出。
VALID_CREDIT = "91320000714085405J"
# 同长度、同字符集，但按 GB32100 权重算出的校验位应为 U，因此非法。
BAD_CREDIT = "91310000000000000X"


def test_valid_credit_code_outranks_invalid():
    assert profile_value_quality("credit_code", VALID_CREDIT) > profile_value_quality("credit_code", BAD_CREDIT)


def test_invalid_credit_code_gets_no_bonus():
    # 非信用代码字段的基线分是 1.0；非法码只配拿基线分，不该有专属加分。
    assert profile_value_quality("credit_code", BAD_CREDIT) == 1.0
    assert profile_value_quality("credit_code", VALID_CREDIT) == 2.0


def test_registered_address_ignores_office_address_fallback():
    # 注册地址是工商登记的法律义务项，办公地址不能顶替。
    page = "<html><body>办公地址：北京市朝阳区建国路88号SOHO现代城A座18层</body></html>"
    profile = _fill_profile_from_visible_text(ListedCompanyProfile(stock_code="600000"), page)
    assert profile.registered_address == ""


def test_registered_address_still_parsed_from_its_own_label():
    page = "<html><body>注册地址：上海市浦东新区世纪大道100号</body></html>"
    profile = _fill_profile_from_visible_text(ListedCompanyProfile(stock_code="600000"), page)
    assert "世纪大道100号" in profile.registered_address


# 目标公司的法定全称紧贴信用代码；担保人只是同页被提及，距代码 70 字。
CREDIT_PAGE_TEXT = (
    "浙江华鼎精密机械股份有限公司 统一社会信用代码：91320000714085405J。"
    "公司主营精密机械零部件的研发与生产销售，产品覆盖工业机器人减速器和谐波传动装置，"
    "2025年度实现营业收入约三十八亿元，同比增长百分之十二。"
    "杭州担保有限公司为上述贷款提供连带责任保证。"
)
TARGET_NAME = "浙江华鼎精密机械股份有限公司"


def _credit_source() -> SearchSource:
    return SearchSource(
        id="credit-code-source",
        title="企业信用信息公示",
        url="https://www.gsxt.gov.cn/credit/91320000714085405J",
        snippet="浙江华鼎精密机械股份有限公司 统一社会信用代码：91320000714085405J。",
        text=CREDIT_PAGE_TEXT,
        provider="tavily",
        search_query="91320000714085405J",
        search_purpose="企业身份核验",
        search_score=0.95,
        reliability=0.97,
        fetched=True,
    )


def test_credit_code_binds_the_name_next_to_the_code():
    # 整页出现过的公司名都算命中时，两个候选得分完全打平，旧代码用 -len 决胜，
    # 8 字的担保人会压过 14 字的目标公司。代码类查询只认与代码就近共现的名字。
    resolution = deterministic_identity(parse_entity_query(VALID_CREDIT), [_credit_source()])
    assert resolution.company_name == TARGET_NAME


def test_issuer_legal_name_binds_the_name_next_to_the_code():
    # 同一处 -len 决胜也在 _issuer_legal_name 里，证券代码兜底取法定全称时会踩。
    name, _source_ids, _confidence = _issuer_legal_name(VALID_CREDIT, "华鼎", [_credit_source()])
    assert name == TARGET_NAME
