# 链网E判 v9.6 阶段一设计：删除封面页 + 首页轨道星图

日期：2026-12-12
状态：待用户确认

## 一、意图与原因

用户反馈两件事：

1. 现在打开站点先看到一个整屏视频封面，必须点"开始使用"才进查询区。用户认为这一步是多余的，要求把这整个封面页删掉。
2. 首页"单调了点"，希望有参考图那样一层轨道式动态效果。

参考图的结构是：中心一个主体标志，外圈数条极细椭圆轨道，轨道上分布小型圆形"卫星"节点，节点周围有稀疏点阵粒子，整体低饱和、细线、留白多。

本阶段只做前端首页。后端的 bug 排查、检索准确性、评分专业性拆成阶段二~四，各自单独设计。

## 二、目标

- 打开站点直接落在查询工作台，零点击进入输入框。
- 首页获得一层不抢内容的轨道动态，语义上表达"多源取证"，而不是纯装饰。
- 仓库瘦身 8.9MB（删掉不再使用的背景视频）。
- 删除后不破坏报告页回跳查询页的路径（`/?query=1` 仍然可用）。

## 三、非目标

- 不改报告页（`report.html` / `report.js`）。
- 不改后端任何代码。
- 不改风险评分逻辑。
- 不重构 1839 行 `styles.css` 的整体结构（只做本阶段的增删）。

## 四、反目标（即使技术上能跑也算失败）

- 动画导致首屏可交互时间明显变慢。
- 查询框、能力说明、状态提示的视觉层级被装饰层削弱。
- 不支持 `prefers-reduced-motion` 的机器上仍然持续动。
- 为了动效引入 JS 动画库、Canvas/WebGL 或构建工具。

## 五、约束

- 前端是无打包的静态资源（`index.html` + `styles.css` + `query.js` 直接由 FastAPI 静态托管），本阶段不引入任何依赖。
- 仓库既有测试风格是对前端产物做字符串断言（见 `tests/test_final_rebuild.py:86`），本阶段沿用。
- 保留现有红色品牌体系（`--red-*` 变量），不换成参考图的米白底。
- 装饰层必须 `aria-hidden="true"` 且 `pointer-events:none`，不能进键盘 Tab 序列。

## 六、方案

考虑过三条路：

**A. 整体改造成参考图的米白细线风格。**
否决。会丢掉现在的红色银行识别，而且浅色底上要重做 1700+ 条规则里的大量 `!important` 覆盖色，改动面远超预期。

**B. 保留红色主体，删掉封面页，把轨道星图作为首页查询区的背景层。**
采纳。

**C. 只删封面页，不加任何动态。**
否决。用户明确要动态效果，只删不加等于没解决第二个诉求。

B 的具体做法：轨道层放在 `.search-hero` 内，作为整段 hero 的背景装饰，中心点在 hero 上部，品牌标志回到中心位置（删掉封面页后首页就没有 logo 大图了，需要补回来）。轨道上的卫星节点用短中文标签标注取证来源，让这层装饰同时承担"多源取证"的信息功能。

## 七、具体改动

### 1. `frontend/index.html`

- 删除整个 `<section class="landing" id="landing">`（含 `<video>`、`.landing-fallback`、`.landing-mask`、`.landing-brand`）。
- 删除 `<head>` 里两行 `direct-query-mode` 的内联脚本与内联样式。
- `#dashboard` 去掉 `hidden` 属性，成为默认视图。
- `.search-hero` 内新增：

```html
<div class="hero-mark">
  <img src="/static/assets/logo.svg?v=<build>" alt="链网E判标志"/>
</div>
<div class="orbit-field" aria-hidden="true">
  <i class="orbit-ring ring-1"></i>
  <i class="orbit-ring ring-2"></i>
  <i class="orbit-ring ring-3"></i>
  <div class="orbit-track track-1"><span data-label="工商"></span><span data-label="裁判"></span></div>
  <div class="orbit-track track-2"><span data-label="年报"></span><span data-label="交易所"></span><span data-label="信用中国"></span></div>
  <div class="orbit-track track-3"><span data-label="Tavily"></span><span data-label="DeepSeek"></span></div>
  <div class="orbit-dust"></div>
</div>
```

现有 `.search-decor` 两枚旋转圆圈被轨道层取代，一并删除。

### 2. `frontend/styles.css`

删除：

