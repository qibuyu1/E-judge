"""Audit items 11, 12, 13 and 20: dead endpoint, credit-burning route, URL gate, latin names."""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from web_app import main as main_module
from web_app.query_utils import QueryValidationError, parse_entity_query
from web_app.search_service import _is_public_url


def test_analyze_endpoint_is_removed() -> None:
    """It skipped the TaskManager semaphore and no caller ever used it."""

    client = TestClient(main_module.app)
    response = client.post("/api/analyze", json={"query": "南京钢铁股份有限公司"})
    assert response.status_code in (404, 405)


def test_debug_search_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """One GET burns a Tavily credit, so any <img> tag could drain the account."""

    monkeypatch.setattr(
        main_module, "settings", dataclasses.replace(main_module.settings, debug_endpoints=False)
    )
    client = TestClient(main_module.app)
    response = client.get("/api/search/debug", params={"q": "南京钢铁"})
    assert response.status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "http://2130706433/",
        "http://0x7f000001/",
        "http://0177.0.0.1/",
        "http://[::1]/",
        "http://[fd00::1]/",
        "http://[fe80::1]/",
        "http://localhost./",
        "http://foo.localhost/",
        "http://0.0.0.0/",
        "http://172.30.0.1/",
        "http://172.31.255.255/",
        "http://metadata.google.internal/",
    ],
)
def test_private_and_loopback_urls_are_blocked(url: str) -> None:
    assert _is_public_url(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "https://www.gov.cn/zhengce/index.htm",
        "https://www.cninfo.com.cn/new/disclosure",
        "https://www.qcc.com/firm/abc.html",
    ],
)
def test_public_https_urls_survive_the_gate(url: str) -> None:
    assert _is_public_url(url) is True


@pytest.mark.parametrize("name", ["BYD", "Apple", "Siemens", "Bosch", "TSMC", "3M"])
def test_latin_company_names_are_names_not_bad_codes(name: str) -> None:
    query = parse_entity_query(name)
    assert query.query_type == "company_name"


@pytest.mark.parametrize("value", ["6002821", "12345678901234567890"])
def test_malformed_digit_codes_still_fail_loudly(value: str) -> None:
    with pytest.raises(QueryValidationError):
        parse_entity_query(value)
