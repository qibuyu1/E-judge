# 链网E判 v9.6 阶段一实施计划：删除封面页 + 首页轨道层

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让站点打开即落在查询工作台，并给 `.search-hero` 加一层纯 CSS 的同心轨道动态层。

**Architecture:** 删掉整个 `.landing` 封面页（HTML 块 + 依赖它的 CSS + query.js 里的揭示逻辑），`#dashboard` 去掉 `hidden` 成为默认视图；在 `.search-hero` 内新增 `.hero-mark`（居中 logo）与 `.orbit-field`（3 条同心圆环 + 3 条异速异向的节点轨道 + 一圈点阵），全部靠 CSS `@keyframes` 驱动，不引入任何依赖。

**Tech Stack:** 纯 HTML / CSS / 原生 JS（无打包、无框架）；pytest 做字符串断言。

**Spec:** `docs/superpowers/specs/2026-12-12-frontend-orbit-design.md`

## Global Constraints

- 不引入任何 JS/CSS 依赖、构建工具、Canvas/WebGL。
- 装饰层必须 `aria-hidden="true"` 且 `pointer-events:none`，不进键盘 Tab 序列。
- 所有新增动画必须被 `@media (prefers-reduced-motion:reduce)` 关掉。
- 保留现有红色品牌变量（`--red-*` / `--bank-*`），不改整体配色。
- 不碰 `frontend/report.html`、`frontend/report.js`、`web_app/` 任何后端文件。
- 不提升 build id：`web_app/main.py:43-50` 的中间件已对 `/static/*` 打 `no-store`，不存在缓存陈旧风险。
- 卫星节点标签只用中文取证来源词，**不得**使用任何第三方品牌 logo 或商标。
- 提交信息沿用仓库现有风格（`v9.x：中文描述`）。

## Review Focus

1. **`/?query=1` 回跳**：`frontend/report.js:1025`、`frontend/report.js:1154`、`frontend/report.html:17`、`frontend/report.html:21` 都靠这个 URL 回查询页。封面页删掉后它必须仍然可用、不报错、不留白屏。
2. **装饰层压住输入框**：`.orbit-field` 是绝对定位元素，若层级没管好，圆环会画在 `<input>` 白色背景之上。必须靠 `.search-hero>:not(.orbit-field){position:relative;z-index:2}` 兜住。
3. **减少动效偏好**：系统开启「减少动态效果」的设备上，轨道必须静止而不是变快或抖动。
4. **窄屏溢出**：`.search-hero` 有 `overflow:hidden`，`min()` 尺寸在 320px 宽下不能把圆环撑出横向滚动条。
5. **删掉 `.landing` 后 `body` 背景**：`frontend/styles.css:1195` 的 `body{background:var(--bank-red)}` 原本被 `.landing` 盖住，删掉后它直接暴露在 `.dashboard` 之外，需确认页面没有白边。

---

### Task 1: 为「封面页已删除」写失败测试

**Files:**
- Create: `tests/test_v96_landing_removed.py`

**Interfaces:**
- Consumes: 无
- Produces: 该文件后续不再被其他任务引用；Task 2 必须让它由红转绿。

- [ ] **Step 1: 写失败测试**

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_v96_landing_removed.py -v`
Expected: 4 个用例全部 FAIL

- [ ] **Step 3: 提交测试**

```bash
git add tests/test_v96_landing_removed.py
git commit -m "test: v9.6 阶段一 首页封面页删除的失败测试"
```

---

### Task 2: 删除封面页

**Files:**
- Modify: `frontend/index.html:8-9`（删内联 direct-query-mode）、`:16-30`（删整个 `.landing`）、`:31`（`#dashboard` 去掉 `hidden=""`）
- Modify: `frontend/styles.css:12-14`（删 `.landing*`/`.grid-plane`/`.orb*`/`@keyframes gridFlow`/`@keyframes floatOrb`/`@keyframes fadeHint`）、`:263`（选择器列表去掉 `.landing h1`）、`:1068`、`:1196-1199`、`:1359`、`:31`（移动端 `.landing h1`/`.landing-subtitle`）、`:32`（打印样式里的 `.landing`）
- Modify: `frontend/query.js:70-89`（整段删除）、`:92`（删 `if (landing) landing.hidden = true;`）
- Test: `tests/test_v96_landing_removed.py`

