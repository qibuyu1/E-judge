"""人名类档案字段必须能在来源原文里落地（第 55 项 · v9.9.7）。

实测标本：查询 `000002`（万科企业股份有限公司），报告把「实际控制人」写成
「姚振华先生」。姚振华是 2016 年宝能系举牌时的股东方人物，万科当前实际控制人
是深圳市人民政府国资委（经深铁集团），而且同一份报告的 findings 自己也写着
「控股股东为深圳市地铁集团，持股27.18%」。更严重的是
`web_app/evidence_parser.py` 会把这个值变成一条「实际控制」关系画进图谱。

把整份报告 40 个来源的标题+正文全部搜一遍，「姚振华」零命中——这个值是模型
凭记忆生成的。这里给姓名类字段加落地校验：在来源原文里找不到就清空、列入缺失、
写一条 decision_trace，而不是让它继续冒充事实。
"""

from __future__ import annotations

from web_app.report_service import _verify_profile_grounding
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource


def _source(text: str, source_id: str = "S1", title: str = "万科企业股份有限公司 - 天眼查") -> SearchSource:
    return SearchSource(
        id=source_id,
        title=title,
        url=f"https://example.com/{source_id}",
        text=text,
        reliability=0.76,
        fetched=True,
    )


def _extraction(**profile_fields) -> ResearchExtraction:
    return ResearchExtraction(profile=CompanyProfile(company_name="万科企业股份有限公司", **profile_fields))


def test_controller_name_absent_from_every_source_is_cleared():
    extraction = _extraction(actual_controller="姚振华先生")
    sources = [_source("深圳市地铁集团有限公司为第一大股东，持股比例27.18%。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == ["actual_controller"]
    assert extraction.profile.actual_controller == ""


def test_controller_name_present_in_a_source_is_kept():
    extraction = _extraction(actual_controller="深圳市人民政府国有资产监督管理委员会")
    sources = [_source("实际控制人：深圳市人民政府国有资产监督管理委员会")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.actual_controller == "深圳市人民政府国有资产监督管理委员会"


def test_honorific_suffix_does_not_block_a_match():
    extraction = _extraction(legal_person="辛杰先生")
    sources = [_source("法定代表人：辛杰")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.legal_person == "辛杰先生"


def test_whitespace_inside_the_name_does_not_block_a_match():
    extraction = _extraction(controlling_shareholder="深圳市地铁集团 有限公司")
    sources = [_source("控股股东深圳市地铁集团有限公司持股27.18%")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.controlling_shareholder == "深圳市地铁集团 有限公司"


def test_fields_without_a_value_are_left_alone():
    extraction = _extraction()

    dropped = _verify_profile_grounding(extraction, [_source("随便一段正文")])

    assert dropped == []
    assert extraction.profile.actual_controller in ("", None)


def test_cleared_field_still_serialises():
    extraction = _extraction(actual_controller="姚振华先生")

    _verify_profile_grounding(extraction, [_source("与本字段无关的正文")])

    payload = extraction.profile.model_dump()
    assert payload["actual_controller"] == ""
