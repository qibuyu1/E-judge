"""v9.6.6–v9.6.9：报告与证据一致性（审计 R1 / R2 / R3 / R5）。

这四条共同的问题是报告自己说的话互相矛盾或与证据相反：
R1 丢掉发行人自己的风险，R2 把非等级值当等级压平卡片，
R3 放行零证据的高危结论，R5 改写历史报告的日期与身份。
"""

import asyncio

from web_app.query_utils import parse_entity_query
from web_app.report_service import (
    _cached_report_payload,
    _cap_decision_cards_to_overall,
    _risk_evidence_support,
    _sanitize_decision_cards,
)
from web_app.schemas import DecisionAnalysis, DecisionCard, IdentityResolution, SearchSource, TaskState


ISSUER = "南京钢铁股份有限公司"


def issuer_identity():
    return IdentityResolution(
        company_name=ISSUER, short_name="南钢", stock_code="600282",
        verified=True, confidence=.98,
    )


def source(sid, *, title, text, url="https://static.cninfo.com.cn/finalpage/2026-07-21/1.PDF",
           reliability=.95, provider="巨潮资讯"):
    return SearchSource(
        id=sid, title=title, url=url, snippet=text, text=text, reliability=reliability,
        search_score=.9, fetched=True, search_provider=provider,
        search_purpose="风险核验", source_type="上市公司公告",
    )


# ---------------------------------------------------------------- R1


def test_official_filing_self_reference_keeps_issuer_risk():
    """公告正文永远用「公司」自称，这条受限事实不能因为缺别名就被丢掉。"""
    src = source(
        "C1",
        title=f"{ISSUER}关于收到执行通知书的公告",
        text="本公司近日收到南京市中级人民法院《执行通知书》。公司被列为失信被执行人，案号(2024)苏01执123号。",
    )
    supported, cap = _risk_evidence_support(
        "失信被执行人 收到执行通知书", ["C1"], {"C1": src}, issuer_identity(),
    )
    assert supported is True
    assert cap is None


def test_third_party_self_reference_is_rejected():
    """「该公司」指第三方，同一个官方公告里也不能算到发行人头上。"""
    src = source(
        "C2",
        title=f"{ISSUER}关于对外担保事项的公告",
        text="该公司被列为失信被执行人，案号(2024)苏01执123号。",
    )
    supported, _ = _risk_evidence_support(
        "失信被执行人", ["C2"], {"C2": src}, issuer_identity(),
    )
    assert supported is False


def test_subsidiary_self_reference_is_rejected():
    """「全资子公司」是另一法人，不能顶替发行人。"""
    src = source(
        "C3",
        title=f"{ISSUER}关于下属子公司事项的公告",
        text="全资子公司被列为失信被执行人，案号(2024)苏01执123号。",
    )
    supported, _ = _risk_evidence_support(
        "失信被执行人", ["C3"], {"C3": src}, issuer_identity(),
    )
    assert supported is False


def test_multi_issuer_filing_self_reference_is_rejected():
    """合刊公告标题里有两家公司，「公司」指向不明，一律不认。"""
    src = source(
        "C4",
        title=f"关于对{ISSUER}、江苏某某贸易有限公司行政处罚的公告",
        text="公司被列为失信被执行人，案号(2024)苏01执123号。",
    )
    supported, _ = _risk_evidence_support(
        "失信被执行人", ["C4"], {"C4": src}, issuer_identity(),
    )
    assert supported is False


def test_non_official_page_self_reference_is_rejected():
    """非官方来源没有「单一发行人」前提，不适用任何自称豁免。"""
    src = source(
        "C5",
        title=f"{ISSUER}传闻汇总",
        text="公司被列为失信被执行人，案号(2024)苏01执123号。",
        url="https://news.example.com/a", reliability=.6, provider="新闻",
    )
    supported, _ = _risk_evidence_support(
        "失信被执行人", ["C5"], {"C5": src}, issuer_identity(),
    )
    assert supported is False


# ---------------------------------------------------------------- R2


def card(severity, title="控股股东非经营性资金占用"):
    return {
        "severity": severity, "label": "审查重点", "title": title,
        "summary": "公开来源记录该事项。", "impact": "影响偿债能力。",
        "action": "回看原始材料。", "source_ids": ["S1"],
    }


def test_insufficient_evidence_tier_does_not_flatten_cards():
    """「证据不足」不是等级；压成低风险会与同一份报告的「暂缓结论」矛盾。"""
    cards = _cap_decision_cards_to_overall([card("high"), card("medium")], "证据不足")
    assert [item["severity"] for item in cards] == ["high", "medium"]