**Interfaces:**
- Consumes: 无
- Produces: 一个不再包含任何 `landing` 相关选择器的 `styles.css`、一个默认可见的 `#dashboard`、一个不再引用 `$("#landing")` 的 `query.js`。Task 4 在此基础上加轨道结构。

- [ ] **Step 1: 确认测试当前是红的**

Run: `python -m pytest tests/test_v96_landing_removed.py -v`
Expected: 4 FAIL

- [ ] **Step 2: 删 `index.html` 的封面页**

删除第 8、9 行的 `<script>` 与 `<style>` 整行；删除第 16–30 行从 `<section aria-label="链网E判首页" class="landing" id="landing">` 到对应 `</section>` 的整块；把第 31 行改成：

```html
<main class="dashboard" id="dashboard">
```

保留第 10 行的 `<!-- compatibility-build: 20260802.1 -->` 注释和第 80 行的 `<script defer="" src="/static/query.js?v=20260802.6"></script>`。

- [ ] **Step 3: 删 `styles.css` 的封面页样式**

按行号删除下列整行（同行的选择器与声明一起删，不要保留空行）：`12`、`13`、`14`、`1068`、`1359`。

第 `263` 行原本是：

```css
.brand strong,.company-panel h3,.loading-panel h2,.search-title h2,.landing h1{
```

改成：

```css
.brand strong,.company-panel h3,.loading-panel h2,.search-title h2{
```

第 `1196`–`1199` 行四条 `.landing*{...!important}` 整行删除。第 `31` 行（`@media (max-width:780px)` 那一整行太长，只删其中两段）把 `.landing h1{letter-spacing:.06em}.landing-subtitle{font-size:18px;letter-spacing:.05em}` 删掉，该行其余内容原样保留。第 `32` 行（`@media print`）把 `.landing,` 从选择器列表里删掉，即开头变成 `@media print{.topbar,.search-hero,...`。

- [ ] **Step 4: 删 `query.js` 的封面页逻辑**

删除第 70–89 行整段（`const landing = $("#landing");` 到 `startButton` 的 `addEventListener` 结束）。第 91–100 行的 `openQueryWorkspace` 里删掉第 92 行 `if (landing) landing.hidden = true;`，其余保留：

```javascript
function openQueryWorkspace({ restoreQuery = false } = {}) {
  if (dashboard) dashboard.hidden = false;
  const field = $("#companyQuery");
  if (field) field.value = "";
  requestAnimationFrame(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
    field?.focus();
  });
}
```

确认 `const dashboard = $("#dashboard");` 仍然存在（第 71 行原本就在，删 70–89 时不要连带删掉）。

- [ ] **Step 5: 跑测试确认转绿**

Run: `python -m pytest tests/test_v96_landing_removed.py -v`
Expected: 4 PASS

- [ ] **Step 6: 确认没有遗漏的 `landing` 引用**

Run: `python -m pytest tests/ -q -k "landing or final_rebuild or premium_rebuild"`
Expected: 只剩 `test_final_rebuild` 的 build id 之后在 Task 5 处理，其余全过。若这个 `-k` 过滤下有测试因为选择器消失而失败，先看它的断言再决定是否属于本任务范围。

- [ ] **Step 7: 提交**

```bash
git add frontend/index.html frontend/styles.css frontend/query.js
git commit -m "v9.6：删除首页封面页，站点打开即进入查询工作台"
```

---

### Task 3: 为「轨道层存在」写失败测试

**Files:**
- Create: `tests/test_v96_orbit_field.py`

**Interfaces:**
- Consumes: 无
- Produces: Task 4 必须让它由红转绿。

- [ ] **Step 1: 写失败测试**

