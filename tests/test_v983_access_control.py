"""审计 10/30：给 /api/* 加共享 token 鉴权，并把"认不出就当 False"的布尔解析改成显式报错。

原来整个 web_app 没有 Depends、没有 header 校验、没有 IP 限制。默认监听 127.0.0.1 时
风险有限，但为了多人使用把 APP_HOST 改成 0.0.0.0 之后，内网任意主机 GET /api/history
就能拿到最近 30 家企业的名称、统一社会信用代码与风险分，再逐个 /api/reports/<id>
取含法人、涉诉与来源全文的完整报告。
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from web_app import main as main_module
from web_app.config import _as_bool


def test_api_rejects_requests_without_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """配了 token 就必须带上，否则客户名单等于公开的。"""
    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, access_token="s3cret")
    )

    client = TestClient(main_module.app)

    assert client.get("/api/history").status_code == 401
    assert client.get("/api/history", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_api_accepts_the_configured_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, access_token="s3cret")
    )

    response = TestClient(main_module.app).get(
        "/api/history", headers={"Authorization": "Bearer s3cret"}
    )

    assert response.status_code == 200


def test_health_stays_open_for_monitoring(monkeypatch: pytest.MonkeyPatch) -> None:
    """健康检查只回版本号和就绪布尔值，不含客户数据，探活工具不该被迫带 token。"""
    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, access_token="s3cret")
    )

    assert TestClient(main_module.app).get("/api/health").status_code == 200


def test_page_routes_stay_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """页面本身要能打开，token 由页面里的 JS 补进请求头。"""
    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, access_token="s3cret")
    )

    assert TestClient(main_module.app).get("/").status_code == 200


def test_local_use_without_token_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """默认单机使用时不该突然要求登录。"""
    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, access_token="")
    )

    assert TestClient(main_module.app).get("/api/history").status_code == 200


def test_exposed_without_token_is_flagged() -> None:
    """绑到网卡上却又不配 token，等于把报告库摊在局域网上。"""
    lan = dataclasses.replace(main_module.settings, host="0.0.0.0", access_token="")
    lan_with_token = dataclasses.replace(main_module.settings, host="0.0.0.0", access_token="s3cret")
    local = dataclasses.replace(main_module.settings, host="127.0.0.1", access_token="")

    assert lan.exposed_without_token is True
    assert lan_with_token.exposed_without_token is False
    assert local.exposed_without_token is False


def test_boolean_config_rejects_typos(monkeypatch: pytest.MonkeyPatch) -> None:
    """TAVILY_EXTRACT_ENABLED=ture 过去会静默关掉整条 Extract 通道，现在必须报错。"""
    monkeypatch.setenv("AUDIT_BOOL_FLAG", "ture")

    with pytest.raises(ValueError, match="AUDIT_BOOL_FLAG"):
        _as_bool("AUDIT_BOOL_FLAG", True)


def test_boolean_config_accepts_known_spellings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_BOOL_FLAG", " on ")
    assert _as_bool("AUDIT_BOOL_FLAG", False) is True

    monkeypatch.setenv("AUDIT_BOOL_FLAG", "False")
    assert _as_bool("AUDIT_BOOL_FLAG", True) is False