def test_high_risk_tier_keeps_high_cards():
    cards = _cap_decision_cards_to_overall([card("high"), card("low")], "高风险")
    assert [item["severity"] for item in cards] == ["high", "low"]


def test_medium_risk_tier_caps_high_cards():
    cards = _cap_decision_cards_to_overall([card("high")], "中风险")
    assert [item["severity"] for item in cards] == ["medium"]


def test_low_risk_tier_caps_every_card():
    cards = _cap_decision_cards_to_overall([card("high"), card("medium")], "低风险")
    assert [item["severity"] for item in cards] == ["low", "low"]


# ---------------------------------------------------------------- R3


def decision_card(severity, source_ids, title="控股股东非经营性资金占用"):
    return DecisionCard(
        severity=severity, label="审查重点", title=title, summary="公开来源记录了该事项。",
        impact="影响偿债能力。", action="回看原始材料。", source_ids=list(source_ids),
    )


def test_high_card_without_usable_evidence_is_dropped():
    """零证据的高危结论进报告后点不出证据，等于不可追溯。"""
    analysis = DecisionAnalysis(cards=[decision_card("high", ["S777"])])
    assert _sanitize_decision_cards(analysis, {"S1", "S2"}) == []


def test_medium_card_without_evidence_is_dropped():
    analysis = DecisionAnalysis(cards=[decision_card("medium", [])])
    assert _sanitize_decision_cards(analysis, {"S1"}) == []


def test_low_card_without_evidence_is_kept():
    """低风险提示允许只作为线索存在，不要求证据链。"""
    analysis = DecisionAnalysis(cards=[decision_card("low", [])])
    cards = _sanitize_decision_cards(analysis, {"S1"})
    assert len(cards) == 1
    assert cards[0]["severity"] == "low"


def test_supported_card_is_kept_with_deduplicated_ids():
    analysis = DecisionAnalysis(cards=[decision_card("high", ["S1", "S1", "S9"])])
    cards = _sanitize_decision_cards(analysis, {"S1"})
    assert len(cards) == 1
    assert cards[0]["source_ids"] == ["S1"]


# ---------------------------------------------------------------- R5


def cached_report(**summary):
    payload = {
        "report_id": "0123456789abcdef",
        "query": "600282",
        "company": {"name": ISSUER},
        "summary": {
            "scoring_version": 45,
            "cache_hit": False,
            "analysis_completed_at": "2026/08/01 10:00:00",
            **summary,
        },
    }
    return payload


def test_cache_hit_does_not_rewrite_completion_time():
    """命中缓存只是复用结论，不能把 8/1 的报告伪装成今天生成的。"""
    payload = cached_report()
    hit = _cached_report_payload(payload)

    assert hit["summary"]["cache_hit"] is True
    assert hit["summary"]["cache_hit_at"]
    assert hit["summary"]["analysis_completed_at"] == "2026/08/01 10:00:00"
    assert hit["report_id"] == "0123456789abcdef"
    assert payload["summary"]["cache_hit"] is False  # 原对象不被就地改写


def test_cache_hit_skips_rearchive(monkeypatch):
    """重走归档会用旧 report_id 覆盖 created_at，命中缓存必须跳过归档。"""
    import web_app.task_manager as task_manager_module

    archived = []
    report = cached_report(cache_hit=True)

    async def fake_research_company(query, force_refresh=False, progress_callback=None):
        return report

    monkeypatch.setattr(task_manager_module, "research_company", fake_research_company)
    monkeypatch.setattr(task_manager_module.research_cache, "archive", archived.append)

    manager = task_manager_module.TaskManager()
    manager._states["t1"] = TaskState(
        task_id="t1", status="queued", progress=0, stage="等待处理", message="排队中",
    )
    asyncio.run(manager._run("t1", "600282", False))

    assert archived == []
    assert manager.get_state("t1").status == "completed"


def test_fresh_run_is_still_archived(monkeypatch):
    """新生成的报告必须照常归档，别把上面那条护栏做过头。"""
    import web_app.task_manager as task_manager_module

    archived = []
    report = cached_report(cache_hit=False)

    async def fake_research_company(query, force_refresh=False, progress_callback=None):
        return report

    monkeypatch.setattr(task_manager_module, "research_company", fake_research_company)
    monkeypatch.setattr(task_manager_module.research_cache, "archive", archived.append)

    manager = task_manager_module.TaskManager()
    manager._states["t2"] = TaskState(
        task_id="t2", status="queued", progress=0, stage="等待处理", message="排队中",
    )
    asyncio.run(manager._run("t2", "600282", False))

    assert archived == [report]
