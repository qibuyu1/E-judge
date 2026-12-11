# 报告与证据一致性修复（R1 / R2 / R3 / R5）实施计划

> 来源：`docs/audit-phase2.md` 第 266–305 行（第二轮审计 R1–R8 中的四条"必须修"）。
> 用户授权：m01364「那就修」。
> 前置：上一批已完成 v9.6.1–v9.6.5（主体锁定 5 个缺陷），HEAD = `4c81349`，全量测试 116 passed。

## 目标

这四条的共同点不是崩溃，而是**报告自己说的话互相矛盾或与证据相反**。修完后应当满足：

1. 发行人自己的失信事实不会被丢掉（R1）
2. 卡片等级不会被"证据不足"这个非等级值压平（R2）
3. 没有可点证据的高危结论不会进报告（R3）
4. 历史报告的日期与 report_id 不会被缓存命中改写（R5）

## 非目标

- R4（关系抽取主体归属）、R6（异常被吞）、R7（配置检查早于缓存）、R8（核心函数补测）不在本批。R8 的范围已被本批的 4 组新测试部分覆盖。
- 不改前端视觉与交互。R2 采用"不下压"方案，前端 `state.decisionFilter` 取首个可用等级的逻辑保持原样即可正确。

---

## Task 1（R1）：单一发行人官方公告允许正文用「本公司／公司」自称

**问题**：`web_app/report_service.py:378-383` 要求风险词与 identity 别名出现在同一小句。上市公司公告正文永远写"公司被列为失信被执行人"，`target_aliases` 为空 → 事件被 `web_app/report_service.py:512-513` 直接丢弃 → 报告写"当前公开证据未确认重大异常"。**把目标自己的风险丢了，与第 2 条（把别家的风险算到目标头上）是相反方向的同等严重错误。**

**设计约束（关键）**：不能无条件把"公司"当发行人，否则会重新引入反向 bug。只有同时满足才认：
- 来源是 `official_source(source)`（可靠性 ≥0.88 且命中官方 token 或标题含"公告"）
- 标题含发行人别名
- 标题是公告体（含"公告"或"关于"）
- **标题里没有第二家公司名**（排除"关于对A公司、B公司行政处罚的公告"这类合刊）

在此基础上，正文中未被第三方限定词（该/子/母/参股/控股/关联/下属/分/兄弟/客户/供应）修饰的「本公司」「公司」「上市公司」才算发行人指代。

**文件**：`web_app/report_service.py`（`_risk_evidence_support` 内新增两个嵌套函数 + 改 `target_aliases` 计算）

**测试**（`tests/test_v96_report_evidence.py`）：
- 官方公告标题含发行人全称，正文"公司被列为失信被执行人，案号(2024)苏01执123号" → supported，且 severity 不被压低
- 同一页面写法换成"该公司被列为失信被执行人"（第三方指代）→ 不 supported
- "全资子公司被列为失信被执行人" → 不 supported（子公司 ≠ 发行人）
- 标题同时含两家公司的合刊公告 → 不 supported
- 非官方来源（普通新闻站）用"公司"自称 → 不 supported（回归保护）

## Task 2（R2）：「证据不足」不是等级，不得把卡片压成低风险

**问题**：`web_app/report_service.py:437-449` 用 `"高" in risk_level / "中" in risk_level / else low` 求上限。`"证据不足"` 无论含"高"还是"中"，`maximum` 都落到 `low`，把一条 severity=85、两源互证的行政处罚卡压成"低风险"页签，而顶部同时写"暂缓结论"。

**修法**：三档之外不下压。

```python
maximum = "high" if "高" in risk_level else "medium" if "中" in risk_level else "low" if "低" in risk_level else None
if maximum is None:
    return [dict(card) for card in cards]
```

**测试**：
- `risk_level="证据不足"` + 一张 high 卡 → 保持 high
- `risk_level="高风险"` + high/medium/low 卡 → 全部 ≤ high（不回归）
- `risk_level="低风险"` + high 卡 → 压成 low（不回归）
- `risk_level="中风险"` + high 卡 → 压成 medium（不回归）

## Task 3（R3）：medium/high 决策卡必须至少有一个有效 source_id

**问题**：`web_app/report_service.py:1019-1040` 只把 `source_ids` 过滤到允许集，过滤后为空仍保留卡片。前端因 `sourceIds.length === 0` 不渲染"查看证据"（`frontend/report.js:546`），报告里出现点不出证据的高危结论。同时 `analysis_completed_at` 下游把它复制进 findings/recommendations。

**修法**：`normalized_severity in {"high","medium"} and not source_ids` → `continue`。low 卡保留（低风险提示允许无证据链）。

**测试**：
- high 卡 + `source_ids=["S777"]`（不在本次 sources）→ 被丢弃
- medium 卡 + 空 source_ids → 被丢弃
- low 卡 + 空 source_ids → 保留
- high 卡 + 有效 source_id → 保留，且 source_ids 去重
- 全部卡被丢弃时调用方回落到 `_build_decision_cards`（已有逻辑，用返回值空列表断言）

## Task 4（R5）：缓存命中不改 `analysis_completed_at`、不重复 archive

**问题**：`web_app/report_service.py:1062-1063` 命中缓存时把 `analysis_completed_at` 改成当前时间，`report_id` 仍是旧的（`web_app/report_service.py:1496` 只在真实生成时产生）。`web_app/task_manager.py:53` 随后 `research_cache.archive(report)` 走 `ON CONFLICT(report_id) DO UPDATE`，把 `created_at`（取自 `analysis_completed_at`，见 `web_app/cache.py:151`）刷成今天 → 历史记录被当成新报告覆盖，"哪一天用哪一版标准得出的结论"不可追溯。

**修法**（两处，缺一不可）：
1. `web_app/report_service.py:1062-1063`：只设 `cache_hit=True` 与 `cache_hit_at`，**不动** `analysis_completed_at`
2. `web_app/task_manager.py:53`：`if not (report.get("summary") or {}).get("cache_hit"): research_cache.archive(report)`

**测试**（用临时 SQLite 库走真实 `ResearchCache` 写入/命中/归档）：
- 写入一份 `analysis_completed_at="2026/08/01 10:00:00"` 的报告并 archive → `created_at` 保留 8/1
- 模拟缓存命中后再 archive 一次 → `created_at` 仍为 8/1，`report_id` 不变
- 命中时 summary 里出现 `cache_hit_at`，且 `analysis_completed_at` 原值不变

## 交付顺序

1. 先写 `tests/test_v96_report_evidence.py`（全部用例，RED）
2. 依次实现 Task 1–4，每完成一条删掉其 `xfail`/确认转 GREEN
3. 全量 `python -m pytest -q` 必须回到 0 failed
4. `config.py` 版本 9.6.5 → 9.6.9（四条各一小版本，最后一次提交统一提版本）
5. 更新 `docs/CHANGELOG.md` 与 `README.md` 版本号
6. git 提交并 push

## 验证

- `python -m pytest -q -p no:warnings` 全绿
- `python -c "from web_app.main import app"` 可导入
- git push 后 `git log --oneline origin/main -1` 确认远端
