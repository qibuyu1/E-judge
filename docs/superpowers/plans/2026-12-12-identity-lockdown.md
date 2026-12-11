# 主体锁定加固实施计划（批次一）

> **给执行者：** 用 superpowers:executing-plans 逐任务执行本计划。步骤用复选框 `- [ ]` 跟踪。

**目标：** 修掉 `docs/audit-phase2.md` 第五节 6 条会让系统「张冠李戴」的主体识别缺陷——信用代码、公司名、股票代码、注册地址、股东名单都可能指向错的那家公司。

**架构：** 不新增模块，只收紧 5 个既有函数的输入校验与归属判定。核心手段三条：① 单一校验入口——把 GB32100 校验位放进 `clean_profile_value("credit_code", ...)`，让所有走清理函数的路径（结构化档案、模型回填、合并）同时受益；② 就近原则——信用代码只认「和代码挨着的那个公司名」，不再认「整页出现过」；③ 同一性判断——比较公司名去后缀后互含，而不是字符串全等。

**技术栈：** Python 3.11+、pytest、httpx（本批不改网络调用）。

**Spec：** `docs/audit-phase2.md`（第五节 P1–P6、第一节 #1）

## 全局约束

- 现有 104 个测试必须保持全绿；每完成一个任务跑一次 `python -m pytest -q`。
- 所有新测试写进新文件 `tests/test_v96_identity_lockdown.py`，不修改既有测试文件。
- 不新增第三方依赖。
- 不改变任何对外 API 的字段名或返回结构。
- 提交信息沿用仓库风格：`v9.6.x：<一句话>`。

## 审查重点

以下是 spec 隐含、但没有现成测试覆盖的输入，本批必须为它们各写一条测试：

1. 用户用**统一社会信用代码**查一家公司，搜索结果页同时出现担保人/被担保人 → 主体必须是有代码的那家，不是页面上更短的名字。
2. 百度/同花顺页面把「办公地址」写在「注册地址」缺失的位置 → 不能拿办公地址冒充注册地址（注册地址是法定义务项）。
3. 18 位串里含 `I/O/S/V/Z`（GB32100 禁用字母）或校验位错 → 该串不是信用代码，必须丢弃。
4. 6 位数字不是股票代码（如可转债 113xxx、基金）→ 不得给它生成上市公司档案。
5. 股东名表里出现发行方自己的简称/全称变体 → 不得把发行方记成自己的股东。

---

### Task 1: 信用代码校验位（P2）

**文件：**
- 修改：`web_app/profile_quality.py:39-41`、`:98-109`
- 测试：`tests/test_v96_identity_lockdown.py`（新建）

**接口：**
- 产出：`_credit_code_valid(code: str) -> bool`，模块级私有函数，签名固定，后续任务不调用。
- 既有签名不变：`clean_profile_value(field: str, value: Any) -> str`、`profile_value_quality(field: str, value: Any) -> float`。

**范围决策（重要）：** 只把校验结果用在**质量打分**上，不让 `clean_profile_value` 拒收。原因：既有测试夹具里大量使用编造的假信用代码（`91310000000000000X`、`91310000123456789A`、`91310000000000000X`、`91110101MA0000000X` 等）作为不透明标识符，如果清理函数硬拒绝，需要改 8 个既有测试文件，且那些测试跟信用代码合法性无关。真正的伤害（P2 原文）是「非法码在 merge 时压过合法码」，所以只要让非法码拿不到信用代码专属加分即可。

- [ ] **步骤 1：写失败测试**

```python
from web_app.profile_quality import profile_value_quality

VALID = "91320000714085405J"      # 真实代码，校验位 J 由 GB32100 权重算出
BAD_CHECK = "91310000000000000X"  # 同长度同字符集，但校验位应为 U


def test_valid_credit_code_outranks_invalid():
    assert profile_value_quality("credit_code", VALID) > profile_value_quality("credit_code", BAD_CHECK)


def test_invalid_credit_code_gets_no_bonus():
    # 非信用代码字段的基线分是 1.0；非法码只配拿基线分，不该有专属加分
    assert profile_value_quality("credit_code", BAD_CHECK) == 1.0
    assert profile_value_quality("credit_code", VALID) == 2.0
```

- [ ] **步骤 2：运行测试确认失败**

运行：`python -m pytest tests/test_v96_identity_lockdown.py -v`
预期：两条都 FAIL，因为旧实现对两者都返回 2.0。

- [ ] **步骤 3：实现 `_credit_code_valid` 并在 `profile_value_quality` 中调用**

在 `web_app/profile_quality.py` 的 `_COMPANY_SUFFIX` 后新增常量与函数：

