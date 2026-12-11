"""v9.6 阶段一：输入页轨道层（参考图的天体动效）的结构、动效与降级守卫。"""
from __future__ import annotations

import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def _read(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


def _block(css: str, selector: str) -> str:
    return css.split(selector + "{", 1)[1].split("}", 1)[0]


def test_hero_has_orbit_layer() -> None:
    html = _read("index.html")
    assert '<div aria-hidden="true" class="orbit-field">' in html
    assert html.count('class="orbit-ring') == 3
    # 只有外两圈挂珠子：最内圈的端点落在标题文字下面，珠子会被文字盖掉
    assert html.count('class="orbit-track') == 2
    # 每圈两个球、一左一右：球永远停在椭圆的水平两端，
    # 不会转到上下两端被 hero 边界裁掉
    assert html.count('class="orbit-node') == 4
    assert html.count("node-end") == 2


def test_orbit_nodes_carry_no_text() -> None:
    """参考图的卫星只有图标、没有文字。

    给卫星加中文标签会在卡片缝隙里散成碎字，越描越脏——这是实测截图验证过的，
    不是审美偏好：标签文字是上一版轨道层唯一看着脏的东西。
    """
    html = _read("index.html")
    assert "data-label" not in html
    assert re.search(r'<span class="orbit-node[^"]*"></span>', html)


def test_orbit_rings_are_elliptical() -> None:
    """正圆的环在 780px 高的 hero 里会上下溢出，被裁成断弧；必须用椭圆。"""
    css = _read("styles.css")
    for selector in (".ring-a", ".ring-b", ".ring-c"):
        block = _block(css, selector)
        width = re.search(r"width:([^;]+)", block).group(1)
        height = re.search(r"height:([^;]+)", block).group(1)
        assert width != height, f"{selector} 是正圆，会被 hero 上下裁切"


def test_orbit_css_defines_rotation_and_counter_rotation() -> None:
    css = _read("styles.css")
    # 不能和 styles.css 里已有的 @keyframes orbitSpin 撞名（那是报告页加载动画）
    assert css.count("@keyframes heroOrbit{") == 1
    assert css.count("@keyframes heroOrbitCounter{") == 1


def test_orbit_layer_is_decorative_and_motion_can_be_disabled() -> None:
    css = _read("styles.css")
    field = _block(css, ".orbit-field")
    assert "position:absolute" in field
    assert "pointer-events:none" in field
    # 尊重系统的"减少动态效果"设置
    assert re.search(r"@media \(prefers-reduced-motion:reduce\)\{[^@]*orbit-track", css)