```python
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def _read(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


def test_orbit_field_markup() -> None:
    html = _read("index.html")
    assert '<div aria-hidden="true" class="orbit-field">' in html
    assert html.count('class="orbit-ring') == 3
    assert html.count('class="orbit-track') == 3
    assert 'class="orbit-dust"' in html


def test_orbit_labels_are_domestic_sources() -> None:
    html = _read("index.html")
    for label in ("工商", "裁判", "年报", "交易所", "信用中国", "Tavily", "DeepSeek"):
        assert f'data-label="{label}"' in html
    assert 'class="hero-mark"' in html


def test_orbit_styles_and_reduced_motion() -> None:
    css = _read("styles.css")
    assert ".orbit-field{" in css
    assert "@keyframes orbitSpin{" in css
    assert ".orbit-track{" in css
    assert "@keyframes dustDrift{" in css
    reduce_block = css.split("@media (prefers-reduced-motion:reduce)")[-1]
    assert ".orbit-track" in reduce_block


def test_decor_does_not_cover_form() -> None:
    css = _read("styles.css")
    assert ".search-hero>:not(.orbit-field)" in css
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_v96_orbit_field.py -v`
Expected: 4 FAIL

- [ ] **Step 3: 提交测试**

```bash
git add tests/test_v96_orbit_field.py
git commit -m "test: v9.6 阶段一 首页轨道层的失败测试"
```

---

### Task 4: 加轨道层

**Files:**
- Modify: `frontend/index.html:40`（`.search-hero` 内部）
- Modify: `frontend/styles.css`（在 `.search-hero` 规则附近追加）
- Test: `tests/test_v96_orbit_field.py`

**Interfaces:**
- Consumes: Task 2 之后已是默认可见的 `#dashboard`。
- Produces: `.orbit-field` / `.orbit-ring` / `.orbit-track` / `.orbit-dust` / `.hero-mark` 五个类名与 `@keyframes orbitSpin`、`@keyframes dustDrift` 两个动画；Task 6 靠它们做视觉抽查。

- [ ] **Step 1: 确认测试当前是红的**

Run: `python -m pytest tests/test_v96_orbit_field.py -v`
Expected: 4 FAIL

- [ ] **Step 2: 在 `index.html` 的 `.search-hero` 里插入结构**

把第 41 行 `<div class="search-decor decor-one"></div><div class="search-decor decor-two"></div>` 整行替换为：

```html
<div aria-hidden="true" class="orbit-field">
<i class="orbit-ring ring-a"></i><i class="orbit-ring ring-b"></i><i class="orbit-ring ring-c"></i>
<div class="orbit-dust"></div>
<div class="orbit-track track-a"><span data-label="工商"></span><span data-label="裁判"></span></div>
<div class="orbit-track track-b"><span data-label="年报"></span><span data-label="交易所"></span><span data-label="信用中国"></span></div>
<div class="orbit-track track-c"><span data-label="Tavily"></span><span data-label="DeepSeek"></span></div>
</div>
<div class="hero-mark"><img alt="" src="/static/assets/logo.svg?v=20260802.6"/></div>
```

`<div class="search-title">` 及其后所有内容顺序不变。

- [ ] **Step 3: 在 `styles.css` 追加轨道样式**

放在 `.search-hero` 规则所在区域之后（Task 2 完成后的第 `18` 行附近），整段追加：

