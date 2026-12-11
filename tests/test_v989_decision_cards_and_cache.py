"""v9.8.9：决策卡清洗与缓存写入/命中/归档的行为测试（审计 R8）。"""

from __future__ import annotations

import json

import pytest

from web_app.cache import ResearchCache
from web_app.config import settings
from web_app.report_service import _cap_decision_cards_to_overall, _sanitize_decision_cards
from web_app.schemas import DecisionAnalysis, DecisionCard


def _card(severity="high", source_ids=("R1",), title="关联方资金占用", action="补充穿透核查"):
    return DecisionCard(
        severity=severity,
        label="审查重点",
        title=title,
        summary="说明",
        impact="影响",
        action=action,
        source_ids=list(source_ids),
    )


# ------------------------------------------------------- _cap_decision_cards_to_overall


def test_cap_turns_high_into_medium_under_a_medium_conclusion():
    cards = [{"severity": "high", "title": "A"}, {"severity": "low", "title": "B"}]

    capped = _cap_decision_cards_to_overall(cards, "中风险")

    assert [item["severity"] for item in capped] == ["medium", "low"]


def test_cap_leaves_the_low_tier_untouched():
    cards = [{"severity": "medium", "title": "A"}, {"severity": "high", "title": "B"}]

    capped = _cap_decision_cards_to_overall(cards, "低风险")

    assert [item["severity"] for item in capped] == ["low", "low"]


def test_cap_is_skipped_when_the_conclusion_is_insufficient_evidence():
    cards = [{"severity": "high", "title": "A"}]

    capped = _cap_decision_cards_to_overall(cards, "证据不足/待核验")

    assert capped[0]["severity"] == "high", "暂缓结论不是风险档，不该把 85 分的证据降成低风险"


def test_cap_does_not_mutate_the_input_cards():
    cards = [{"severity": "high", "title": "A"}]

    _cap_decision_cards_to_overall(cards, "中风险")

    assert cards[0]["severity"] == "high"


# --------------------------------------------------------------- _sanitize_decision_cards


def test_high_card_without_traceable_evidence_is_dropped():
    analysis = DecisionAnalysis(cards=[_card(severity="high", source_ids=())])

    cards = _sanitize_decision_cards(analysis, {"R1"})

    assert cards == [], "点不开证据的高风险结论不该出现在报告里"


def test_medium_card_whose_source_is_outside_this_report_is_dropped():
    analysis = DecisionAnalysis(cards=[_card(severity="medium", source_ids=("R9",))])

    cards = _sanitize_decision_cards(analysis, {"R1"})

    assert cards == []


def test_low_card_survives_without_source_ids():
    analysis = DecisionAnalysis(cards=[_card(severity="low", source_ids=())])

    cards = _sanitize_decision_cards(analysis, {"R1"})

    assert len(cards) == 1
    assert cards[0]["source_ids"] == []


def test_card_severity_is_normalized_and_cards_are_sorted_and_capped():
    cards = [
        _card(severity="low", title=f"低{i}") for i in range(5)
    ] + [
        _card(severity="critical", title=f"高{i}") for i in range(5)
    ]
    analysis = DecisionAnalysis(cards=cards)

    result = _sanitize_decision_cards(analysis, {"R1"})

    assert len(result) == 8
    assert result[0]["severity"] == "high"
    assert result[-1]["severity"] == "low"


def test_blank_title_or_action_is_dropped():
    analysis = DecisionAnalysis(cards=[_card(title="   "), _card(action="   "), _card(title="留一条")])

    cards = _sanitize_decision_cards(analysis, {"R1"})

    assert [item["title"] for item in cards] == ["留一条"]


# ----------------------------------------------------------------- ResearchCache 行为


def _report(report_id="r1", scoring_version=None):
    return {
        "report_id": report_id,
        "query": "南京钢铁股份有限公司",
        "company": {"name": "南京钢铁股份有限公司"},
        "model": {"model_label": "DeepSeek V4 Flash"},
        "summary": {
            "scoring_version": scoring_version or settings.cache_schema_version,
            "analysis_completed_at": "2026/08/01 09:00:00",
        },
    }


@pytest.fixture()
def cache(tmp_path):
    return ResearchCache(tmp_path / "cache.db")


def test_write_then_read_back_a_current_report(cache):
    cache.set("南京钢铁股份有限公司", _report())

    assert cache.get("南京钢铁股份有限公司")["report_id"] == "r1"


def test_query_is_normalized_before_hashing(cache):
    cache.set("南京钢铁股份有限公司", _report())

    assert cache.get("  南京钢铁股份有限公司  ") is not None


def test_stale_scoring_version_is_never_served(cache):
    cache.set("南京钢铁股份有限公司", _report(scoring_version="a-very-old-version"))

    assert cache.get("南京钢铁股份有限公司") is None


def test_archive_then_get_report_and_list_history(cache):
    cache.archive(_report())

    assert cache.get_report("r1")["report_id"] == "r1"
    assert "r1" in json.dumps(cache.list_history(), ensure_ascii=False)


def test_delete_history_removes_the_row(cache):
    cache.archive(_report())

    assert cache.delete_history("r1") is True
    assert cache.get_report("r1") is None


def test_trim_history_keeps_only_the_newest_rows(cache, monkeypatch):
    from dataclasses import replace

    from web_app import cache as cache_module

    monkeypatch.setattr(cache_module, "settings", replace(settings, history_max_rows=2))
    for index in range(5):
        cache.archive(_report(report_id=f"r{index}"))

    removed = cache.trim_history()

    assert removed >= 3
    assert "r4" in json.dumps(cache.list_history(), ensure_ascii=False)
