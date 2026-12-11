"""企业状态（经营状态/登记状态）在"点号分隔"的工商表格文本里取不到（第 59 项）。

天眼查、企查查的移动版页面把字段渲染成 `经营状态. 存续. 所属地区. 广东省深圳市.`
这种点号分隔的形式，而抽取正则只认 `[:：]`，于是这一格在任何上市公司报告里都是空的。
"""

from __future__ import annotations

from web_app.report_service import _enrich_profile_fields
from web_app.schemas import CompanyProfile, ResearchExtraction
from web_app.search_service import SearchSource

TARGET = "万科企业股份有限公司"


def _extraction(**profile_fields) -> ResearchExtraction:
    return ResearchExtraction(profile=CompanyProfile(company_name=TARGET, **profile_fields))


def _source(text: str) -> SearchSource:
    return SearchSource(
        id="S1",
        title=f"{TARGET} - 天眼查",
        url="https://www.tianyancha.com/company/13637692",
        text=text,
        reliability=0.76,
        fetched=True,
    )


def test_dot_separated_status_is_extracted():
    extraction = _extraction()
    _enrich_profile_fields(
        extraction,
        [_source("经营状态. 存续. 所属地区. 广东省深圳市. 所属行业. 租赁和商务服务业.")],
    )
    assert extraction.profile.company_status == "存续"


def test_dot_separated_status_does_not_swallow_the_next_field():
    extraction = _extraction()
    _enrich_profile_fields(
        extraction,
        [_source("登记状态. 存续（在营、开业、在册）. 成立日期. 1984-05-30. 注册资本. 1193070.9471万人民币.")],
    )
    status = extraction.profile.company_status
    assert "存续" in status
    assert "成立日期" not in status
    assert "1984" not in status


def test_colon_separated_status_still_works():
    extraction = _extraction()
    _enrich_profile_fields(extraction, [_source("企业状态：吊销，未注销。法定代表人：张三")])
    assert extraction.profile.company_status.startswith("吊销")


def test_missing_status_stays_empty_instead_of_guessing():
    extraction = _extraction()
    _enrich_profile_fields(extraction, [_source("万科企业股份有限公司 2025 年年度报告摘要")])
    assert extraction.profile.company_status == ""
