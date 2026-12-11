"""档案字段的跨来源仲裁（第 62 项）。

实测标本：万科 000002 的「注册资本」取到 `2,273,627,871元`，
而天眼查登记页载明 11,930,709,471 元。21 个候选档案来源里混着
多家子公司的登记页与集团公司债券公告，谁在排序里靠前谁就赢，
母公司自己的数字反而被盖掉。

判据不能是"哪个来源更权威"（子公司页和母公司的可靠性一样是 0.78），
而是"这条来源说的是不是这个主体"。
"""

from __future__ import annotations

from web_app.report_service import _backfill_profile_from_sources
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource


def _source(
    text: str,
    source_id: str = "S1",
    title: str = "万科企业股份有限公司 - 天眼查",
) -> SearchSource:
    return SearchSource(
        id=source_id,
        title=title,
        url=f"https://example.com/{source_id}",
        text=text,
        reliability=0.78,
        fetched=True,
    )


def _extraction() -> ResearchExtraction:
    return ResearchExtraction(profile=CompanyProfile(company_name="万科企业股份有限公司"))


def test_registered_capital_comes_from_the_source_about_the_subject():
    sources = [
        _source(
            "注册资本：2,273,627,871元。",
            source_id="S1",
            title="深圳市万科物业服务有限公司 - 天眼查",
        ),
        _source(
            "注册资本：11,930,709,471元。",
            source_id="S2",
            title="万科企业股份有限公司 - 天眼查",
        ),
    ]
    extraction = _extraction()

    _backfill_profile_from_sources(extraction, sources)

    assert extraction.profile.registered_capital == "11,930,709,471元"
    assert extraction.profile.field_evidence["registered_capital"].source_ids == ["S2"]


def test_subject_source_wins_even_when_it_ranks_lower():
    """可靠性更低但点名了主体的来源，优先于可靠性更高但说的是别家的。"""
    stronger = _source(
        "注册资本：2,273,627,871元。",
        source_id="S1",
        title="万科企业债券 2026 年跟踪评级报告",
    )
    stronger.reliability = 0.98
    weaker = _source(
        "注册资本：11,930,709,471元。",
        source_id="S2",
        title="万科企业股份有限公司 - 企查查",
    )
    weaker.reliability = 0.66

    extraction = _extraction()
    _backfill_profile_from_sources(extraction, [stronger, weaker])

    assert extraction.profile.registered_capital == "11,930,709,471元"


def test_missing_subject_name_keeps_the_previous_behaviour():
    """拿不到主体名时不做仲裁，避免把整批来源的排序打乱。"""
    sources = [
        _source("注册资本：2,273,627,871元。", source_id="S1", title="某份材料"),
        _source("注册资本：11,930,709,471元。", source_id="S2", title="另一份材料"),
    ]
    extraction = ResearchExtraction(profile=CompanyProfile())

    _backfill_profile_from_sources(extraction, sources)

    assert extraction.profile.registered_capital == "2,273,627,871元"
