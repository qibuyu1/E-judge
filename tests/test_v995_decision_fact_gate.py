"""决策卡的事实存在性核验（第 52 项收尾）。

背景：真实查询「中国石油天然气股份有限公司」时，模型把天眼查页面上的**栏目标题**
（0 条记录时也显示「失信被执行人」这个标题）当成了事实，输出
「被列为失信被执行人：公开信息显示公司被列为失信被执行人，但具体案号、金额及执行状态未披露」。
诉讼、执行、限高、股权冻结这四类断言一旦被凭空写进决策卡，会直接把授信判断带偏，
所以要求：引用的来源正文里必须同时出现该关键词**和**至少一个具体要素。
"""

from __future__ import annotations

from web_app.report_service import _verify_decision_fact_claims
from web_app.search_service import SearchSource


def _source(text: str, source_id: str = "S1") -> SearchSource:
    return SearchSource(
        id=source_id,
        title="中国石油天然气股份有限公司 - 天眼查",
        url="https://www.tianyancha.com/company/5104807",
        text=text,
        reliability=0.76,
        fetched=True,
    )


def _card(title: str, summary: str, severity: str = "medium", source_ids: list[str] | None = None) -> dict:
    return {
        "severity": severity,
        "label": "司法涉诉",
        "title": title,
        "summary": summary,
        "impact": "影响授信",
        "action": "核实",
        "source_ids": source_ids or ["S1"],
    }


def test_claim_backed_only_by_a_section_title_is_downgraded() -> None:
    # 天眼查的「司法风险」区块就是一张栏目清单，0 条记录时关键词照样在。
    source = _source("司法风险 失信被执行人 被执行人 限制高消费 股权冻结 终本案件 开庭公告")
    cards = [_card("被列为失信被执行人", "公开信息显示公司被列为失信被执行人，但具体案号、金额及执行状态未披露。")]

    verified, notes = _verify_decision_fact_claims(cards, [source])

    assert verified[0]["severity"] == "low"
    assert "未见具体案件要素" in verified[0]["verification"]
    assert "被列为失信被执行人" in " ".join(notes)


def test_claim_backed_by_a_concrete_case_is_kept() -> None:
    source = _source(
        "中国石油天然气股份有限公司被列为失信被执行人，执行案号（2026）京01执123号，执行标的1200万元。"
    )
    cards = [_card("被列为失信被执行人", "公司被列为失信被执行人，执行案号（2026）京01执123号。")]

    verified, notes = _verify_decision_fact_claims(cards, [source])

    assert verified[0]["severity"] == "medium"
    assert "verification" not in verified[0]
    assert notes == []


def test_cards_without_a_fact_keyword_are_untouched() -> None:
    source = _source("2023年度对外担保总额约1,700亿元，涉及多家子公司。")
    cards = [_card("对外担保规模较大", "2023年度对外担保总额约1,700亿元，其中对某公司担保101.48亿元。")]

    verified, notes = _verify_decision_fact_claims(cards, [source])

    assert verified == cards
    assert notes == []


def test_a_downgraded_card_never_hides_its_own_reason() -> None:
    source = _source("失信被执行人 限制高消费")
    cards = [_card("限制高消费", "公司存在限制高消费记录，但具体关联案件未披露。", severity="high")]

    verified, _ = _verify_decision_fact_claims(cards, [source])

    assert verified[0]["severity"] == "low"
    assert "仅命中来源栏目标题" in verified[0]["verification"]
