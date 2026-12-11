"""人名类档案字段必须能在来源原文里落地（第 55 项 · v9.9.7）。

实测标本：查询 `000002`（万科企业股份有限公司），报告把「实际控制人」写成
「姚振华先生」。姚振华是 2016 年宝能系举牌时的股东方人物，万科当前实际控制人
是深圳市人民政府国资委（经深铁集团），而且同一份报告的 findings 自己也写着
「控股股东为深圳市地铁集团，持股27.18%」。更严重的是
`web_app/evidence_parser.py` 会把这个值变成一条「实际控制」关系画进图谱。

把整份报告 40 个来源的标题+正文全部搜一遍，「姚振华」唯一的命中是一个 2016-04-09
披露的年报 PDF——那是宝能系举牌年代的股东方人物。所以判据不能是"名字在某个来源里
出现过"，那会把历史人物放行；必须是"名字紧跟「实际控制人」这类标签出现"。这里给
姓名类字段加落地校验：在来源里贴不到标签就清空、列入缺失、写一条 decision_trace，
而不是让它继续冒充事实。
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


def test_historical_mention_far_from_the_label_is_cleared():
    """真实标本：姚振华在 2016 年报里出现过，但那不是当前实际控制人。"""
    extraction = _extraction(actual_controller="姚振华先生")
    sources = [
        _source(
            "2016年4月披露的年度报告显示，钜盛华及其一致行动人前海人寿的姚振华通过二级市场增持成为第一大股东。"
            "公司控股股东为深圳市地铁集团有限公司，持股27.18%。"
        )
    ]

    dropped = _verify_profile_grounding(extraction, sources)

    assert "actual_controller" in dropped
    assert extraction.profile.actual_controller == ""


def test_label_predicated_of_another_company_does_not_count():
    """真实标本：2016 年报告书写「前海人寿的实际控制人为姚振华先生」，说的是前海人寿。"""
    extraction = _extraction(actual_controller="姚振华先生")
    sources = [
        _source(
            "截至本报告书签署日，前海人寿的实际控制人为姚振华先生，其所投资的核心企业基本信息如下。"
        )
    ]

    dropped = _verify_profile_grounding(extraction, sources)

    assert "actual_controller" in dropped
    assert extraction.profile.actual_controller == ""


def test_self_reference_before_the_label_still_counts():
    extraction = _extraction(controlling_shareholder="深圳市地铁集团有限公司")
    sources = [_source("本公司的控股股东为深圳市地铁集团有限公司，持股27.18%。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.controlling_shareholder == "深圳市地铁集团有限公司"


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
