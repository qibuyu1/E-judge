"""v9.8.5：检索层完整性（审计 26/27/28/29 + 31 的安全函数）。

这几条的共同点是同一类失败：检索被降级、被部分吞掉之后，结果看起来"一切正常"，
而报告会据此给出结论。测试直接盯住"报告是否能看出这次检索不完整"。
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace

import httpx
import pytest

from web_app import search_service
from web_app.query_utils import parse_entity_query
from web_app.schemas import SearchSource
from web_app.search_service import (
    SearchPlan,
    SearchRunResult,
    TavilySearchClient,
    filter_relevant_sources,
)

ENTITY_NAME = "南京钢铁股份有限公司"


def _settings(**overrides):
    values = dict(
        tavily_ready=True,
        tavily_base_url="https://api.tavily.com",
        tavily_api_key="tvly-test",
        tavily_timeout_seconds=10,
        tavily_include_raw_content=False,
        tavily_country="",
        tavily_max_chars_per_source=7000,
        tavily_min_score=0.0,
        minimum_source_relevance=-100,
        tavily_max_sources=30,
        app_version="9.8.5",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _source(url: str, *, score: float = 0.9, text: str = "") -> SearchSource:
    body = text or f"{ENTITY_NAME} 公司 股东 风险"
    return SearchSource(
        id=f"S{abs(hash(url)) % 100000}",
        title="公开资料",
        url=url,
        snippet=body,
        text=body,
        provider="tavily",
        search_query="q",
        search_purpose="p",
        search_score=score,
        reliability=search_service._reliability(url),
        fetched=True,
    )


# ---------------------------------------------------------------- 审计 31


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a",
        "http://localhost/a",
        "http://10.0.0.5/a",
        "http://192.168.1.1/a",
        "http://169.254.1.1/a",
        "http://172.16.0.1/a",
        "http://172.31.255.1/a",
    ],
)
def test_private_and_link_local_urls_are_not_public(url: str):
    assert search_service._is_public_url(url) is False


@pytest.mark.parametrize("url", ["https://www.qcc.com/firm/1", "https://www.cninfo.com.cn/x"])
def test_ordinary_public_urls_stay_public(url: str):
    assert search_service._is_public_url(url) is True


@pytest.mark.parametrize("host", ["4399.com", "www.4399.com", "zhihu.com", "www.zhihu.com"])
def test_noise_hosts_are_recognized_by_domain_label(host: str):
    assert search_service._is_noise_host(host) is True


def test_noise_host_lookalike_domain_is_not_blocked():
    assert search_service._is_noise_host("not4399.com") is False


# ---------------------------------------------------------------- 审计 27


def test_filter_keeps_domain_authority_gap_between_news_and_qcc(monkeypatch):
    monkeypatch.setattr(search_service, "settings", _settings())
    entity = parse_entity_query(ENTITY_NAME)
    news = _source("https://news.example.com/a", score=0.95)
    qcc = _source("https://www.qcc.com/firm/abc.html", score=0.4)
    assert news.reliability < 0.6 and qcc.reliability > 0.7, "前提：新闻站域名权威本来就低于企查查"

    kept = filter_relevant_sources([news, qcc], entity, [ENTITY_NAME])
    by_url = {source.url: source for source in kept}

    assert by_url[qcc.url].reliability > by_url[news.url].reliability, (
        "相关性不得把域名权威值抬到 0.88，否则 Extract 会拿新闻稿顶掉企查查"
    )


# ---------------------------------------------------------------- 审计 28


def test_minimal_retry_payload_keeps_scope_restrictions():
    client = TavilySearchClient()
    plan = SearchPlan(
        "600282 官方核验",
        "证券主体官方核验",
        "advanced",
        8,
        "general",
        False,
        ("cninfo.com.cn", "sse.com.cn"),
    )

    payload = client._payload(plan, minimal=True)

    assert payload["search_depth"] == "basic", "降级本身是有意的"
    assert payload["include_domains"] == ["cninfo.com.cn", "sse.com.cn"], (
        "丢掉 include_domains 会让全网结果被当成官方核验结果"
    )
    assert payload["include_usage"] is True


def test_retried_400_charges_basic_credits_and_says_it_downgraded(monkeypatch):
    monkeypatch.setattr(search_service, "settings", _settings())
    client = TavilySearchClient()
    calls: list[dict] = []
    request = httpx.Request("POST", "https://api.tavily.com/search")

    async def fake_post(self, http_client, payload):
        calls.append(dict(payload))
        if len(calls) == 1:
            return httpx.Response(400, json={"detail": "bad param"}, request=request)
        return httpx.Response(200, json={"results": [], "response_time": 0.2}, request=request)

    monkeypatch.setattr(TavilySearchClient, "_post_search", fake_post)

    run = asyncio.run(client._search(SearchPlan("官方核验", "证券主体官方核验", "advanced")))

    assert len(calls) == 2
    assert run.credits == 1, "实际按 basic 计费，不能记成 advanced 的 2 credits"
    assert any("降级" in warning for warning in run.warnings), "降级必须出现在报告可见的告警里"


# ---------------------------------------------------------------- 审计 29


def test_partial_search_failure_is_counted_not_waved_through(monkeypatch):
    monkeypatch.setattr(search_service, "settings", _settings())
    client = TavilySearchClient()

    async def fake_search(self, plan, client=None):
        if plan.purpose == "失败通道":
            raise search_service.TavilySearchError("boom", code="TAVILY_NETWORK_ERROR")
        return SearchRunResult(
            sources=[_source("https://www.qcc.com/firm/ok.html")], query_count=1, credits=1
        )

    monkeypatch.setattr(TavilySearchClient, "_search", fake_search)
    entity = parse_entity_query(ENTITY_NAME)
    plans = [SearchPlan("a", "成功通道", "basic"), SearchPlan("b", "失败通道", "basic")]

    run = asyncio.run(client.run_plans(plans, entity, [ENTITY_NAME]))

    assert run.query_count == 1, "query_count 只能记真正成功的那几路"
    assert run.failed_queries == 1
    assert any("失败" in warning for warning in run.warnings)


def test_all_queries_failed_still_raises(monkeypatch):
    monkeypatch.setattr(search_service, "settings", _settings())
    client = TavilySearchClient()

    async def fake_search(self, plan, client=None):
        raise search_service.TavilySearchError("boom", code="TAVILY_NETWORK_ERROR")

    monkeypatch.setattr(TavilySearchClient, "_search", fake_search)
    entity = parse_entity_query(ENTITY_NAME)

    with pytest.raises(search_service.TavilySearchError) as excinfo:
        asyncio.run(client.run_plans([SearchPlan("a", "身份", "basic")], entity, [ENTITY_NAME]))

    assert excinfo.value.code == "TAVILY_ALL_QUERIES_FAILED"


# ---------------------------------------------------------------- 审计 26


def test_soft_credit_budget_parameter_is_gone_instead_of_lying():
    for method in (
        TavilySearchClient.run_plans,
        TavilySearchClient.search_details,
        TavilySearchClient.search_followup,
        TavilySearchClient.search_identity,
    ):
        assert "credit_budget" not in inspect.signature(method).parameters, (
            f"{method.__name__} 的 credit_budget 从来没生效过，留着就是在承诺不存在的预算能力"
        )
