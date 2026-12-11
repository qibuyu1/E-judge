"""v9.9.2：依赖清单与实际 import 对齐 + 图谱边 id 转义。

审计 21：`requirements.txt` 里 `networkx`、`jsonschema` 全仓库零 import，
`neo4j` 只有旧版 `pipeline/` 用，装 Web 服务时白装三个包、多背三个升级负担。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIREMENT_FILES = (
    ROOT / "requirements.txt",
    ROOT / "pipeline" / "requirements.txt",
)

# 包名与 import 名不一致的少数情况
MODULE_ALIASES = {
    "python-dotenv": "dotenv",
}

_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", re.MULTILINE)


def _declared_packages(path: Path) -> list[str]:
    names: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name = re.split(r"[<>=!~\[;]", line, maxsplit=1)[0].strip().lower()
        if name:
            names.append(MODULE_ALIASES.get(name, name.replace("-", "_")))
    return names


def _imported_modules(directory: Path, skip: tuple[str, ...] = ()) -> set[str]:
    found: set[str] = set()
    for path in directory.rglob("*.py"):
        relative = path.relative_to(directory).as_posix()
        if any(relative.startswith(prefix) for prefix in skip):
            continue
        found.update(_IMPORT_RE.findall(path.read_text(encoding="utf-8", errors="ignore")))
    return found


def test_web_requirements_has_no_unused_dependency() -> None:
    imported = _imported_modules(ROOT, skip=("pipeline/",))
    unused = sorted(name for name in _declared_packages(ROOT / "requirements.txt") if name not in imported)
    assert unused == [], f"requirements.txt 声明了没有任何 import 的包：{unused}"


def test_pipeline_requirements_declares_neo4j_where_it_is_used() -> None:
    root_packages = _declared_packages(ROOT / "requirements.txt")
    assert "neo4j" not in root_packages, "neo4j 只被旧版 pipeline 使用，不该进 Web 服务的依赖清单"

    pipeline_requirements = ROOT / "pipeline" / "requirements.txt"
    assert pipeline_requirements.exists(), "pipeline 的依赖应有独立清单"
    assert "neo4j" in _declared_packages(pipeline_requirements)

    pipeline_imports = _imported_modules(ROOT / "pipeline")
    assert "neo4j" in pipeline_imports, "pipeline/requirements.txt 声明 neo4j，但 pipeline 里已经没人 import"


def test_graph_edge_id_is_escaped_in_report_template() -> None:
    """`data-edge-id="${edge.id}"` 是唯一没走 escapeHTML 的插值，补齐。"""
    source = (ROOT / "frontend" / "report.js").read_text(encoding="utf-8")
    assert 'data-edge-id="${edge.id}"' not in source
    assert 'data-edge-id="${escapeHTML(edge.id)}"' in source


def test_app_version_matches_newest_changelog_entry() -> None:
    """版本号曾经漂移过：CHANGELOG 写到 9.8.3，`/api/config` 还在报旧值。"""
    from web_app.config import settings

    changelog = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^##\s+v?(\d+\.\d+\.\d+)\b", changelog, re.MULTILINE)
    assert headings, "CHANGELOG 里找不到版本标题"
    assert settings.app_version == headings[0], (
        f"config.app_version={settings.app_version} 与 CHANGELOG 最新条目 v{headings[0]} 不一致"
    )