- `.landing`、`.landing-video`、`.landing-fallback`、`.landing-mask`、`.landing-brand`、`.landing-eyebrow`、`.landing h1`、`.landing-subtitle`、`.start-button`、`.landing-hint` 全部规则。
- `.grid-plane`、`.orb`、`.orb-a/b/c` 及 `@keyframes gridFlow`、`@keyframes floatOrb`、`@keyframes fadeHint`。
- `.search-decor`、`.decor-one`、`.decor-two`、`@keyframes rotateDecor`。
- 散落在文件后半段的 `.landing*` 覆盖规则（第 263、1068、1196–1199、1359 行等处的 `!important` 补丁）。
- `@media print` 里的 `.landing` 选择器。
- `@media (max-width:780px)` 里的 `.landing h1`、`.landing-subtitle`。

新增：

- `.hero-mark`：居中 logo，尺寸 `clamp(64px, 9vw, 104px)`。
- `.orbit-field`：绝对定位铺满 hero，`pointer-events:none`，`aria-hidden` 对应。
- `.orbit-ring`：`border-radius:50%`、极细 `rgba(255,255,255,.10~.18)` 描边，三层不同半径与倾斜角度（`transform: rotateX(...) rotateZ(...)`），给出椭圆投影感。
- `.orbit-track`：承载节点的旋转容器，`animation: orbitSpin Ns linear infinite`，三条不同方向（其中一条 `reverse`）、不同周期（38s / 56s / 72s）。
- `.orbit-track span`：玻璃质感小圆（`backdrop-filter` + 半透明白底 + 细描边），`::after` 用 `content: attr(data-label)` 显示 9px 中文标签；容器反向旋转让标签始终水平。
- `.orbit-dust`：用两三个 `radial-gradient` 叠加的点阵，做缓慢漂移。
- `@media (prefers-reduced-motion: reduce)`：所有轨道 `animation:none`，点阵静止。

### 3. `frontend/query.js`

- 删除 `landing`、`heroVideo`、`revealed`、`revealLanding()`、`startButton` 点击逻辑、`video-missing` 回退定时器（第 70–89 行整段）。
- `openQueryWorkspace()` 去掉 `landing.hidden = true` 一行，其余保留。
- 提升 `CHAIN_BUILD_ID`，并同步 `index.html` 的 `?v=` 查询串。

### 4. 删除文件

- `frontend/assets/video/hero-bg.mp4`（8.8MB）
- `frontend/assets/video/README.txt`

### 5. 修掉唯一的既有失败用例

`tests/test_final_rebuild.py:91` 断言 `"20260729.3"` 出现在 `report.js` 与 `report.html`，但实际 build id 已是 `20260802.6`。这是测试过时，不是功能坏。

改为断言两处 build id 一致（从 `report.js` 取出 `CHAIN_BUILD_ID`，再断言 `report.html` 里也有同一个值），以后升级版本号不需要再改测试。

### 6. 新增测试

`tests/test_v96_landing_and_orbit.py`，字符串断言：

- `index.html` 不含 `id="landing"`、不含 `hero-bg.mp4`、不含 `direct-query-mode`。
- `index.html` 的 `#dashboard` 不带 `hidden`。
- `styles.css` 不含 `.landing{`、不含 `@keyframes gridFlow`。
- `styles.css` 含 `.orbit-field`、`orbitSpin`、`prefers-reduced-motion`。
- `query.js` 不含 `startButton`、不含 `revealLanding`。
- 装饰层带 `aria-hidden="true"`。

## 八、我替你先定下的（可以推翻）

- **卫星标签用中文短词，不用仿制的第三方 logo。** 参考图里是 Cherry Studio / OpenCode 这类真实品牌图标；我们没有那些站点的授权，也不该在首页冒充合作方。用「工商」「裁判」「年报」这类取证来源词，既安全又和业务对得上。
- **不做鼠标视差。** 参考图本身是静态的，转动已经足够表达"在跑"。视差要加 `pointermove` 监听和 `requestAnimationFrame` 节流，收益不抵风险。如果你想要，说一声我单独加。
- **删掉 8.8MB 视频文件本身，不只是取消引用。** 它在 git 历史里仍会保留，但工作区和之后的 clone 会小很多。

## 九、留给实施者决定的

- 三条轨道的具体半径与倾角数值，按 1440px 宽度调到"在 hero 里不压字、不溢出"为准。
- 点阵的密度和透明度。
- 卫星节点的数量分布（当前设计 2 / 3 / 2 共 7 个）。
