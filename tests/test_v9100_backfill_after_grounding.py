"""v9.10.0：落地校验与档案补全的顺序。

校验会把"来源原文里找不到"的字段清空；补全的本意是填这种空。两者顺序搞反，
补全先看到"已有值"就按约定不动手，校验再把那个值删掉——两头都退让，结果字段是空的。
万科 000002 的控股股东就是这么丢的：模型给的写法带后缀说明，不在原文里，
而结构化股东档案里明明有"第1名：深圳市地铁集团有限公司"。
"""

from __future__ import annotations

from web_app.report_service import (
    _backfill_controlling_shareholder,
    _verify_profile_grounding,
)
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource


def _extraction(**profile_fields) -> ResearchExtraction:
    return ResearchExtraction(
        profile=CompanyProfile(company_name="万科企业股份有限公司", **profile_fields)
    )


def _holder_source(text: str) -> SearchSource:
    return SearchSource(
        id="HOLDER-1",
        title="东方财富结构化股东资料：万科企业股份有限公司",
        url="https://emweb.securities.eastmoney.com/holder/000002",
        text=text,
        reliability=0.94,
        fetched=True,
        source_type="structured_listed_shareholders",
    )


HOLDER_TEXT = (
    "证券代码：000002；公司全称：万科企业股份有限公司；报告期：2026-09-30 00:00:00；"
    "第1名：深圳市地铁集团有限公司，持股比例27.1804%，股东性质其它；"
    "第2名：HKSCC NOMINEES LIMITED，持股比例18.4906%，股东性质其它。"
)


def test_backfill_fills_the_field_after_grounding_cleared_it():
    # 模型给的写法在原文里找不到，落地校验会清掉它。
    extraction = _extraction(controlling_shareholder="深圳市地铁集团有限公司（深铁集团）")
    dropped = _verify_profile_grounding(extraction, [_holder_source(HOLDER_TEXT)])
    assert "controlling_shareholder" in dropped
    assert not extraction.profile.controlling_shareholder

    # 补全必须在校验之后跑，否则它会被上面那个值挡住，最后字段还是空。
    assert _backfill_controlling_shareholder(extraction, [_holder_source(HOLDER_TEXT)])
    assert extraction.profile.controlling_shareholder == "深圳市地铁集团有限公司"


def test_backfill_still_steps_aside_for_a_value_that_survived_grounding():
    extraction = _extraction(controlling_shareholder="深圳市地铁集团有限公司")
    dropped = _verify_profile_grounding(extraction, [_holder_source(HOLDER_TEXT)])
    assert "controlling_shareholder" not in dropped

    assert not _backfill_controlling_shareholder(extraction, [_holder_source(HOLDER_TEXT)])
    assert extraction.profile.controlling_shareholder == "深圳市地铁集团有限公司"


def test_backfill_label_does_not_swallow_the_ratio_missing_field():
    # 「控股股东持股比例精确值」是另一件事，撤"已清空"记录时不能连它一起删。
    extraction = _extraction(controlling_shareholder="深圳市地铁集团有限公司（深铁集团）")
    extraction.missing_fields = ["控股股东", "控股股东持股比例精确值（最新定期报告）"]
    for field in _verify_profile_grounding(extraction, [_holder_source(HOLDER_TEXT)]):
        extraction.missing_fields.append(f"控股股东（来源原文未出现，已清空待核验）")

    assert _backfill_controlling_shareholder(extraction, [_holder_source(HOLDER_TEXT)])
    stale = {"控股股东", "控股股东（来源原文未出现，已清空待核验）"}
    extraction.missing_fields = [item for item in extraction.missing_fields if item.strip() not in stale]
    assert extraction.missing_fields == ["控股股东持股比例精确值（最新定期报告）"]
