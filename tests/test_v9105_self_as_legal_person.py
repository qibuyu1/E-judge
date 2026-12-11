"""第 65 项：主体自己的名字被当成法定代表人。

实测 601998（中信银行）报告里「法定代表人」显示「中信银行股份有限公司」。
`resolve_listed_profile("601998")` 返回的是正确值 `方合英`，所以这是模型抽取
写错、落地校验又放过的结果。

落地校验只判断「这个名字有没有出现在标签后面」，而主体全称在每一页来源里都紧跟着
「法定代表人」出现（`法定代表人：方合英。中信银行股份有限公司成立于1987年。`），
于是「名字就是主体自己」这种明显错误反而稳定通过校验。
"""

from __future__ import annotations

import pytest

from web_app.report_service import _verify_profile_grounding
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource


def _source(text: str, source_id: str = "S1", title: str = "中信银行股份有限公司 - 东方财富") -> SearchSource:
    return SearchSource(
        id=source_id,
        title=title,
        url="https://emweb.securities.eastmoney.com/x",
        text=text,
        reliability=0.76,
        fetched=True,
    )


def _extraction(**profile_fields) -> ResearchExtraction:
    profile = CompanyProfile(company_name="中信银行股份有限公司", **profile_fields)
    return ResearchExtraction(profile=profile)


def test_subject_name_itself_is_not_a_legal_person() -> None:
    extraction = _extraction(legal_person="中信银行股份有限公司")
    sources = [_source("法定代表人：方合英。中信银行股份有限公司成立于1987年。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == ["legal_person"]
    assert extraction.profile.legal_person == ""


def test_real_legal_person_next_to_the_label_is_kept() -> None:
    extraction = _extraction(legal_person="方合英")
    sources = [_source("法定代表人：方合英。中信银行股份有限公司成立于1987年。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.legal_person == "方合英"


@pytest.mark.parametrize("field", ["actual_controller", "controlling_shareholder"])
def test_subject_name_itself_is_not_a_chain_owner(field: str) -> None:
    extraction = _extraction(**{field: "中信银行股份有限公司"})
    sources = [_source(f"实际控制人：中信银行股份有限公司持股100%。控股股东：中信银行股份有限公司。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert field in dropped
    assert getattr(extraction.profile, field) == ""


def test_parent_company_with_a_different_name_is_kept() -> None:
    # 母公司名字包含主体的简称但不等同于主体全称，不能被自我守卫误杀。
    extraction = _extraction(controlling_shareholder="中国中信集团有限公司")
    sources = [_source("控股股东：中国中信集团有限公司，持股比例100%。中信银行股份有限公司为其子公司。")]

    dropped = _verify_profile_grounding(extraction, sources)

    assert dropped == []
    assert extraction.profile.controlling_shareholder == "中国中信集团有限公司"