```css
/* v9.6 首页轨道层：纯 CSS 同心环 + 节点公转 */
.search-hero>:not(.orbit-field){position:relative;z-index:2}
.hero-mark{display:flex;justify-content:center;margin:0 0 16px}
.hero-mark img{width:clamp(56px,7vw,84px);height:clamp(56px,7vw,84px);filter:drop-shadow(0 10px 26px rgba(60,0,8,.42))}
.orbit-field{position:absolute;inset:0;z-index:0;pointer-events:none}
.orbit-ring{position:absolute;inset:0;margin:auto;border-radius:50%;border:1px solid rgba(120,19,29,.16);mix-blend-mode:multiply}
.ring-a{width:min(56vw,520px);height:min(56vw,520px)}
.ring-b{width:min(76vw,700px);height:min(76vw,700px);border-color:rgba(120,19,29,.12)}
.ring-c{width:min(96vw,880px);height:min(96vw,880px);border-color:rgba(120,19,29,.09);border-style:dashed}
.orbit-track{position:absolute;inset:0;margin:auto;border-radius:50%;animation:orbitSpin 48s linear infinite}
.track-a{width:min(56vw,520px);height:min(56vw,520px)}
.track-b{width:min(76vw,700px);height:min(76vw,700px);animation-duration:66s;animation-direction:reverse}
.track-c{width:min(96vw,880px);height:min(96vw,880px);animation-duration:82s}
.orbit-track span{position:absolute;top:0;left:50%;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;background:rgba(255,255,255,.88);border:1px solid rgba(120,19,29,.14);box-shadow:0 6px 16px rgba(60,0,8,.18),inset 0 1px rgba(255,255,255,.9);display:grid;place-items:center}
.orbit-track span::after{content:attr(data-label);font-size:9px;line-height:1;letter-spacing:.02em;color:#8a2a33;white-space:nowrap;animation:orbitSpin 48s linear infinite reverse}
.track-b span::after{animation-duration:66s}
.track-c span::after{animation-duration:82s}
.orbit-dust{position:absolute;inset:0;margin:auto;width:min(96vw,880px);height:min(96vw,880px);border-radius:50%;background-image:radial-gradient(circle 1px,rgba(120,19,29,.22) 99%,transparent);background-size:26px 26px;mix-blend-mode:multiply;-webkit-mask-image:radial-gradient(closest-side,transparent 34%,#000 60%,transparent 88%);mask-image:radial-gradient(closest-side,transparent 34%,#000 60%,transparent 88%);animation:dustDrift 24s linear infinite}
@keyframes orbitSpin{to{transform:rotate(360deg)}}
@keyframes dustDrift{to{background-position:26px 26px}}
@media (max-width:780px){.hero-mark img{width:48px;height:48px}}
```

`::after` 上的反向同周期动画用于抵消父级旋转、让标签始终水平——这一点不能省。

- [ ] **Step 4: 把新增动画并入减少动效约定**

`styles.css` 里已有 6 处 `@media (prefers-reduced-motion:reduce)`（Task 2 之后行号会前移）。在文件最后一处该媒体查询块内追加：

```css
.orbit-track,.orbit-track span::after,.orbit-dust{animation:none!important}
```

不要新建第 7 处媒体查询块，追加到已有的最后一处即可。

- [ ] **Step 5: 跑测试确认转绿**

Run: `python -m pytest tests/test_v96_orbit_field.py -v`
Expected: 4 PASS

- [ ] **Step 6: 确认 CSS 没有语法破损**

Run: `python -c "import pathlib,re;c=pathlib.Path('frontend/styles.css').read_text(encoding='utf-8');print(c.count('{'),c.count('}'))"`
Expected: 两个数字相等（花括号配平）

- [ ] **Step 7: 提交**

```bash
git add frontend/index.html frontend/styles.css
git commit -m "v9.6：首页新增同心轨道视觉层与品牌标志"
```

---

### Task 5: 删除视频资源并修掉过时的 build id 断言

**Files:**
- Delete: `frontend/assets/video/hero-bg.mp4`、`frontend/assets/video/README.txt`
- Modify: `tests/test_final_rebuild.py:86-97`
- Test: `tests/test_final_rebuild.py`

**Interfaces:**
- Consumes: Task 2 已确认 `index.html` 不再引用 `hero-bg.mp4`。
- Produces: 无

- [ ] **Step 1: 先看这个测试现在断言了什么**

Run: `python -m pytest tests/test_final_rebuild.py::test_frontend_uses_custom_dialog_and_new_graph_labels -v`
Expected: FAIL，报错里能看到 `assert "20260729.3" in app and "20260729.3" in html`

- [ ] **Step 2: 读第 86–97 行，确认变量名**

Run: `python -c "import pathlib;print(''.join(pathlib.Path('tests/test_final_rebuild.py').read_text(encoding='utf-8').splitlines(keepends=True)[85:97]))"`

确认承载 `report.js` 文本的变量名是不是 `app`、`report.html` 的是不是 `html`。

- [ ] **Step 3: 把写死的版本号改成一致性断言**

