# 剩余审计项修复计划（阶段五）

> 前置：已完成 v9.6.1–v9.6.9，覆盖审计第 1 条、P1、P2、P3、P4、P6、R1、R2、R3、R5 共 10 项。
> HEAD = `7d73890`，全量测试 132 passed，`app_version = 9.6.9`。
> 规格来源：`docs/audit-phase2.md`（每个条目的"最小修法"就是验收标准）。
> 目标：把剩余 37 项全部修完。

## 分批

| 批次 | 审计条目 | 主题 | 版本 |
|---|---|---|---|
| A | 2、3、4 | 事实归属、否定词、金额量级 | 9.7.0–9.7.2 |
| B | 5、6 | 域名伪造、审计意见判定 | 9.7.3–9.7.4 |
| C | 7、9 | 空通道仍判低风险、删除不删内存 | 9.7.5–9.7.6 |
| D | 8、14、30 | 模型换键静默白卷、异常伪装、布尔静默 | 9.7.7–9.7.9 |
| E | 10、11、12、13 | 鉴权、死接口、烧额度路由、内网 URL | 9.7.10–9.7.13 |
| F | 15、16、17、18、19、20 | 失败不落库、cap 首命中、上年同期、缓释语、建议截断、纯字母名 | 9.7.14–9.7.19 |
| G | R4、R6、R7、R8 | 关系归属、异常吞掉、缓存前校验、报告层测试 | 9.7.20–9.7.23 |
| H | P5、P8 | gather 超时丢结果、主体层测试 | 9.7.24–9.7.25 |
| I | 21、22、23、24、25、26、27、28、29、31、P7 | 减法：死依赖、死接口、死函数、内存与过期、可信度与相关性分离、降级丢范围、失败记成功、测试补齐 | 9.7.26–9.7.36 |

## 每批的执行纪律

1. 先读规格对应条目，确认代码现状仍与审计描述一致（版本号已变，行号会漂移）。
2. 写失败测试（RED），运行确认失败原因与审计一致（不是别的错导致失败）。
3. 最小实现（GREEN），全量 `python -m pytest -q` 必须绿。
4. 更新 `docs/CHANGELOG.md` 与 `web_app/config.py` 版本号。
5. `git commit` + `git push origin main`，一批一次推送。
6. 若某项的"最小修法"与当前代码结构冲突（例如函数已被重构掉），在 CHANGELOG 里写明并跳过该项，不硬凑。

## 批次 A 详细规格

### A1（审计第 2 条）风险摘录必须与目标企业在同一窗口

- 位置：`web_app/evidence_parser.py:423-435`（`_source_is_about_target`）、调用点 `web_app/evidence_parser.py:468`
- 现状：整篇出现目标名一次即视为"关于目标"，随后别家公司的失信记录全部计入。
- 修法：保留 `_source_is_about_target` 作为页面级预筛；在 `explicit_risk_signals` 里对每个命中加逐条归属校验 `_match_is_about_target`——标题含别名（≥2 字），或 `match.start()-60 ~ match.end()+60` 窗口内含别名（≥4 字）。`source_type` 以 `structured` 开头的来源跳过该校验（结构化数据已归属）。
- 验收：目标=河南华英，页面标题=河北某某置业诉讼公告、正文提一句"河南华英…（仅作为关联方备查）"→ 不再产出任何 signal。

### A2（审计第 3 条）否定只在同一分句、关键词之前生效

- 位置：`web_app/evidence_parser.py:444-452`（`_risk_match_is_negated`）、`web_app/risk_engine.py:130-142`（`_keyword_is_negated`）、`web_app/risk_engine.py:105-107`（`NEGATION_WORDS`）
- 现状：匹配词前后各 18/16 字内扫否定词，跨逗号生效；"无重大影响"里的"无重大"被当成否认事实存在。
- 修法（两处同一套）：
  - `NEGATION_WORDS` 收敛为否认"事实存在"的词：`不存在 / 未发生 / 未出现 / 未被列入 / 未被纳入 / 未被 / 不涉及 / 未涉及 / 并无 / 没有`。
  - 新增 `_INLINE_DENIALS = ("无重大", "无相关", "无任何", "无")`，只在**紧贴关键词之前**（分句前缀以它结尾）才算否定，且**只看关键词之前**，不看之后。
  - 分句前缀用 `[，。；;、\n]` 切分后取关键词所在分句。
- 验收：
  - "…被列为失信被执行人，该事项对公司经营无重大影响。" → 仍有 signal。
  - "公司无重大诉讼，系失信被执行人。" → 失信 signal 在，诉讼 signal 无。
  - "公司未被列入失信被执行人名单" → 无 signal。
  - `risk_engine`：`title="公司涉及诉讼5000万元，对公司无重大影响"` → 事件分不再为 0。

### A3（审计第 4 条）金额单位不能再丢

- 位置：`web_app/deepseek_client.py:114-126`（`_as_float`）、`web_app/deepseek_client.py:207-209`、`web_app/deepseek_client.py:229-230`（两处 relationship / judicial_event 解析）、`web_app/risk_engine.py:262-273`（`_amount_to_yuan`）、`web_app/risk_engine.py:453-466`（`_extract_amount_from_text`）
- 现状：`_as_float("1.2亿元")` = 1.2，单位丢失；`_amount_to_yuan` 先判"亿"再判"万"，"万亿元"少 1e4 倍、"千万元"少 1e3 倍。
- 修法：
  - `deepseek_client` 新增 `_amount_parts(value) -> (number, unit)`：从数字**之后**的文本识别 `万亿|千万|百万|亿元|亿|万元|万|千元|千`；两处解析改为 `amount, unit = _amount_parts(...)`，`amount_unit` 取 `detected or 显式字段`。
  - `risk_engine` 新增 `_amount_multiplier(unit)`，表按"万亿 > 千万 > 百万 > 亿 > 万 > 千"顺序匹配；`_amount_to_yuan` 与 `_extract_amount_from_text` 都改走它。
- 验收：`_amount_parts("1.2亿元")` → `(1.2, "亿元")`；`_amount_parts("3,000万元")` → `(3000.0, "万元")`；`_amount_multiplier("万亿元")`=1e12、`("千万元")`=1e7、`("亿元")`=1e8、`("万元")`=1e4；`_amount_to_yuan(1.2, "亿元")` = 120000000.0。
