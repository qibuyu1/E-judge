"""v9.6 主体锁定加固回归测试。

对应 docs/audit-phase2.md 第五节 P1–P6 与第一节 #1：
信用代码、公司名、股票代码、注册地址、股东名单都可能指向错的那家公司。
"""

from __future__ import annotations

import asyncio

from web_app.evidence_parser import _issuer_legal_name, deterministic_identity
from web_app.listed_profile_resolver import (
    ListedCompanyProfile,
    _fill_profile_from_visible_text,
    _market,
    _tonghuashun_profile,
)
from web_app.listed_relations_resolver import _bundle_from_rows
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


def test_non_stock_six_digit_code_has_no_market():
    # 113xxx 是可转债、510xxx 是 ETF，都不是 A 股股票代码。
    # 旧实现把认不出的代码一律当北交所，于是会给转债/基金拼出 0.113001 这样的行情地址。
    assert _market("113001") == ("", "")
    assert _market("510300") == ("", "")


def test_stock_code_market_mapping_unchanged():
    assert _market("600000") == ("SH", "1")
    assert _market("000001") == ("SZ", "0")
    assert _market("830799") == ("BJ", "0")


class _PageClient:
    """只回一页固定 HTML 的 httpx.AsyncClient 替身。"""

    def __init__(self, page: str) -> None:
        self._page = page

    async def get(self, url: str, **_kwargs: object) -> object:
        return type("_Response", (), {"status_code": 200, "text": self._page})()


# 同花顺按代码分站，但请求出错时会返回别家公司的页；这里整页都在讲中国建筑(601668)。
_OTHER_COMPANY_PAGE = """
<html><head><title>中国建筑(601668)公司资料</title></head><body>
公司名称：中国建筑股份有限公司
证券代码：601668
法人代表：郑学选
注册资本：416199.016万人民币
成立日期：2007-12-10
注册地址：北京市海淀区三里河路15号
办公地址：北京市海淀区三里河路15号中建大厦
经营状态：存续
所属行业：建筑装饰
控股股东：中国建筑集团有限公司
实际控制人：国务院国有资产监督管理委员会
公司网址：www.cscec.com
产品名称：房屋建筑工程、基础设施建设与投资、房地产开发与投资、勘察设计
统一社会信用代码：91110000710935082F
经营范围：国内外土木工程、房屋建筑工程、市政工程、公路工程的勘察、设计、施工、安装与咨询；
承担我国对外经济援助项目；房地产开发经营；实业投资；进出口业务；机械设备租赁；
工程技术研发与技术服务；工程总承包；项目管理；物业管理；建筑材料销售。
公司简介：中国建筑股份有限公司是全球最大的投资建设集团之一，业务覆盖房屋建筑、基础设施、
房地产开发与投资、勘察设计等板块，连续多年位居《财富》世界五百强前列，经营区域遍布
境内全部省、自治区、直辖市以及境外一百多个国家和地区，拥有建筑工程施工总承包特级资质。
</body></html>
"""


def test_tonghuashun_rejects_page_of_another_company():
    # 查询 600000（浦发银行）时拿回中国建筑的整套档案，会被标成 verified=True，
    # 因为这个分支把入参 code 直接写进了 profile.stock_code，验证等于拿入参和它自己比。
    assert asyncio.run(_tonghuashun_profile("600000", _PageClient(_OTHER_COMPANY_PAGE))) is None


def test_tonghuashun_accepts_page_of_the_requested_company():
    profile = asyncio.run(_tonghuashun_profile("601668", _PageClient(_OTHER_COMPANY_PAGE)))
    assert profile is not None
    assert profile.company_name == "中国建筑股份有限公司"


def _shareholder_names(rows: list[dict[str, str]], issuer_name: str) -> list[str]:
    _source, relationships = _bundle_from_rows(
        code="600000",
        issuer_name=issuer_name,
        report_name="RPT_TOP10",
        purpose="十大股东",
        rows=rows,
        period="2025-12-31",
    )
    return [item.source_name for item in relationships]


def test_issuer_channel_accounts_are_not_shareholders():
    # 回购专用证券账户、客户信用担保证券账户是发行人自己的通道账户。
    # 旧实现只做 holder == issuer_name 精确比较，于是发行人被自己的回购专户"持股"，
    # 在关联图谱里凭空多出一条 confidence=0.94 的持股边。
    rows = [
        {"HOLDER_NAME": "上海浦东发展银行股份有限公司回购专用证券账户", "HOLDER_RANK": "1", "HOLD_RATIO": "1.2"},
        {"HOLDER_NAME": "上海浦东发展银行股份有限公司", "HOLDER_RANK": "2", "HOLD_RATIO": "0.9"},
        {"HOLDER_NAME": "客户信用交易担保证券账户", "HOLDER_RANK": "3", "HOLD_RATIO": "0.7"},
        {"HOLDER_NAME": "中国移动通信集团有限公司", "HOLDER_RANK": "4", "HOLD_RATIO": "8.4"},
    ]
    assert _shareholder_names(rows, "上海浦东发展银行股份有限公司") == ["中国移动通信集团有限公司"]


def test_group_parent_is_kept_as_shareholder():
    # 集团母公司的名称以发行人全称为前缀，但它是真正的控股股东，
    # 剔除"发行人自己"时不能顺手把它删掉，否则最强的一条持股证据就没了。
    rows = [
        {"HOLDER_NAME": "中国石油天然气集团有限公司", "HOLDER_RANK": "1", "HOLD_RATIO": "82.0"},
    ]
    assert _shareholder_names(rows, "中国石油天然气股份有限公司") == ["中国石油天然气集团有限公司"]
