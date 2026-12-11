# 剩余审计项修复计划

> 目标：把 `docs/audit-phase2.md` 里所有**必须修 / 应该修 / R 系列 / P 系列**条目全部关闭。
> 方法：每批先写失败测试（RED）→ 最小实现（GREEN）→ 全量回归 → 提交推送。
> 本表以 `git log` 与代码实测为准，不凭记忆填写。

## 已关闭（按 commit 核对）

| 版本 | commit | 关闭的条目 |
|---|---|---|
| 9.6.1 | 012df6c | 审计 1（信用代码 GB32100 校验位） |
| 9.6.2 | 52c426e | 注册地址不再用办公地址代填 |
| 9.6.3 | 7f04f21 | 主体平局按贴码距离决胜（P1） |
| 9.6.4 | 4a969c2 | P3 交易所前缀、P4 10jqka 档案归属 |
| 9.6.5 | 4c81349 | P6 发行人自有账户不算关联股东 |
| 9.6.9 | 7d73890 | R1 自称识别、R2 非三档不压档、R3 证据卡去空源、R5 缓存命中不改原报告 |
| 9.7.0 | e639b55 | 审计 2（证据归属）、3（否定语气）、4（金额单位） |
| 9.7.1 | 0a3a1d4 | 审计 5（域标签边界）、6（非标审计意见） |
| 9.7.2 | 8af02ac | 审计 7（空证据不出分）、8（模型换键名报错）、9（删除即真删） |
| 9.8.0 | 9e4df4f | 审计 16、17、18、19 |
| 9.8.1 | a66a95a | 审计 11（删 /api/analyze）、12（debug 接口上开关）、13（URL 闸门）、20（拉丁企业名） |
| 9.8.2 | 44c5527 | 审计 14（异常不外泄）、15（失败也落库） |
| 9.8.3 | d9e18a5 | 审计 10（共享令牌鉴权）、30（布尔配置拼错报错） |
| 9.8.4 | cbee43d | 审计 21（死依赖）、`.edge.id` 转义、版本号漂移 |

## 待办（16 项）

| 条目 | 主题 | 所属文件 |
|---|---|---|
| 26 | `credit_budget` 全流程失效，真实消耗是声称值 3–8 倍 | `search_service.py` |
| 28 | Tavily 400 降级重试静默丢检索范围、多记 credit | `search_service.py` |
| 29 | 部分检索失败被记成"全部成功" | `search_service.py` |
| 27 | `filter_relevant_sources` 用相关性覆盖域名可信度 | `search_service.py` |
| 22 | `task_manager` 两个字典只增不减；`create_task` 返回值无人保存 | `task_manager.py` |
| 23 | `purge_expired()` 写好但全仓库没人调用 | `cache.py` / `main.py` |
| 24 | `report_history` 无上限，`list_history` 先 LIMIT 后过滤 | `cache.py` |
| 25 | `cache_schema_version` 一改动，历史报告 404 但数据永久留库 | `cache.py` |
| 31 | 安全与计费核心函数零测试 | `tests/` |
| R4 | 关系抽取只校验 source_id 存在，不校验主体归属 | `evidence_parser.py` / `report_service.py` |
| R6 | 主体核验的任意异常被吞成"未通过格式校验" | `listed_profile_resolver.py` |
| R7 | 外部服务配置检查放在缓存查询之前 | `report_service.py` |
| R8 | 核心校验函数零测试 | `tests/` |
| P5 | 六个 provider 共用一个 gather，一个超时全丢 | 画像 resolver |
| P7 | 标定基准类型判定用子串正则 | `benchmark_calibration.py` |
| P8 | 5 个文件的核心解析路径基本没有行为测试 | `tests/` |

## 每批的验收命令

```powershell
$env:PYTHONIOENCODING='utf-8'; python -m pytest -q 2>&1 | Select-Object -Last 3
git push origin main; git rev-parse origin/main
```

## 环境教训（务必遵守）

1. **禁止** PowerShell `Get-Content -Raw` + `[System.IO.File]::WriteAllText` 批量改中文文件 —— 会写坏 UTF-8，变乱码。用 python `read_bytes()/decode/encode/write_bytes`。
2. `Invoke-WebRequest` 必须带 `-UseBasicParsing`。
3. 启动服务用 `python start_web.py` 后台 job；`run_all.py` 拉不起来。
4. pytest 的 "N passed" 汇总行常被吞，以 `[exit code: N]` 或 `$LASTEXITCODE` 判定。
