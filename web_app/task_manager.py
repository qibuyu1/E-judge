from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Any, Dict, Optional
from uuid import uuid4

from .config import settings
from .cache import research_cache
from .deepseek_client import DeepSeekConfigurationError, DeepSeekResponseError
from .query_utils import QueryValidationError
from .report_service import research_company
from .schemas import TaskState
from .search_service import TavilyConfigurationError, TavilySearchError

logger = logging.getLogger(__name__)

# 异常原文只进服务端日志；浏览器里只看到这句固定文案（审计 14）。
_USER_SAFE_ERRORS = (
    (TavilyConfigurationError, "检索服务未配置，请联系管理员"),
    (TavilySearchError, "检索服务暂时不可用，请稍后重试"),
    (DeepSeekConfigurationError, "模型服务未配置，请联系管理员"),
    (DeepSeekResponseError, "模型返回结果异常，请稍后重试"),
)
_DEFAULT_SAFE_ERROR = "服务内部错误，请稍后重试；如持续失败请联系管理员"


def user_safe_error(exc: BaseException) -> str:
    if isinstance(exc, QueryValidationError):
        return str(exc)
    for error_type, message in _USER_SAFE_ERRORS:
        if isinstance(exc, error_type):
            return message
    return _DEFAULT_SAFE_ERROR


class TaskManager:
    def __init__(self) -> None:
        self._states: Dict[str, TaskState] = {}
        self._lock = Lock()
        self._semaphore = asyncio.Semaphore(settings.task_workers)

    def create(self, query: str, force_refresh: bool) -> TaskState:
        task_id = uuid4().hex
        state = TaskState(task_id=task_id, status="queued", progress=0, stage="等待处理", message="任务已进入队列")
        with self._lock:
            self._states[task_id] = state
        asyncio.create_task(self._run(task_id, query, force_refresh))
        return state

    async def _run(self, task_id: str, query: str, force_refresh: bool) -> None:
        async with self._semaphore:
            self._update(task_id, status="running", progress=1, stage="启动", message="正在启动实时公开信息尽调")

            async def progress(progress_value: int, stage: str, message: str) -> None:
                self._update(task_id, status="running", progress=progress_value, stage=stage, message=message)

            try:
                # No artificial global cutoff. Every external stage already has its own
                # short network timeout, and the algorithm bounds query/model counts.
                # The goal is to finish a complete result, not abort at an arbitrary
                # percentage because a wall-clock limit expired.
                report = await research_company(
                    query,
                    force_refresh=force_refresh,
                    progress_callback=progress,
                )
                report_id = report["report_id"]
                # 报告只落在 SQLite，不复制到内存：DELETE /api/history 必须是真删除，
                # 否则"已删除"是一句假承诺（审计 9），内存字典本身也是泄漏。
                # A cache hit returns the report_id of the run that produced it; re-archiving
                # would rewrite that report's created_at with today's date.
                if not (report.get("summary") or {}).get("cache_hit"):
                    research_cache.archive(report)
                self._update(
                    task_id,
                    status="completed",
                    progress=100,
                    stage="完成",
                    message="尽调报告已生成",
                    report_id=report_id,
                )
            except Exception as exc:
                logger.exception("尽调任务失败")
                with self._lock:
                    stuck = self._states[task_id]
                    current_progress = stuck.progress
                    failure_stage = stuck.stage
                safe_message = user_safe_error(exc)
                error_code = getattr(exc, "code", type(exc).__name__)
                failure_report_id = f"failed-{task_id}"
                try:
                    # 失败的调查也要留痕：一次可能已经烧掉几十个 Tavily credits，
                    # 只改内存状态等于让用户重试时再付一遍钱（审计 15）。
                    # shortcut: 还没把已消耗的 credits 带出来，要等 research_company
                    # 支持异常携带用量再说。
                    research_cache.archive({
                        "report_id": failure_report_id,
                        "query": query,
                        "company": {"name": query},
                        "summary": {
                            "status": "failed",
                            "scoring_version": settings.cache_schema_version,
                            "failure_stage": failure_stage,
                            "failure_message": safe_message,
                            "error_code": error_code,
                        },
                    })
                except Exception:
                    logger.exception("失败记录归档失败，任务状态仍会更新")
                self._update(
                    task_id,
                    status="failed",
                    progress=min(99, current_progress),
                    stage="失败",
                    message="尽调任务未完成",
                    error=safe_message,
                    error_code=error_code,
                    report_id=failure_report_id,
                )

    def _update(self, task_id: str, **changes: Any) -> None:
        with self._lock:
            state = self._states[task_id]
            self._states[task_id] = state.model_copy(update=changes)

    def get_state(self, task_id: str) -> Optional[TaskState]:
        with self._lock:
            state = self._states.get(task_id)
            return state.model_copy() if state else None

    def get_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        archived = research_cache.get_report(report_id)
        return dict(archived) if archived else None


task_manager = TaskManager()
