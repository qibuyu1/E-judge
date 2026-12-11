"""截断重试的额度增长（审计 31 项补充 · v9.9.6）。

`finish_reason == "length"` 时模型的输出是被 token 上限硬切掉的，跟"模型没按格式
输出"是两件事。修前既不检查 finish_reason，重试额度又是 `1.2 if attempt else 1`
——attempt=1 和 attempt=2 都是 1.2 倍，等于第二次重试没有任何加额。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from web_app import deepseek_client as deepseek_module
from web_app.deepseek_client import DeepSeekClient, DeepSeekResponseError
from web_app.schemas import IdentityResolution

VALID = (
    '{"company_name": "华为技术有限公司", "short_name": "华为", "aliases": [],'
    ' "verified": true, "confidence": 0.9, "source_ids": []}'
)
TRUNCATED = '{"company_name": "华为技术有限'


class _FakeCompletions:
    def __init__(self, script, seen):
        self._script = script
        self._seen = seen

    async def create(self, **kwargs):
        self._seen.append(kwargs)
        spec = self._script.pop(0)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=spec["content"]),
                    finish_reason=spec["finish_reason"],
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )


class _FakeClient:
    def __init__(self, script, seen):
        self.chat = SimpleNamespace(completions=_FakeCompletions(script, seen))

    async def close(self):
        return None


def _install(monkeypatch, script):
    seen = []
    monkeypatch.setattr(DeepSeekClient, "_client", lambda self: _FakeClient(script, seen))
    monkeypatch.setattr(deepseek_module.deepseek_client, "reset_usage", lambda: None)
    return seen


def _call(max_tokens):
    return deepseek_module.deepseek_client._call_json_model(
        model="test-model",
        system="system",
        prompt="prompt",
        response_type=IdentityResolution,
        max_tokens=max_tokens,
    )


def test_truncated_output_doubles_the_token_budget(monkeypatch):
    seen = _install(
        monkeypatch,
        [
            {"content": TRUNCATED, "finish_reason": "length"},
            {"content": VALID, "finish_reason": "stop"},
        ],
    )

    result = asyncio.run(_call(2000))

    assert result.company_name == "华为技术有限公司"
    assert [call["max_tokens"] for call in seen] == [2000, 4000]


def test_truncated_output_retries_with_a_shorter_answer_instruction(monkeypatch):
    seen = _install(
        monkeypatch,
        [
            {"content": TRUNCATED, "finish_reason": "length"},
            {"content": VALID, "finish_reason": "stop"},
        ],
    )

    asyncio.run(_call(2000))

    retry_prompt = seen[1]["messages"][1]["content"]
    assert "截断" in retry_prompt
    assert "精简" in retry_prompt


def test_invalid_json_keeps_the_original_budget_with_a_20_percent_allowance(monkeypatch):
    seen = _install(
        monkeypatch,
        [
            {"content": "这不是 JSON", "finish_reason": "stop"},
            {"content": VALID, "finish_reason": "stop"},
        ],
    )

    asyncio.run(_call(2000))

    assert [call["max_tokens"] for call in seen] == [2000, 2400]


def test_repeated_truncation_stops_at_the_output_ceiling(monkeypatch):
    seen = _install(
        monkeypatch,
        [{"content": TRUNCATED, "finish_reason": "length"} for _ in range(6)],
    )

    with pytest.raises(DeepSeekResponseError):
        asyncio.run(_call(5000))

    budgets = [call["max_tokens"] for call in seen]
    assert max(budgets) == 8000
    assert budgets == sorted(budgets)
