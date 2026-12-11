"""v9.8.7：关系归属、主体核验失败原因、缺 key 时仍能读缓存（审计 R4/R6/R7）。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from web_app import report_service
from web_app.deepseek_client import DeepSeekResponseError
from web_app.query_utils import parse_entity_query
from web_app.schemas import (
    CompanyProfile,
    IdentityResolution,
    Relationship,
    ResearchExtraction,
    SearchSource,
)

TARGET = "南京钢铁股份有限公司"
USCC = "91320000714085405J"


def _source() -> SearchSource:
    return SearchSource(
        id="R1",
        title="公司公告",
        url="https://example.com/notice",
        text="南京钢铁股份有限公司主要客户情况如下。",
        reliability=0.9,
        fetched=True,
    )


def _identity() -> IdentityResolution:
    return IdentityResolution(
        company_name=TARGET,
        short_name="南钢",
        aliases=["南京钢铁", "南钢股份"],
        verified=True,
        confidence=0.95,
        source_ids=["R1"],
    )


def _relationship(source_name: str, target_name: str) -> Relationship:
    return Relationship(
        source_name=source_name,
        target_name=target_name,
        relation_type="控股股东",
        source_ids=["R1"],
        confidence=0.9,
    )


# ------------------------------------------------------------------ R4


def test_relationship_without_the_subject_on_either_end_is_dropped():
    extraction = ResearchExtraction(
        profile=CompanyProfile(company_name=TARGET),
        relationships=[_relationship("客户A", "C控股集团有限公司")],
        identity_verified=True,
    )

    result = report_service._sanitize_extraction(
        parse_entity_query(TARGET), extraction, [_source()], _identity()
    )

    assert result.relationships == [], "关系两端都不是目标主体，不该进图谱和‘关联企业数量’"


def test_relationship_anchored_on_the_subject_is_kept():
    extraction = ResearchExtraction(
        profile=CompanyProfile(company_name=TARGET),
        relationships=[_relationship(TARGET, "南钢集团有限公司")],
        identity_verified=True,
    )

    result = report_service._sanitize_extraction(
        parse_entity_query(TARGET), extraction, [_source()], _identity()
    )

    assert len(result.relationships) == 1
    assert result.relationships[0].target_name == "南钢集团有限公司"


def test_relationship_filter_steps_aside_when_subject_name_is_unknown():
    extraction = ResearchExtraction(
        profile=CompanyProfile(),
        relationships=[_relationship("客户A", "C控股集团有限公司")],
        identity_verified=False,
    )

    result = report_service._sanitize_extraction(
        parse_entity_query(USCC), extraction, [_source()], None
    )

    assert len(result.relationships) == 1, "拿不到主体名称时不该把整批关系误删"


# ------------------------------------------------------------------ R6


def test_network_failure_keeps_the_real_reason_in_the_trace():
    entry = report_service._identity_fallback_trace(TimeoutError("模型调用超时"))

    assert "格式校验" not in entry["detail"], "超时不是格式问题，别写成格式问题"
    assert "TimeoutError" in entry["detail"] or "模型调用超时" in entry["detail"]


def test_malformed_model_output_still_reads_as_a_format_problem():
    entry = report_service._identity_fallback_trace(DeepSeekResponseError("缺少 company_name"))

    assert "格式校验" in entry["detail"]


# ------------------------------------------------------------------ R7


def test_cached_report_is_returned_even_when_api_keys_are_missing(monkeypatch):
    cached = {
        "report_id": "cached-1",
        "summary": {"analysis_completed_at": "2026/08/01 09:00:00"},
    }
    monkeypatch.setattr(
        report_service,
        "settings",
        SimpleNamespace(deepseek_ready=False, tavily_ready=False),
    )
    monkeypatch.setattr(report_service, "research_cache", SimpleNamespace(get=lambda query: cached))
    monkeypatch.setattr(report_service.deepseek_client, "reset_usage", lambda: None)

    result = asyncio.run(report_service.research_company(TARGET))

    assert result["report_id"] == "cached-1"
    assert result["summary"]["cache_hit"] is True
    assert result["summary"]["analysis_completed_at"] == "2026/08/01 09:00:00"


def test_missing_keys_still_raise_when_there_is_no_cache(monkeypatch):
    monkeypatch.setattr(
        report_service,
        "settings",
        SimpleNamespace(deepseek_ready=False, tavily_ready=False),
    )
    monkeypatch.setattr(report_service, "research_cache", SimpleNamespace(get=lambda query: None))
    monkeypatch.setattr(report_service.deepseek_client, "reset_usage", lambda: None)

    with pytest.raises(Exception) as excinfo:
        asyncio.run(report_service.research_company(TARGET))

    assert "DEEPSEEK_API_KEY" in str(excinfo.value)
