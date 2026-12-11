from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)

PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
# asyncio.timeout() 是 Python 3.11 才有的 API，web_app/deepseek_client.py 与
# web_app/stock_resolver.py 都依赖它。低于 3.11 时每次 DeepSeek 调用都会抛
# AttributeError: module 'asyncio' has no attribute 'timeout'，异常被重试逻辑吞掉后
# 报告会退化成规则兜底——页面照样出结果，但公司信息、风险分、决策分析全部不可信。
# 服务器历史上正是因为 Python 3.10 环境静默退化了两三个月，所以这里显式暴露版本状态。
PYTHON_SUPPORTED = sys.version_info >= (3, 11)
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1"}


def _as_bool(name: str, default: bool) -> bool:
    """解析开关型配置；拼错了直接报错。

    以前认不出就当 False，于是 TAVILY_EXTRACT_ENABLED=ture 会静默关掉整条正文抽取
    通道——页面照样出报告，只是证据凭空少了一半，没有任何人会发现。
    """
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"配置项 {name}={value!r} 无法识别，可用取值：1/true/yes/on 或 0/false/no/off"
    )


def _as_int(name: str, default: int, minimum: int = 0, maximum: int = 1000000) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def _as_float(name: str, default: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def _model(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().lower()
    return value if value in {"deepseek-v4-flash", "deepseek-v4-pro"} else default


def _depth(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().lower()
    return value if value in {"ultra-fast", "fast", "basic", "advanced"} else default


def _extract_depth(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().lower()
    return value if value in {"basic", "advanced"} else default


@dataclass(frozen=True)
class Settings:
    app_name: str = "链网E判"
    app_version: str = "9.10.4"
    build_id: str = "20260802.25"
    cache_schema_version: str = "45"
    python_version: str = PYTHON_VERSION
    python_supported: bool = PYTHON_SUPPORTED
    host: str = os.getenv("APP_HOST", "127.0.0.1")
    port: int = _as_int("APP_PORT", 8000, 1, 65535)
    # /api/* 统一共享 token。默认空 = 不校验，单机 127.0.0.1 用起来和以前完全一样；
    # 一旦把 APP_HOST 改成 0.0.0.0 就必须配上，否则内网任意主机都能翻完整报告库。
    # shortcut: 单一共享串，不分用户、不过期。要多人长期使用应改走反向代理做身份认证。
    access_token: str = os.getenv("APP_ACCESS_TOKEN", "").strip()
    # Diagnostic routes (/api/search/debug) make real billed provider calls. They
    # stay off unless a developer opts in, so a stray <img> tag cannot burn credits.
    debug_endpoints: bool = _as_bool("APP_DEBUG_ENDPOINTS", False)

    deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    deepseek_api_key: str = os.getenv("DEEPSEEK_API_KEY", "").strip()
    deepseek_api_key_backup: str = os.getenv("DEEPSEEK_API_KEY_BACKUP", "").strip()
    # Evidence extraction is deliberately pinned to Flash. Old .env files that set
    # DEEPSEEK_FAST_MODEL=deepseek-v4-pro must not silently turn every extraction
    # lane into an expensive Pro call. Pro is reserved for the compact decision pass.
    fast_model: str = "deepseek-v4-flash"
    review_model: str = _model("DEEPSEEK_REVIEW_MODEL", "deepseek-v4-pro")
    deepseek_timeout_seconds: int = _as_int("DEEPSEEK_TIMEOUT_SECONDS", 45, 15, 120)
    deepseek_max_retries: int = _as_int("DEEPSEEK_MAX_RETRIES", 1, 0, 2)
    deepseek_identity_context_chars: int = _as_int("DEEPSEEK_IDENTITY_CONTEXT_CHARS", 7000, 3000, 15000)
    deepseek_profile_context_chars: int = _as_int("DEEPSEEK_PROFILE_CONTEXT_CHARS", 22000, 8000, 50000)
    deepseek_relation_context_chars: int = _as_int("DEEPSEEK_RELATION_CONTEXT_CHARS", 30000, 10000, 60000)
    deepseek_risk_context_chars: int = _as_int("DEEPSEEK_RISK_CONTEXT_CHARS", 30000, 10000, 60000)
    deepseek_profile_max_tokens: int = _as_int("DEEPSEEK_PROFILE_MAX_TOKENS", 3000, 900, 5000)
    deepseek_relation_max_tokens: int = _as_int("DEEPSEEK_RELATION_MAX_TOKENS", 4500, 1200, 7000)
    deepseek_risk_max_tokens: int = _as_int("DEEPSEEK_RISK_MAX_TOKENS", 4500, 1200, 7000)
    deepseek_decision_max_tokens: int = _as_int("DEEPSEEK_DECISION_MAX_TOKENS", 2600, 1000, 5000)
    deepseek_structured_fallback_to_pro: bool = _as_bool("DEEPSEEK_STRUCTURED_FALLBACK_TO_PRO", True)
    enable_pro_decision_analysis: bool = _as_bool("ENABLE_PRO_DECISION_ANALYSIS", True)

    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "").strip()
    tavily_base_url: str = os.getenv("TAVILY_BASE_URL", "https://api.tavily.com").rstrip("/")
    tavily_timeout_seconds: int = _as_int("TAVILY_TIMEOUT_SECONDS", 15, 5, 40)
    tavily_identity_depth: str = _depth("TAVILY_IDENTITY_DEPTH", "basic")
    tavily_detail_depth: str = _depth("TAVILY_DETAIL_DEPTH", "basic")
    tavily_retry_depth: str = _depth("TAVILY_RETRY_DEPTH", "advanced")
    tavily_country: str = os.getenv("TAVILY_COUNTRY", "").strip().lower()
    tavily_max_results_identity: int = _as_int("TAVILY_MAX_RESULTS_IDENTITY", 7, 4, 12)
    tavily_max_results_detail: int = _as_int("TAVILY_MAX_RESULTS_DETAIL", 8, 5, 15)
    tavily_include_raw_content: bool = False
    tavily_max_chars_per_source: int = _as_int("TAVILY_MAX_CHARS_PER_SOURCE", 6500, 1800, 16000)
    tavily_max_sources: int = _as_int("TAVILY_MAX_SOURCES", 40, 12, 45)
    # No local hard credit ceiling: internal cost controls must never interrupt a
    # valid investigation. Cost is reduced through caching, query de-duplication,
    # focused extraction and evidence-gap follow-ups. Only Tavily's actual account
    # limit can stop a request.
    tavily_followup_rounds: int = _as_int("TAVILY_FOLLOWUP_ROUNDS", 3, 0, 3)
    tavily_min_score: float = _as_float("TAVILY_MIN_SCORE", 0.35, 0.0, 1.0)
    minimum_source_relevance: int = _as_int("MINIMUM_SOURCE_RELEVANCE", 3, 0, 20)
    tavily_extract_enabled: bool = _as_bool("TAVILY_EXTRACT_ENABLED", True)
    tavily_extract_depth: str = _extract_depth("TAVILY_EXTRACT_DEPTH", "basic")
    tavily_extract_max_urls: int = _as_int("TAVILY_EXTRACT_MAX_URLS", 15, 4, 20)
    tavily_extract_chunks_per_source: int = _as_int("TAVILY_EXTRACT_CHUNKS_PER_SOURCE", 3, 1, 5)
    tavily_extract_timeout_seconds: int = _as_int("TAVILY_EXTRACT_TIMEOUT_SECONDS", 18, 8, 45)
    adaptive_followup_enabled: bool = _as_bool("ADAPTIVE_FOLLOWUP_ENABLED", True)

    stock_resolver_enabled: bool = _as_bool("STOCK_RESOLVER_ENABLED", True)
    stock_resolver_timeout_seconds: int = _as_int("STOCK_RESOLVER_TIMEOUT_SECONDS", 7, 3, 15)
    listed_profile_resolver_enabled: bool = _as_bool("LISTED_PROFILE_RESOLVER_ENABLED", True)

    cache_ttl_hours: int = _as_int("CACHE_TTL_HOURS", 168, 1, 720)
    # 历史表不设上限就会一直长：每份报告约 51 KB，一年几千单就是几百 MB。
    history_max_rows: int = _as_int("HISTORY_MAX_ROWS", 500, 20, 5000)
    # 完成/失败的任务状态多久后从内存里清掉。
    task_state_ttl_minutes: int = _as_int("TASK_STATE_TTL_MINUTES", 180, 5, 10080)
    cache_db_path: Path = ROOT / os.getenv("CACHE_DB_PATH", "runtime/cache/research_cache.db")
    task_workers: int = _as_int("TASK_WORKERS", 6, 1, 16)
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

    @property
    def api_keys(self) -> List[str]:
        return list(dict.fromkeys(key for key in (self.deepseek_api_key, self.deepseek_api_key_backup) if key))

    @property
    def deepseek_ready(self) -> bool:
        return bool(self.api_keys)

    @property
    def tavily_ready(self) -> bool:
        return bool(self.tavily_api_key)

    @property
    def api_ready(self) -> bool:
        return self.deepseek_ready and self.tavily_ready

    @property
    def exposed_without_token(self) -> bool:
        """监听在非回环地址却没有设 token —— 启动时大喊一声。"""
        return not self.access_token and self.host not in LOOPBACK_HOSTS


settings = Settings()
settings.cache_db_path.parent.mkdir(parents=True, exist_ok=True)
