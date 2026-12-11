"""v9.8.8：慢源不吞已完成的证券主数据、标定不把「资产负债率」当「欠债」（P5/P7）。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from web_app import stock_resolver
from web_app.benchmark_calibration import detected_reference_types
from web_app.schemas import AnnualFact, ResearchExtraction
from web_app.stock_resolver import StockHint, _market_prefix


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("600282", "sh"),
        ("601398", "sh"),
        ("688981", "sh"),
        ("900901", "sh"),
        ("000001", "sz"),
        ("002415", "sz"),
        ("300750", "sz"),
        ("200002", "sz"),
        ("430047", "bj"),
        ("830799", "bj"),
        ("871981", "bj"),
        ("920002", "bj"),
        ("12345", None),
        ("ABCDEF", None),
    ],
)
def test_market_prefix_covers_every_board(code, expected):
    assert _market_prefix(code) == expected


def test_slow_provider_does_not_discard_the_fast_ones(monkeypatch):
    hint = StockHint(
        code="600282",
        short_name="南钢股份",
        exchange="上海证券交易所",
        company_name="南京钢铁股份有限公司",
        status="存续",
        provider="测试源",
        source_url="https://example.com/profile",
        reliability=0.9,
    )

    async def fast(*_args, **_kwargs):
        return hint

    async def slow(*_args, **_kwargs):
        await asyncio.sleep(30)
        return hint

    async def no_cache(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        stock_resolver,
        "settings",
        SimpleNamespace(stock_resolver_enabled=True, stock_resolver_timeout_seconds=3.0),
    )
    monkeypatch.setattr(stock_resolver, "_read_cached", no_cache)
    monkeypatch.setattr(stock_resolver, "_write_cached", no_cache)
    for name in ("_resolve_cninfo", "_resolve_eastmoney_profile", "_resolve_eastmoney", "_resolve_tencent", "_resolve_sina"):
        monkeypatch.setattr(stock_resolver, name, fast)
    monkeypatch.setattr(stock_resolver, "_resolve_baostock", slow)

    result = asyncio.run(stock_resolver.resolve_stock_hint("600282"))

    assert result is not None, "五个快源已经给出共识，不该因为一个慢源就返回 None"
    assert result.short_name == "南钢股份"
    assert result.company_name == "南京钢铁股份有限公司"


def _types(*facts):
    return detected_reference_types(ResearchExtraction(annual_facts=list(facts)))


def test_debt_ratio_is_not_classified_as_debt_risk():
    types = _types(AnnualFact(metric="资产负债率", value="76.10%"))

    assert "欠债" not in types, "资产负债率是杠杆指标，不等于债务逾期"


def test_liability_ratio_is_not_classified_as_debt_risk():
    types = _types(AnnualFact(metric="流动负债", value="38.20亿元"))

    assert "欠债" not in types


def test_actual_default_still_reads_as_debt_risk():
    types = _types(AnnualFact(metric="债务逾期金额", value="1.20亿元"))

    assert "欠债" in types, "真正的债务逾期不能被收紧掉"


def test_repayment_pressure_still_reads_as_debt_risk():
    types = _types(AnnualFact(metric="偿债压力", value="短期借款集中到期"))

    assert "欠债" in types