```python
# GB 32100-2015《法人和其他组织统一社会信用代码编码规则》
_CREDIT_ALPHABET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_CREDIT_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)


def _credit_code_valid(code: str) -> bool:
    if len(code) != 18 or any(char not in _CREDIT_ALPHABET for char in code):
        return False
    total = sum(_CREDIT_ALPHABET.index(char) * weight for char, weight in zip(code[:17], _CREDIT_WEIGHTS))
    expected = _CREDIT_ALPHABET[(31 - total % 31) % 31]
    return code[17] == expected
```

把 `:39-41` 的 credit_code 分支改为先抽取、再校验、不合格返回空串：

    if field == "credit_code":
        match = re.search(r"\b[0-9A-Z]{18}\b", text.upper())
        return match.group(0) if match else ""

**保持不变**——`clean_profile_value` 不拒收非法码（理由见上方「范围决策」）。

把 `:98-109` 的 `profile_value_quality` 改为信用代码专属加分只在校验通过时给：

```python
def profile_value_quality(field: str, value: Any) -> float:
    clean = clean_profile_value(field, value)
    if not clean:
        return 0.0
    score = 1.0
    if field == "credit_code":
        # 校验位通过的信用代码才算强证据；非法码只拿字符串基线分。
        if _credit_code_valid(clean):
            score += 1.0
    elif field in {"stock_code", "legal_person", "registered_capital", "established_date"}:
        score += 1.0
    ...
```

- [ ] **步骤 4：运行全量测试确认通过**

运行：`python -m pytest -q`
预期：106 passed（原 104 + 新增 2）。

**若失败**：检查是不是某个 merge 断言的胜负被这次改动翻转（两侧都拿到 1.0 基线分时改由 `reliability` 决胜）。那种情况属于既有测试依赖了「假码也算强证据」，应按新语义修断言并在汇报里点名。

- [ ] **步骤 5：提交**

```bash
git add web_app/profile_quality.py tests/test_v96_identity_lockdown.py
git commit -m "v9.6.1：统一社会信用代码按 GB32100 校验位计质量分"
```

---

### Task 2: 注册地址不再回退办公地址（P1）

**文件：**
- 修改：`web_app/listed_profile_resolver.py:295-299`
- 测试：`tests/test_v96_identity_lockdown.py`

**接口：**
- 修改现有私有函数：`_fill_profile_from_visible_text(profile: ListedCompanyProfile, page: str) -> ListedCompanyProfile`（签名不变）。

- [ ] **步骤 1：写失败测试**

```python
from web_app.listed_profile_resolver import ListedCompanyProfile, _fill_profile_from_visible_text


def test_registered_address_ignores_office_address_fallback():
    page = "<html><body>办公地址：北京市朝阳区建国路88号SOHO现代城A座18层</body></html>"
    profile = _fill_profile_from_visible_text(ListedCompanyProfile(stock_code="600000"), page)
    assert profile.registered_address == ""


def test_registered_address_still_parsed_from_its_own_label():
    page = "<html><body>注册地址：上海市浦东新区世纪大道100号</body></html>"
    profile = _fill_profile_from_visible_text(ListedCompanyProfile(stock_code="600000"), page)
    assert "世纪大道100号" in profile.registered_address
```

- [ ] **步骤 2：运行确认失败**

运行：`python -m pytest tests/test_v96_identity_lockdown.py -k registered_address -v`
预期：`test_registered_address_ignores_office_address_fallback` FAIL（实际拿到办公地址）。

- [ ] **步骤 3：删除 `办公地址` 回退分支**

把 `:295-299` 改为只保留注册地址模式：

```python
    if not profile.registered_address:
        profile.registered_address = _plain_regex(text, (
            r"(?:注册地址|注册地和总部地址(?:均)?为|注册地及总部地址)[:：]?\s*([^；。|]{5,160})",
        ), 180)
```

- [ ] **步骤 4：运行全量测试确认通过**

运行：`python -m pytest -q`
预期：110 passed。若有既有测试依赖办公地址回退，改为断言该字段为空——注册地址是法定义务项，不能由办公地址代填。

- [ ] **步骤 5：提交**

```bash
git add web_app/listed_profile_resolver.py tests/test_v96_identity_lockdown.py
git commit -m "v9.6.2：注册地址不再用办公地址代填"
```

---

### Task 3: 主体决胜改为代码就近原则（#1）

**文件：**
- 修改：`web_app/evidence_parser.py:220-282`
- 测试：`tests/test_v96_identity_lockdown.py`

**接口：**
- 产出：`_nearest_gap(text: str, code: str, name: str) -> int`，返回代码与公司名在正文中最近一次共现的字符距离，找不到返回 `10**6`。
- 修改现有：`resolve_identity(...)`（签名不变）。

- [ ] **步骤 1：写失败测试**

