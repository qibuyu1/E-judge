"""第 57 项：结构化股东档案里的第一大股东要补进「控股股东」。

万科 000002 的报告里 `findings` 写着「控股股东为深圳市地铁集团，持股27.18%」，
前端档案卡却显示「控股股东：待核验」——数据早就在 HOLDER 来源正文里，
只是没接进档案字段。
"""

from web_app.report_service import _backfill_controlling_shareholder
from web_app.schemas import CompanyProfile, ResearchExtraction, SearchSource

ISSUER = "万科企业股份有限公司"


def _holder_source(text, source_id="HOLDER-ABC"):
    return SearchSource(
        id=source_id,
        title=f"东方财富结构化股东资料：{ISSUER}",
        url="https://data.eastmoney.com/gdfx/stock/000002.html",
        text=text,
        source_type="structured_listed_shareholders",
        reliability=0.94,
        fetched=True,
    )


def _extraction(**profile_fields):
    return ResearchExtraction(profile=CompanyProfile(company_name=ISSUER, **profile_fields))


def test_largest_holder_with_enough_stake_becomes_controlling_shareholder():
    text = (
        "证券代码：000002；公司全称：万科企业股份有限公司；报告期：2026-09-30；"
        "第1名：深圳市地铁集团有限公司，持股比例27.18%，股东性质国有法人；"
        "第2名：香港中央结算有限公司，持股比例12.55%，股东性质境外法人。"
    )
    extraction = _extraction()
    assert _backfill_controlling_shareholder(extraction, [_holder_source(text)]) is True
    assert extraction.profile.controlling_shareholder == "深圳市地铁集团有限公司"
    assert extraction.profile.field_evidence["controlling_shareholder"].source_ids == ["HOLDER-ABC"]


def test_a_tiny_largest_holder_is_not_a_controlling_shareholder():
    text = "证券代码：000002；第1名：某某投资有限公司，持股比例3.10%。"
    extraction = _extraction()
    assert _backfill_controlling_shareholder(extraction, [_holder_source(text)]) is False
    assert not extraction.profile.controlling_shareholder


def test_existing_value_is_never_overwritten():
    extraction = _extraction(controlling_shareholder="深圳市人民政府国有资产监督管理委员会")
    text = "第1名：深圳市地铁集团有限公司，持股比例27.18%。"
    assert _backfill_controlling_shareholder(extraction, [_holder_source(text)]) is False
    assert extraction.profile.controlling_shareholder == "深圳市人民政府国有资产监督管理委员会"


def test_plain_web_pages_are_not_used():
    text = "第1名：深圳市地铁集团有限公司，持股比例27.18%。"
    source = SearchSource(
        id="S1",
        title="万科企业股份有限公司 - 天眼查",
        url="https://www.tianyancha.com/company/1",
        text=text,
        reliability=0.76,
        fetched=True,
    )
    extraction = _extraction()
    assert _backfill_controlling_shareholder(extraction, [source]) is False
    assert not extraction.profile.controlling_shareholder
