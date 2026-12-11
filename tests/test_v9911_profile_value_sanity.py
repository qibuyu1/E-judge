"""华为技术有限公司真实报告暴露的三个档案脏值（v9.9.1 补丁）。

报告里出现过的错误值：
- 法定代表人「独资」—— 来源写的是「企业类型：有限责任公司（法人独资）」，被当成法人姓名；
- 注册地址「深圳市龙岗区坂田华为总部办公楼附近公司」—— 尾部是页面导航文字；
- 注册地址「｜ 深圳市龙岗区坂田华为总部办公楼 ｜ ｜ 注册资本 ｜ …」—— 整行 markdown 表格；
- 成立日期「1987-09-1」—— 正确值是 1987-09-15，日被截成一位。
"""

from __future__ import annotations

from web_app.profile_quality import clean_profile_value
from web_app.report_service import _backfill_profile_from_sources
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource


def _source(source_id: str = "R1", **overrides) -> SearchSource:
    base = dict(
        id=source_id,
        title="华为技术有限公司_企业工商信息",
        url="https://www.tianyancha.com/company/100565769",
        snippet="",
        text="",
        reliability=0.95,
        fetched=True,
    )
    base.update(overrides)
    return SearchSource(**base)


def _extraction(**profile_overrides) -> ResearchExtraction:
    profile = CompanyProfile(company_name="华为技术有限公司", **profile_overrides)
    return ResearchExtraction(profile=profile)


# ---- 法定代表人：不能把企业类型当成姓名 ------------------------------------


def test_legal_person_rejects_solo_proprietorship_token() -> None:
    assert clean_profile_value("legal_person", "独资") == ""


def test_legal_person_rejects_business_type_sentence() -> None:
    assert clean_profile_value("legal_person", "有限责任公司（法人独资）") == ""


def test_legal_person_keeps_a_real_name() -> None:
    assert clean_profile_value("legal_person", "赵明路") == "赵明路"


def test_legal_person_still_reads_a_name_followed_by_other_fields() -> None:
    assert clean_profile_value("legal_person", "赵明路 关联企业 3 复制") == "赵明路"


# ---- 注册地址：不能带页面导航和表格列 --------------------------------------


def test_registered_address_drops_navigation_tail() -> None:
    assert (
        clean_profile_value("registered_address", "深圳市龙岗区坂田华为总部办公楼 附近公司")
        == "深圳市龙岗区坂田华为总部办公楼"
    )


def test_registered_address_drops_a_glued_navigation_tail() -> None:
    """线上报告实际输出的就是不带空格的形式。"""
    assert (
        clean_profile_value("registered_address", "深圳市龙岗区坂田华为总部办公楼附近公司")
        == "深圳市龙岗区坂田华为总部办公楼"
    )


def test_registered_address_drops_markdown_table_columns() -> None:
    cleaned = clean_profile_value(
        "registered_address",
        "| 深圳市龙岗区坂田华为总部办公楼 | | 注册资本 | 4,104,113.182万元 | | 主要股东 | 华为投资控股有限公司持股100% |",
    )
    assert cleaned == "深圳市龙岗区坂田华为总部办公楼"


def test_registered_address_keeps_a_clean_address() -> None:
    assert (
        clean_profile_value("registered_address", "广东省深圳市龙岗区坂田街道华为总部办公楼")
        == "广东省深圳市龙岗区坂田街道华为总部办公楼"
    )


# ---- 成立日期：一位的日要用来源里的完整日期补齐 ----------------------------


def test_established_date_is_completed_from_sources() -> None:
    extraction = _extraction(established_date="1987-09-1")
    sources = [_source(text="统一社会信用代码：914403001922038216 成立日期：1987-09-15 复制")]

    _backfill_profile_from_sources(extraction, sources)

    assert extraction.profile.established_date == "1987-09-15"


def test_established_date_is_not_overwritten_by_a_different_date() -> None:
    extraction = _extraction(established_date="1998-11-2")
    sources = [_source(text="成立日期：1987-09-15")]

    _backfill_profile_from_sources(extraction, sources)

    assert extraction.profile.established_date == "1998-11-2"