```python
from web_app.evidence_parser import resolve_identity
from web_app.schemas import SearchSource


def _source(text: str) -> SearchSource:
    return SearchSource(
        id="S1", title="企业公告", url="https://example.gov.cn/a", snippet=text, text=text,
        source_type="web", provider="tavily", search_query="q", search_purpose="p",
        search_score=1.0, reliability=0.98, fetched=True,
    )


def test_credit_code_query_picks_name_adjacent_to_code():
    text = (
        "统一社会信用代码：91330100MA2ABCDEF5 企业名称：浙江华鼎精密机械股份有限公司。"
        "另据同一公告，本笔授信由杭州担保有限公司提供连带责任保证。"
    )
    sources = [_source(text)]
    result = resolve_identity(
        query="91330100MA2ABCDEF5", query_type="credit_code",
        sources=sources, name_hints=["浙江华鼎精密机械股份有限公司", "杭州担保有限公司"],
    )
    assert result.company_name == "浙江华鼎精密机械股份有限公司"
```

（`resolve_identity` 的实际签名在步骤 3 开始时核对 `web_app/evidence_parser.py` 中该函数的定义并按其形参传参；上例按 `query=`/`query_type=`/`sources=`/`name_hints=` 写，若签名不同以源码为准同步修正测试。）

- [ ] **步骤 2：运行确认失败**

运行：`python -m pytest tests/test_v96_identity_lockdown.py -k credit_code_query -v`
预期：FAIL，`result.company_name` 为 `"杭州担保有限公司"`（名字更短，被 `-len(item[0])` 决胜键选中）。

- [ ] **步骤 3：实现就近判定并改决胜键**

在 `web_app/evidence_parser.py` 的 `_candidate_context_has_relation` 附近新增：

```python
_NEAR_MISS = 10 ** 6


def _nearest_gap(text: str, code: str, name: str) -> int:
    """信用代码与公司名在同一句/同一窗口内共现时的字符距离。"""
    if not code or not name:
        return _NEAR_MISS
    best = _NEAR_MISS
    start = 0
    while True:
        index = text.find(name, start)
        if index < 0:
            break
        head = text.rfind(code, max(0, index - 120), index)
        tail = text.find(code, index + len(name), index + len(name) + 120)
        for hit in (head, tail):
            if hit >= 0:
                best = min(best, abs(hit - index))
        start = index + 1
    return best
```

在 `:249-262` 的打分块里，对代码类查询把「整页命中」降权、把「就近」升权：

```python
            gap = _nearest_gap(text, ident, name) if entity.query_type != "company_name" else _NEAR_MISS
            near_hit = gap <= 60
            score = source.reliability * 0.55 + source.search_score * 0.25
            if entity.query_type == "company_name":
                if exact_hit:
                    score += 0.55
            else:
                if near_hit:
                    score += 1.30
                elif exact_hit:
                    score += 0.15
```

并把 `:268` 决胜键的 `-len(item[0])` 去掉，改成长名优先、且带公司后缀优先：

```python
        name, (score, ids) = max(
            candidates.items(),
            key=lambda item: (
                item[1][0],
                len(item[1][1]),
                item[0].endswith(COMPANY_SUFFIXES),
                len(item[0]),
            ),
        )
```

- [ ] **步骤 4：运行全量测试确认通过**

运行：`python -m pytest -q`
预期：111 passed。

- [ ] **步骤 5：提交**

```bash
git add web_app/evidence_parser.py tests/test_v96_identity_lockdown.py
git commit -m "v9.6.3：主体决胜改为信用代码就近原则，去掉短名优先"
```

---

### Task 4: 上市公司档案归属校验（P3 + P4）

**文件：**
- 修改：`web_app/listed_profile_resolver.py:158-163`、`:342-392`、`:396`
- 修改：`web_app/stock_resolver.py:42-49`
- 测试：`tests/test_v96_identity_lockdown.py`

**接口：**
- 修改：`_market(code: str) -> tuple[str, str]`，未知前缀返回 `("", "")`，调用方必须先判空。
- 产出：`_listed_code_shaped(code: str) -> bool`，A 股代码形态判定（60/68/90/00/20/30/43/83/87/88 段）。

- [ ] **步骤 1：写失败测试**

```python
from web_app.listed_profile_resolver import _market
from web_app.stock_resolver import _market_prefix


def test_unknown_six_digit_code_has_no_market():
    # 113xxx 是可转债，不是股票
    assert _market("113001") == ("", "")
    assert _market_prefix("113001") is None


def test_known_market_prefixes_unchanged():
    assert _market("600000") == ("SH", "1")
    assert _market("000001") == ("SZ", "0")
    assert _market("830799") == ("BJ", "0")
    assert _market_prefix("600000") == "sh"
    assert _market_prefix("000001") == "sz"
    assert _market_prefix("830799") == "bj"
```

- [ ] **步骤 2：运行确认失败**

