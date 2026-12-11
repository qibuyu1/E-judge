from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def _read(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


def test_index_has_no_landing_section() -> None:
    html = _read("index.html")
    assert 'id="landing"' not in html
    assert 'class="landing' not in html
    assert "hero-bg.mp4" not in html
    assert "startButton" not in html
    assert "direct-query-mode" not in html


def test_dashboard_is_default_view() -> None:
    html = _read("index.html")
    assert '<main class="dashboard" id="dashboard">' in html
    assert 'class="dashboard" hidden' not in html


def test_query_js_has_no_landing_logic() -> None:
    js = _read("query.js")
    assert "revealLanding" not in js
    assert "startButton" not in js
    assert "heroVideo" not in js


def test_styles_have_no_landing_rules() -> None:
    css = _read("styles.css")
    assert ".landing{" not in css
    assert ".landing h1" not in css
    assert "@keyframes gridFlow" not in css
    assert "@keyframes rotateDecor" not in css
