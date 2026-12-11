"""枚举类档案字段的噪声清理与落地校验（第 56 项 · v9.9.8）。

实测标本：查询 `000002`（万科）时，档案卡片上写着

    所属行业：房地产-房地产开发-房地产开发
    主要产品：房地产开发及相关资产经营和物业服务、商品住宅 商品住宅 收起、…

问题有两层：一是页面导航词（收起）和重复段被原样抄进字段；二是这两个字段从来没有
做过落地校验——模型写什么就显示什么。姓名类字段已经在 v9.9.7 加了守卫，这里把
枚举类字段一起补上：先清噪声和重复，再要求它贴着「所属行业」「主营业务」这类标签
出现在来源里。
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


def test_industry_segments_are_deduplicated():
    extraction = _extraction(industry="房地产-房地产开发-房地产开发")

    _verify_profile_grounding(extraction, [_source("所属行业：房地产-房地产开发")])

    assert extraction.profile.industry == "房地产-房地产开发"


def test_product_navigation_words_are_stripped():
    extraction = _extraction(main_products=["商品住宅 商品住宅 收起", "物业服务"])

    _verify_profile_grounding(extraction, [_source("主营业务：商品住宅、物业服务")])

    assert extraction.profile.main_products == ["商品住宅", "物业服务"]


def test_industry_not_mentioned_in_sources_is_cleared():
    extraction = _extraction(industry="房地产-房地产开发")

    dropped = _verify_profile_grounding(extraction, [_source("与本字段无关的正文")])

    assert "industry" in dropped
    assert extraction.profile.industry == ""


def test_products_not_mentioned_in_sources_is_cleared():
    extraction = _extraction(main_products=["商品住宅", "物业服务"])

    dropped = _verify_profile_grounding(extraction, [_source("与本字段无关的正文")])

    assert "main_products" in dropped
    assert extraction.profile.main_products == []


def test_industry_label_belonging_to_another_company_is_not_borrowed():
    extraction = _extraction(industry="保险")

    dropped = _verify_profile_grounding(extraction, [_source("前海人寿的所属行业：保险")])

    assert "industry" in dropped


def test_clean_enums_are_left_untouched():
    extraction = _extraction(industry="房地产-房地产开发", main_products=["商品住宅", "物业服务"])

    dropped = _verify_profile_grounding(
        extraction,
        [_source("所属行业：房地产-房地产开发。主营业务：商品住宅、物业服务。")],
    )

    assert dropped == []
    assert extraction.profile.industry == "房地产-房地产开发"
    assert extraction.profile.main_products == ["商品住宅", "物业服务"]
