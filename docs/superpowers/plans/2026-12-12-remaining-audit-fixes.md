# 剩余审计项修复计划

> 目标：把 `docs/audit-phase2.md` 里所有**必须修 / 应该修 / R 系列 / P 系列**条目全部关闭。
> 方法：每批先写失败测试（RED）→ 最小实现（GREEN）→ 全量回归 → 提交推送。

## 进度总览

| 批次 | 版本 | 内容 | 状态 |
|---|---|---|---|
| A | 9.7.0 / 9.7.1 | 审计 1/2/3 + P1/P2/P3/P4/P6 | ✅ 已推送 |
| B | 9.7.3 | 审计 5/6 | ✅ 已推送 |
| C | 9.7.2 | 审计 7/8/9 | ✅ 已推送 |
| D | 9.8.0 | 审计 16/17/18 | ✅ 已推送 |
| E | 9.8.1 | 审计 27 | ✅ 已推送 |
| F | 9.8.2 | 审计 29 + R5 | ✅ 已推送 |
| G | 9.8.3 | 审计 10/30 | ✅ 已推送 |
| H | 9.8.4 | 审计 11/12/13/14/15/19 + R2/R3 | ✅ 已推送 |
| I | 9.9.0 | 审计 22/23/24/25/26/28 + R1/R7 | ✅ 已推送 |
| J1 | 9.9.1 | 审计 20 + R6 | ✅ 已推送 |
| J2 | 9.9.2 | 审计 21（无用依赖） | ⬜ 待做 |
| J3 | 9.9.3 | 报告页 XSS：`renderSources` conflict 未转义 | ⬜ 待做 |
| K1 | 9.9.4 | R4 关系抽取主体归属 | ⬜ 待做 |
| K2 | 9.9.5 | P5 六个 provider 共用一个 gather | ⬜ 待做 |
| K3 | 9.9.6 | P7 标定基准类型判定 | ⬜ 待做 |
| K4 | — | R8/P8/审计 31 核心函数补测试 | ⬜ 待做 |

## J2 · 审计 21：`requirements.txt` 里没人 import 的依赖

- 位置：`requirements.txt`
- 做法：逐个确认仓库内无 import 后删除，跑全量测试确认没炸。

## J3 · 报告页 XSS

- 位置：`frontend/report.js` 的 `renderSources`（conflicts 拼进模板）
- 做法：用已有的 `escapeHTML()` 包住；顺手把其它未转义的插值统一收口。

## K1 · R4：关系抽取只校验 source_id 存在，不校验主体归属

- 位置：`web_app/evidence_parser.py` 关系抽取 / `report_service.py` 图谱组装
- 现象：任意 source_id 存在就放行，与目标无关的公司混进图谱和"关联企业数量"
- 做法：关系对象的两个端点名称必须至少一端命中目标主体（或已在主体集合内），否则丢弃并记 warning。

## K2 · P5：六个 provider 共用一个 gather

- 位置：`web_app/listed_profile_resolver.py`（或 profile 相关 resolver）
- 现象：`asyncio.gather` 默认遇到第一个异常就抛，已返回的 5 份结果全丢
- 做法：改用 `return_exceptions=True`，逐份判断，成功的部分保留。

## K3 · P7：标定基准类型判定用子串正则

- 位置：`web_app/benchmark_calibration.py`
- 现象：`"资产负债率"` 被子串正则记成"欠债"（确实不改分，但是错分类）
- 做法：先精确匹配指标名再回退子串。

## K4 · R8 / P8 / 审计 31：核心函数补测试

- 已有覆盖：`_is_public_url`、`_as_bool`、auth middleware、`_prune_task_records`、`_search_one`、`_mask_key`、`_tavily_error_category`
- 仍缺：`evidence_parser` 的清洗/单位换算对外行为、`listed_profile_resolver` 的解析路径、`query_utils` 的 `parse_entity_query` 分支
- 做法：各补 3–5 个行为测试，不追求行覆盖率。

## 每批的验收命令

```powershell
$env:PYTHONIOENCODING='utf-8'; python -m pytest -q 2>&1 | Select-Object -Last 3
git push origin main; git rev-parse origin/main; git status -sb | Select-Object -First 1
```