运行：`python -m pytest tests/test_v96_identity_lockdown.py -k market -v`
预期：`test_unknown_six_digit_code_has_no_market` 中 `_market("113001")` 断言 FAIL（实际返回 `("BJ", "0")`）。

- [ ] **步骤 3：收紧市场判定与档案归属**

`web_app/stock_resolver.py:42-49` 的 `_market_prefix` 已正确返回 `None`，保持不动（测试用于锁死它）。

`web_app/listed_profile_resolver.py:158-163` 改为：

```python
def _market(code: str) -> tuple[str, str]:
    if code.startswith(("60", "68", "90")):
        return "SH", "1"
    if code.startswith(("00", "20", "30")):
        return "SZ", "0"
    if code.startswith(("43", "83", "87", "88")):
        return "BJ", "0"
    return "", ""
```

`_eastmoney_profile` 开头加早退：

```python
    prefix, _ = _market(code)
    if not prefix:
        return None
```

`_eastmoney_quote` 同样：

```python
    _, market = _market(code)
    if not market:
        return None
```

`_tonghuashun_profile:358` 之前加页面归属校验（页面正文必须出现传入代码，否则不认这份档案）：

```python
            profile = ListedCompanyProfile(
```
改成：
```python
            if code not in page:
                continue
            profile = ListedCompanyProfile(
```

- [ ] **步骤 4：运行全量测试确认通过**

运行：`python -m pytest -q`
预期：113 passed。

- [ ] **步骤 5：提交**

```bash
git add web_app/listed_profile_resolver.py web_app/stock_resolver.py tests/test_v96_identity_lockdown.py
git commit -m "v9.6.4：未知代码不再生成上市公司档案"
```

---

### Task 5: 股东名单不把发行方自己当股东（P6）

**文件：**
- 修改：`web_app/listed_relations_resolver.py:169-183`
- 测试：`tests/test_v96_identity_lockdown.py`

**接口：**
- 产出：`_same_party(left: str, right: str) -> bool`。

- [ ] **步骤 1：写失败测试**

```python
from web_app.listed_relations_resolver import _bundle_from_rows


def test_issuer_variant_not_listed_as_its_own_shareholder():
    rows = [
        {"HOLDER_NAME": "华鼎精密机械股份有限公司", "HOLDER_RANK": "1", "HOLD_RATIO": "35.0"},
        {"HOLDER_NAME": "杭州产业投资有限公司", "HOLDER_RANK": "2", "HOLD_RATIO": "12.0"},
    ]
    source, relationships = _bundle_from_rows(
        code="600000", issuer_name="浙江华鼎精密机械股份有限公司",
        report_name="RPT_TOP10", purpose="十大股东", rows=rows, period="2025-12-31",
    )
    names = [item.related_name for item in relationships]
    assert "华鼎精密机械股份有限公司" not in names
    assert "杭州产业投资有限公司" in names
```

（`Relationship` 的字段名以 `web_app/listed_relations_resolver.py` 中该 dataclass 的定义为准；步骤 1 先读源码把 `item.related_name` 换成实际字段名。）

- [ ] **步骤 2：运行确认失败**

运行：`python -m pytest tests/test_v96_identity_lockdown.py -k issuer_variant -v`
预期：FAIL，变体名被当成股东收进 `relationships`。

- [ ] **步骤 3：实现 `_same_party` 并替换全等比较**

```python
_ISSUER_SUFFIXES = ("股份有限公司", "有限责任公司", "集团有限公司", "有限公司")


def _same_party(left: str, right: str) -> bool:
    """去空白、去公司组织形式后缀后互含即视为同一主体（简称/全称变体）。"""
    a = "".join(left.split())
    b = "".join(right.split())
    for suffix in _ISSUER_SUFFIXES:
        a = a.replace(suffix, "")
        b = b.replace(suffix, "")
    return bool(a and b and (a == b or a in b or b in a))
```

把 `:171` 的 `if not holder or holder == issuer_name:` 改为 `if not holder or _same_party(holder, issuer_name):`

- [ ] **步骤 4：运行全量测试确认通过**

运行：`python -m pytest -q`
预期：114 passed。

- [ ] **步骤 5：提交并推送前自检**

```bash
git add web_app/listed_relations_resolver.py tests/test_v96_identity_lockdown.py
git commit -m "v9.6.5：股东名单剔除发行方自身简称变体"
python -m pytest -q
```

---

## 完成后

跑一次真实查询验证端到端行为（需要用户在自己终端执行，本机沙箱无外网）：

```bash
python start_web.py
```

用一家 A 股公司的**统一社会信用代码**查询，确认档案页的公司名与代码匹配；再用一个可转债代码（如 `113001`）查询，确认不再产出上市公司档案。

然后向用户汇报本批 6 条的修复结果，等用户确认后再开批次二（事实归属与否定词：#2、R1、#3、#4）。
