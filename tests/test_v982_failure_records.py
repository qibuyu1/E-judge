"""审计 14/15：内部异常不再原样回传给银行用户，失败的调查也留下可查记录。

原来 `TaskState.error = str(exc)`，`DeepSeekResponseError("模型JSON对象未闭合，可能因输出截断")`
这类内部细节会直接显示在用户的浏览器里；同时失败分支只改内存状态、不落库，
一次跑 3 分钟烧掉 30 多个 credit 的调查失败了，历史里找不到任何痕迹，重试要再花一遍钱。
"""

from __future__ import annotations

import asyncio

from web_app.cache import ResearchCache
from web_app.config import settings
from web_app.schemas import TaskState
from web_app.search_service import TavilySearchError


def _queued_state(task_id: str) -> TaskState:
    return TaskState(task_id=task_id, status="queued", progress=0, stage="等待处理", message="排队中")


def test_unknown_exception_text_is_not_shown_to_users():
    """模型截断这类内部细节必须留在服务端日志，不能出现在浏览器里。"""
    import web_app.task_manager as task_manager_module

    message = task_manager_module.user_safe_error(
        RuntimeError("模型JSON对象未闭合，可能因输出截断")
    )

    assert "JSON" not in message
    assert "截断" not in message
    assert message.strip()


def test_tavily_failure_maps_to_actionable_chinese():
    """检索商故障要让用户知道"稍后重试"，而不是看到网络库的英文原文。"""
    import web_app.task_manager as task_manager_module

    message = task_manager_module.user_safe_error(TavilySearchError("connection reset by peer"))

    assert "连接" not in message
    assert "reset" not in message
    assert "检索" in message


def test_failed_run_is_archived_with_stage_and_status(monkeypatch):
    """失败的调查必须留一条历史记录，写明停在哪一步、为什么停。"""
    import web_app.task_manager as task_manager_module

    archived = []

    async def fake_research_company(query, force_refresh=False, progress_callback=None):
        raise RuntimeError("pro model timeout after 180s")

    monkeypatch.setattr(task_manager_module, "research_company", fake_research_company)
    monkeypatch.setattr(task_manager_module.research_cache, "archive", archived.append)

    manager = task_manager_module.TaskManager()
    manager._states["t3"] = _queued_state("t3")
    asyncio.run(manager._run("t3", "600282", False))

    assert len(archived) == 1
    record = archived[0]
    assert record["summary"]["status"] == "failed"
    assert record["summary"]["scoring_version"] == settings.cache_schema_version
    assert record["report_id"].startswith("failed-")
    assert record["query"] == "600282"
    assert record["summary"]["failure_stage"]


def test_failed_state_exposes_safe_message_and_code(monkeypatch):
    """任务状态里给用户看的是固定文案，错误码留给前端分类处理。"""
    import web_app.task_manager as task_manager_module

    async def fake_research_company(query, force_refresh=False, progress_callback=None):
        raise RuntimeError("模型JSON对象未闭合，可能因输出截断")

    monkeypatch.setattr(task_manager_module, "research_company", fake_research_company)
    monkeypatch.setattr(task_manager_module.research_cache, "archive", lambda report: None)

    manager = task_manager_module.TaskManager()
    manager._states["t4"] = _queued_state("t4")
    asyncio.run(manager._run("t4", "600282", False))

    state = manager.get_state("t4")
    assert state.status == "failed"
    assert "JSON" not in state.error
    assert "截断" not in state.error
    assert state.error_code == "RuntimeError"


def test_history_marks_failed_records(tmp_path):
    """历史列表要能区分"跑完的报告"和"跑失败的那一次"。"""
    cache = ResearchCache(tmp_path / "history.db")
    cache.archive({
        "report_id": "ok-1",
        "query": "江苏某公司",
        "company": {"name": "江苏某公司"},
        "summary": {"scoring_version": settings.cache_schema_version, "risk_level": "中风险"},
    })
    cache.archive({
        "report_id": "failed-abc",
        "query": "浙江某公司",
        "company": {"name": "浙江某公司"},
        "summary": {"scoring_version": settings.cache_schema_version, "status": "failed"},
    })

    by_id = {item["report_id"]: item for item in cache.list_history()}

    assert by_id["ok-1"]["status"] == "completed"
    assert by_id["failed-abc"]["status"] == "failed"
