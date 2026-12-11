"""v9.8.6：存储与任务状态治理（审计 22/23/24/25）。

这一组不是算错分，而是"库和内存会一直长"。信贷系统跑一年以后，
任务字典、缓存表、历史表都会变成没人清理的沉积层。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from web_app import cache as cache_module
from web_app import main as main_module
from web_app.cache import ResearchCache
from web_app.task_manager import TaskManager

CURRENT_VERSION = "45"


def _report(report_id: str, *, scoring_version: str = CURRENT_VERSION, completed_at: str = "2026-01-01T00:00:00+00:00") -> dict:
    return {
        "report_id": report_id,
        "query": f"query-{report_id}",
        "company": {"name": f"企业{report_id}"},
        "summary": {
            "scoring_version": scoring_version,
            "analysis_completed_at": completed_at,
            "risk_level": "低风险",
        },
    }


def _cache(monkeypatch, tmp_path, **overrides) -> ResearchCache:
    values = dict(
        cache_schema_version=CURRENT_VERSION,
        cache_ttl_hours=168,
        cache_db_path=tmp_path / "cache.db",
        history_max_rows=500,
        task_state_ttl_minutes=180,
    )
    values.update(overrides)
    monkeypatch.setattr(cache_module, "settings", SimpleNamespace(**values))
    return ResearchCache(tmp_path / "cache.db")


# ---------------------------------------------------------------- 审计 22


def test_finished_task_states_are_pruned_after_ttl():
    from web_app.schemas import TaskState

    manager = TaskManager()
    manager._states["done"] = TaskState(task_id="done", status="completed")
    manager._states["running"] = TaskState(task_id="running", status="running")
    manager._mark_finished("done", 0.0)

    assert manager.prune_states(now=100_000.0) == 1
    assert "done" not in manager._states
    assert "running" in manager._states, "还在跑的任务不能被清掉"


def test_prune_keeps_states_that_are_still_fresh():
    from web_app.schemas import TaskState

    manager = TaskManager()
    manager._states["just_done"] = TaskState(task_id="just_done", status="completed")
    manager._mark_finished("just_done", 1_000.0)

    assert manager.prune_states(now=1_060.0) == 0
    assert "just_done" in manager._states


def test_created_tasks_are_referenced_until_they_finish(monkeypatch):
    async def scenario():
        manager = TaskManager()

        async def fake_run(task_id, query, force_refresh):
            return None

        monkeypatch.setattr(manager, "_run", fake_run)
        manager.create("南京钢铁股份有限公司", False)
        held = len(manager._tasks)
        await asyncio.sleep(0.05)
        return held, len(manager._tasks)

    held, after = asyncio.run(scenario())
    assert held == 1, "create_task 的返回值必须被持有，否则任务可能在执行中被 GC"
    assert after == 0, "任务结束后要从 held set 里移除，否则换一种泄漏"


# ---------------------------------------------------------------- 审计 23


def test_maintenance_purges_expired_and_trims_history(monkeypatch):
    calls: list[str] = []

    def fake_purge():
        calls.append("purge_expired")
        return 0

    def fake_trim(limit):
        calls.append(f"trim_history:{limit}")
        return 0

    def fake_prune():
        calls.append("prune_states")
        return 0

    monkeypatch.setattr(main_module.research_cache, "purge_expired", fake_purge)
    monkeypatch.setattr(main_module.research_cache, "trim_history", fake_trim)
    monkeypatch.setattr(main_module.task_manager, "prune_states", fake_prune)

    main_module.run_maintenance()

    assert "purge_expired" in calls
    assert any(call.startswith("trim_history:") for call in calls)
    assert "prune_states" in calls


def test_lifespan_runs_maintenance_at_startup(monkeypatch):
    runs: list[int] = []
    monkeypatch.setattr(main_module, "run_maintenance", lambda: runs.append(1))

    async def scenario():
        async with main_module.app.router.lifespan_context(main_module.app):
            await asyncio.sleep(0.01)

    asyncio.run(scenario())

    assert runs, "启动时必须清一次过期数据，否则 purge_expired 永远不会被调用"


# ---------------------------------------------------------------- 审计 24


def test_list_history_is_not_starved_by_stale_rows(monkeypatch, tmp_path):
    cache = _cache(monkeypatch, tmp_path)
    cache.archive(_report("old", completed_at="2026-01-01T00:00:00+00:00"))
    cache.archive(_report("current-a", completed_at="2026-02-01T00:00:00+00:00"))
    cache.archive(_report("current-b", completed_at="2026-03-01T00:00:00+00:00"))

    # 再塞一条"版本对不上"的最新行：先 LIMIT 后过滤的写法会把它算进限额。
    with cache._lock, cache._connect() as connection:
        connection.execute(
            "UPDATE report_history SET scoring_version = ? WHERE report_id = ?",
            ("44", "current-b"),
        )

    items = cache.list_history(2)

    assert [item["report_id"] for item in items] == ["current-a", "old"], (
        "被过滤掉的旧版本行不该占掉 LIMIT 名额"
    )


def test_history_is_capped_and_keeps_the_newest(monkeypatch, tmp_path):
    cache = _cache(monkeypatch, tmp_path)
    for index in range(6):
        cache.archive(_report(f"r{index}", completed_at=f"2026-01-0{index + 1}T00:00:00+00:00"))

    removed = cache.trim_history(3)

    assert removed == 3
    with cache._lock, cache._connect() as connection:
        remaining = [row["report_id"] for row in connection.execute(
            "SELECT report_id FROM report_history ORDER BY created_at DESC"
        )]
    assert remaining == ["r5", "r4", "r3"]


# ---------------------------------------------------------------- 审计 25


def test_schema_version_bump_purges_history_so_the_library_never_lies(monkeypatch, tmp_path):
    cache = _cache(monkeypatch, tmp_path)
    cache.archive(_report("v45-report"))
    cache.set("query-v45-report", _report("v45-report"))
    assert cache.list_history()

    # 模拟改评分标准后重新打开同一个库
    bumped = _cache(monkeypatch, tmp_path, cache_schema_version="46")

    assert bumped.list_history() == [], "旧标准的结论不能再出现在报告库里"
    with bumped._lock, bumped._connect() as connection:
        history_rows = connection.execute("SELECT COUNT(*) AS n FROM report_history").fetchone()["n"]
        cache_rows = connection.execute("SELECT COUNT(*) AS n FROM reports").fetchone()["n"]
    assert history_rows == 0, "留着一堆 404 的行只是让库一直长"
    assert cache_rows == 0