把该测试里 `assert "20260729.3" in app and "20260729.3" in html` 这一行替换成（变量名以 Step 2 的实际结果为准）：

```python
build = re.search(r'const CHAIN_BUILD_ID = "([^"]+)"', app).group(1)
assert f'CHAIN_BUILD_ID = "{build}"' in app
assert build in html
```

并在该文件顶部的 import 区加上 `import re`（若已有则跳过）。

- [ ] **Step 4: 跑测试确认转绿**

Run: `python -m pytest tests/test_final_rebuild.py -v`
Expected: 全部 PASS

- [ ] **Step 5: 删除视频资源**

确认 `git ls-files frontend/assets/video` 只列出那两个文件后：

```bash
git rm frontend/assets/video/hero-bg.mp4 frontend/assets/video/README.txt
```

若目录空了，`git` 会自动不留空目录；不要手动 `rmdir` 后再 `git add`。

- [ ] **Step 6: 确认没有残留引用**

Run: `python -c "import pathlib;[print(p) for p in pathlib.Path('.').rglob('*') if p.is_file() and p.suffix in {'.html','.js','.css','.py','.md'} and 'hero-bg' in p.read_text(encoding='utf-8',errors='ignore')]"`
Expected: 无输出。若 `docs/api-and-video.md` 提到它，改掉那段描述或删掉那一节——文档不能指向已不存在的文件。

- [ ] **Step 7: 提交**

```bash
git add -A
git commit -m "v9.6：移除已废弃的首页背景视频，修正过时的构建号断言"
```

---

### Task 6: 全量验证与交付

**Files:**
- 无代码改动

**Interfaces:**
- Consumes: Task 1–5 的全部产物。
- Produces: 一份可给用户看的验证证据。

- [ ] **Step 1: 跑全量测试**

Run: `python -m pytest tests/ -q`
Expected: 全绿。Task 5 修掉的失败、以及 `test_tavily_pipeline` 的 tmpdir 错误应都消失；若 tmpdir 错误复现，说明是本机沙箱的临时目录问题而非代码问题，记下来单独说明。

- [ ] **Step 2: 起服务抽查页面与静态资源**

Run: `python start_web.py`（后台任务，记下它打印的端口）

然后：
- `Invoke-RestMethod http://127.0.0.1:<端口>/` → 返回的 HTML 里不应出现 `id="landing"`
- `Invoke-RestMethod http://127.0.0.1:<端口>/static/styles.css` → 应包含 `.orbit-field{`
- `Invoke-RestMethod http://127.0.0.1:<端口>/static/assets/video/hero-bg.mp4` → 应返回 404

- [ ] **Step 3: 尽力做一次真实渲染截图**

Run: `msedge --headless --disable-gpu --screenshot=orbit.png --window-size=1440,900 http://127.0.0.1:<端口>/`
（`msedge.exe` 常见路径 `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`）

若成功，用 `read_image` 看一眼截图；若机器上找不到浏览器，跳过这一步，并在给用户的汇报里明说"视觉效果我没能亲眼确认，需要你打开看一眼"。

- [ ] **Step 4: 停掉服务**

Run: 把 Step 2 的后台任务 `job_kill` 掉。

- [ ] **Step 5: 给用户过目**

把改动清单、测试结果、截图（若有）发给用户，等他说"可以"再进阶段二和推送 GitHub。本阶段**不**推送。

---

## 自审记录

- **Spec 覆盖**：删封面页 → Task 1/2；轨道层 → Task 3/4；删 8.8MB 视频 → Task 5；修过时断言 → Task 5；`/?query=1` 仍可用 → Review Focus 第 1 条 + Task 2 Step 6。
- **刻意不做**：不提升 build id（`no-store` 已覆盖）；不做鼠标视差（收益不抵风险）；不重构 `styles.css` 整体结构；不使用第三方品牌 logo。
- **类型一致性**：类名 `orbit-field` / `orbit-ring` / `orbit-track` / `orbit-dust` / `hero-mark`，环与轨道子类 `ring-a|b|c`、`track-a|b|c`，在两处任务与两处测试里拼写一致。
- **计划长度**：约等于它描述的代码量，无函数体转录。
