# 链网E判 后端审计报告（阶段二）

审计日期：2026-12-12
审计基线：commit `b5da559`，版本 9.5.8，`cache_schema_version=45`
审计范围：`web_app/` 全部 17 个模块（约 7000 行）；`pipeline/`（旧版离线流水线）不在范围内
审计方法：静态通读 + 对纯函数构造真实输入实测复现。**未联网、未启动服务**，因此没有做真实 API 端到端验证

## 修复进展

下表按版本记录本文档各项的处置状态，未列出的条目保持「待修」。

| 版本 | 已修条目 | 一句话说明 |
| --- | --- | --- |
| 9.7.0 | 1、2、3、4 | 信用代码决胜改用名字邻近度；主体归属按公司名分句判断；否定语境按分句拆词；模型金额的单位识别与量纲乘数 |
| 9.7.0 | P1、P2、P3、P4、P6 | 网页兜底抽取按公司名邻近取信用代码；GB 32100 校验位；交易所前缀保留；10jqka 档案与请求代码比对；回购/担保专户排除出十大股东 |
| 9.7.1 | 5、6、R1、R2、R3、R5 | 域名按标签边界匹配；非标审计意见不再判干净；本公司/公司指代还原；证据不足时卡片不再压成低风险；决策卡 source_id 校验；缓存命中不再覆盖历史记录 |
| 9.7.2 | 7、8、9（部分 22） | 空证据不出分；模型换键名报错而非交白卷；删掉 `_reports` 内存副本，删除即真删 |
| 9.8.0 | 16、17、18、19 | 上下文上限取最严而非首命中；上年同期亏损不算当期；缓释语纳入年报事实；分档结论不再被建议截断 |
| 9.8.1 | 11、12、13、20 | 删掉死接口 /api/analyze；/api/search/debug 默认关闭；来源 URL 闸门按真实地址判定；拉丁企业名不再被当成错代码 |
| 9.8.2 | 14、15 | 内部异常只进日志、浏览器看固定中文；失败的调查也落库并在历史与报告页标为未完成 |
| 9.8.3 | 10、30 | 全站可选 token 鉴权（管理类接口强制）；布尔配置认不出就报错，不再静默关掉整条通道 |
| 9.8.4 | 21 | 删掉三个全仓库零 import 的依赖；图谱边 id 补齐转义；版本号不再漂移 |
| 9.8.5 | 26、27、28、29、31 | 删掉从未生效的 `credit_budget`；相关性不再冒充域名权威；400 降级保留检索范围并按 basic 计费；部分检索失败如实记账；安全与计费函数补测试 |
| 9.8.6 | 22、23、24、25 | 过期缓存与任务状态定时回收；历史表按版本在 SQL 里过滤并封顶；schema 版本变化时连历史一起清 |
| 9.9.0 | R4、R6、R7、R8、P5、P7 | 关系图谱过主体归因；核验异常记真实原因；缓存优先于 key 校验；慢源不再拖垮证券主数据；标定正则只收真偿债事件；决策卡与缓存补测试（顺带修掉 `trim_history` 时间戳并列时随机删行） |
| 9.9.1 | P8、48 | 补 `compact_text` / 名称归一 / `_stock_candidates` / 缓存归一 / `parse_entity_query` 的表驱动测试；上市公司查不出统一社会信用代码改用登记记录站点检索 |

## 假设的负载

单实例 uvicorn、单进程、并发用户个位数（银行信贷员内部使用）。SQLite 位于 `runtime/cache/research_cache.db`。
不是高并发互联网服务，所以单请求毫秒级开销不算问题；但"结论算错"和"一次查询白花钱"都是严重问题，因为这份报告要进信贷决策。

## 这个系统怎么跑

用户输入企业名/股票代码/信用代码 → 锁定唯一主体 → Tavily 五主题并行检索 + 定向 Extract → DeepSeek Flash 三通道抽取结构化事实 → Python 确定性打分（`risk_engine.py`）→ DeepSeek Pro 生成决策项。
关键点：**最终风险分和结论完全由 Python 计算，不信任模型**。所以下面第一组 bug 全部落在"Python 拿到的事实是错的/丢的"这一层。

---

# 一、必须修：会让结论算错

> 以下 1–4 条是我本人构造输入实测复现的，不是推测。

## 1. 用统一社会信用代码查询时，主体会锁到同一页面上名字更短的另一家公司

- **位置**：`web_app/evidence_parser.py:268`（决胜键）、`web_app/evidence_parser.py:220-282`
- **现状**：查信用代码时走通用候选分支，同一页里所有公司名都同样拿到 `exact_hit` 的 +0.55 加分（因为加分只看"这一页含不含代码"，不看"这个名字离代码多近"）。最后用 `max(candidates.items(), key=lambda item: (item[1][0], len(item[1][1]), -len(item[0])))` 挑赢家——第三个键 `-len(item[0])` 表示**名字越短越优先**。
- **实测复现**：查询 `91110108551385082Q`，页面正文为"统一社会信用代码：91110108551385082Q。保证人：神州长城有限公司为中信国安集团有限公司的融资提供连带责任保证。"
  → 解析出主体 `'神州长城有限公司'`，`verified=True`，`credit_code='91110108551385082Q'`。
  正确主体应是 `中信国安集团有限公司`（10 字），实际取了担保人 `神州长城有限公司`（8 字），并且**把正确的信用代码盖到了错误的名字上**，`verified` 还是 True。
- **为什么必须修**：这是整条流水线的第一环。主体错位后，画像、关联方、风险信号、决策项全部挂到另一家公司名下，而报告看起来完全正常、还盖了"已核验"。给银行看错主体的尽调报告，比不给报告更危险。
- **最小修法**：`credit_code`/`stock_code` 查询下，要求候选公司名与查询代码在**同一句或同一 40 字符窗口内共现**才计分；去掉 `-len(item[0])` 这个按长度决胜的键。

## 2. 只要页面里提到目标公司名一次，页面上别家公司的失信/诉讼就全部记到目标公司头上

- **位置**：`web_app/evidence_parser.py:392-404`（`_source_is_about_target`）、调用点 `web_app/evidence_parser.py:437`
- **现状**：判断"这条来源是否关于目标企业"的唯一条件是：目标名或别名在**整篇文档任意位置**出现过一次（≥4 字出现在正文、≥2 字出现在标题即算命中）。
- **实测复现**：目标 = 河南华英农业发展股份有限公司；来源标题 = "河北某某置业有限公司重大诉讼公告"，正文 = "河北某某置业有限公司被列为失信被执行人，执行标的1.2亿元。本行客户名单中提及河南华英农业发展股份有限公司（仅作为关联方备查）。"
  → 产出信号 `[('司法执行','被列为失信被执行人',98), ('司法执行','被执行风险',88), ('司法监管','重大诉讼仲裁',84)]`，来源标记 `SRC-2`。
  这 98/88/84 分的事实属于河北某某置业，是**别人家的失信记录**。
- **为什么必须修**：这是把干净企业判成高风险的最直接通道（误报），也是最危险的方向——一份涉诉公告里带一句"担保人为XX公司"就足以让 XX 公司背上 98 分的失信。
- **最小修法**：要求命中风险的摘录窗口（如匹配位置 ±60 字符）内出现目标名，或只认标题命中。

## 3. 一句"对公司无重大影响"就把"被列为失信被执行人"整条证据删掉

- **位置**：`web_app/evidence_parser.py:413-421`（`_risk_match_is_negated`）、`web_app/risk_engine.py:105-142`（`_keyword_is_negated`）
- **现状**：`evidence_parser` 在匹配词**前后各 18 字符**窗口里扫否定词，而否定词表里包含 `"无相关"`、`"无重大"`——这两个词修饰的是"影响程度"，不是否认"事实存在"。`risk_engine` 里同样的问题：在风险关键词前 16 字、后 14 字内扫 `无/未/不/没有`，且跨逗号生效。
- **实测复现**（`evidence_parser` 层）：
  | 输入 | 产出信号 |
  |---|---|
  | "河南华英…被列为失信被执行人。" | 2 条（失信 58 分、被执行 58 分） |
  | "河南华英…被列为失信被执行人，该事项对公司经营无重大影响。" | **[] 空** |
  | "公司被列为失信被执行人，该事项对公司经营无重大影响。" | **[] 空** |
  | "公司无重大诉讼，系失信被执行人。" | **[] 空** |
- **实测复现**（`risk_engine` 层，审计员实测）：
  - `JudicialEvent(event_type="法院公告", title="公司涉及诉讼5000万元，对公司无重大影响", severity=85, amount=5000, amount_unit="万元")` → 事件分 0.0、**低风险**；把后半句删掉 → 事件分 49.25、43.8 **中风险**。
  - "报告期内公司无重大违规，受到行政处罚" → 0.0 低风险。
- **为什么必须修**：这是"把高风险洗成低风险"的通道，方向正好相反于第 2 条。真实公告里"无重大影响"是标配措辞，几乎每一条失信公告后面都会跟一句。
- **最小修法**：① 否定词只扫匹配词**之前**的窗口，不扫之后；② 从否定词表里删掉 `"无重大"`、`"无相关"`，只保留否认"事实存在本身"的词（"未被列入"、"不存在"、"已解除"）；③ 先按 `，。；、` 切分句，否定只在同一分句内、关键词之前生效。

## 4. 模型返回的金额单位被丢掉：`1.2亿元` 读成 `1.2`

- **位置**：`web_app/deepseek_client.py:114-126`（`_as_float`）、`web_app/risk_engine.py:262-273`（`_amount_to_yuan`）
- **现状**：`_as_float` 用 `re.search(r"-?\d+(?:\.\d+)?", text)` 只取第一个数字，`amount_unit` 只从独立字段读，从不回填。`_amount_to_yuan` 则先判 `"亿" in unit` 再判 `"万" in unit`，所以 `"万亿元"` 命中"亿"（×1e8，少 10000 倍），`"千万元"` 命中"万"（少 1000 倍）。
- **实测复现**：`_as_float('1.2亿元') -> 1.2`、`_as_float('3,000万元') -> 3000.0`、`_as_float('2.5 亿') -> 2.5`
  → 1.2 亿的关联交易金额变成 1.2 元，量级差 8 个数量级。
- **为什么必须修**：关联交易欺诈的第一判据就是金额占比。金额错了 8 个数量级，所有按金额门限的规则（≥5 亿诉讼、≥1 亿被执行）全部失效。
- **最小修法**：`_as_float` 用 `(亿|万|千)` 识别单位并乘系数，把识别到的单位写回 `amount_unit`；`_amount_to_yuan` 删掉自己那套映射，统一走 `_extract_amount_from_text` 里"万亿 > 亿 > 万 > 千、最长单位先匹配"的表。

## 5. 仿冒域名能冒充政府/交易所来源，拿到最高可信度 0.98

- **位置**：`web_app/search_service.py:148-160`（`_reliability`）、权重表 `web_app/search_service.py:28-52`
- **现状**：`_reliability` 对主机名做 `if fragment in hostname`——**子串匹配**，不校验域标签边界。
- **实测复现**（审计员实测）：
  | URL | 拿到可信度 |
  |---|---|
  | `https://www.gov.cn.evil.com/x` | **0.98** |
  | `https://fakesse.com.cn/` | **0.98**（`sse.com.cn` 是子串） |
  | `https://notqcc.com/firm/1` | **0.78** |
  | `https://cninfo.com.cn.attacker.io/x` | **0.98** |

  影响链已实测：同一标题摘要下，`gov.cn.evil.com` 得 22 分、`fakesse.com.cn` 得 22 分并被 `filter_relevant_sources` 保留为 `reliability=0.98`；对股票代码 600282，`https://fake-cninfo.com.cn.evil.com/a` 因 `_reliability>=0.9` 绕过了证券代码惩罚得 10 分，而真站 `data.eastmoney.com` 同文本 0 分。
- **为什么必须修**：可信度权重是这套系统区分"官方证据"和"小道消息"的唯一手段。任何能被仿冒的权重等于没有权重，而且危害方向是"假官方页被当成官方证据送进 LLM 和评分"。
- **最小修法**：改成按域标签匹配——`host == frag or host.endswith("." + frag)`，`frag` 去掉前导点。

## 6. "非标准无保留意见"被判定为干净审计 → 0 分低风险；改成"保留意见"反而 42.6 中风险

- **位置**：`web_app/risk_engine.py:1074-1075`（clean_audit）、`web_app/risk_engine.py:592-597`、`web_app/risk_engine.py:1312-1316`（healthy_bundle）
- **现状**：`clean_audit` 用子串 `"标准无保留意见" in value` 判干净审计——而 `"非标准无保留意见"` 里正好包含这个子串。同时 `_keyword_is_negated` 又把"无保留意见"里的"无"当成"保留意见"的否定，导致 75 分的审计压力 observation 根本没被生成。
- **实测复现**（审计员实测）：`AnnualFact(metric="审计意见", value="非标准无保留意见")` + 一条正利润 + 一条正现金流 → 财务分 0.0、总分 0.0 **低风险**、`healthy_financial_bundle=True`；把 value 换成措辞更轻的 `"保留意见"` → 42.6 **中风险**。
- **为什么必须修**：审计意见是财务造假最前置的信号，"非标意见"被判成"干净"属于方向性错误，而且两份口径轻重颠倒。
- **最小修法**：`clean_audit` 改成 `"标准无保留意见" in value and not any(k in value for k in ("非标准","保留","无法表示","否定"))`；否定判断先剥掉整词"无保留意见"再找"保留意见"。

## 7. 司法和财务两个关键通道全空时，结论仍然是"低风险 0 分 + 可进入常规授信"

- **位置**：`web_app/risk_engine.py:709-737`（`_completeness`）、`web_app/risk_engine.py:1377`（scorable）、`web_app/risk_engine.py:978-984`
- **现状**：`scorable = identity_verified and (completeness >= 0.30 or risk_floor >= 52)`。而只要 9 个工商画像字段填满就有 0.42 的完整度——0.30 的门槛在"一条司法信息、一条财务数据都没有"时也能通过。
- **实测复现**（审计员实测）：profile 9 字段齐全 + `identity_verified=True` + `missing_fields=["司法涉诉信息","财务数据"]` + 0 事件/0 关系/0 财报 → completeness 0.42、score 0.0、**"低风险"**、confidence 61.3%、stance "常规审查"、headline "低风险：可进入常规授信或合作流程"。
- **为什么必须修**：信贷员看的是 headline 和 stance，不会去数缺了哪两个通道。"什么都没查到"被渲染成"低风险可授信"，是本系统最不可接受的失败模式。
- **最小修法**：门槛提到 `completeness >= 0.55`，或要求"至少一条风险通道有命中"（`judicial_score > 0` 或 `annual_facts` 非空），否则 `risk_score=None`，走"证据不足/待核验"档。

## 8. 模型换个键名就静默交白卷：整条风险通道的事实丢掉，流程还认为成功

- **位置**：`web_app/deepseek_client.py:318-325`（`_normalize_payload`）、`web_app/deepseek_client.py:291-315`（`_normalize_decision_payload`）
- **现状**：`_extract_json_object` 只要取到一个 JSON 对象就放行；`_normalize_*_payload` 对缺失/改名的键一律按空处理，而 Pydantic 模型所有字段都有默认值 → 校验通过、无异常、无 repair、无重试。
- **触发**（审计员实测）：模型返回 `{"风险信号":[{"category":"司法执行","title":"失信被执行人","severity":98}]}` → `risk_signals` 长度 **0**。`{"extraction":{...}}` 同样是 0。`DecisionAnalysis` 返回 `{"决策卡片":[...]}` → `cards=0`、`overall_view=''`。
- **为什么必须修**：模型偶尔改用中文键或包一层外层是现实存在的。现在的行为是"静默降级成没有风险"，而且 `usage` 照记、钱照花。我复核时确认了机制（所有字段带默认值 → 空对象也能通过校验），但我自己的复现脚本用错了入口，这一条的运行时结论采信审计员的实测。
- **最小修法**：归一化后如果期望的顶层键与 payload 零交集（或解析出 0 条而原文显然有内容），就抛 `DeepSeekResponseError`，让已有的 repair/重试逻辑真正生效。

## 9. 删除/清空缓存后报告还能查到：内存副本没有被删

- **位置**：`web_app/main.py:276-283`（DELETE 接口）、`web_app/cache.py:208-223`（`delete_history`/`clear`）、`web_app/task_manager.py:86-92`（`get_report` 先查内存）
- **现状**：`DELETE /api/history/{id}` 只删 SQLite 一行，`DELETE /api/cache` 只清两张表；而 `/api/reports/{id}` 走 `task_manager.get_report`，**先查 `self._reports` 内存字典，命中就直接返回**。
- **触发**：`DELETE /api/history/<id>` 返回 `{"deleted": true}`，紧接着 `GET /api/reports/<id>` 仍返回 200 和完整报告；`DELETE /api/cache` 返回 `cleared: 51` 之后同样能取到内存里的旧报告。
- **为什么必须修**：银行场景下"已删除"是个合规承诺，现在是假的。另外任何能访问端口的人都能销毁别人的审计历史。
- **最小修法**：把 `task_manager._reports` 整个删掉，报告只从 SQLite 读（`research_cache.get_report` 实测 1.24 ms，够快）。这也顺手解决第 20 条的内存泄漏。

---

# 二、应该修：安全、成本、健壮性

## 10. 全站没有任何鉴权，历史查询接口把客户名单和完整报告公开

- **位置**：`web_app/main.py:262-273`、`web_app/main.py:163-168`
- **现状**：`/api/history` 直接返回最近 30 家企业的名称、统一社会信用代码、股票代码、风险分和 `report_id`；`/api/history/{id}` 与 `/api/reports/{id}` 无需任何凭据就返回含法人、涉诉、来源全文的完整报告。整个 `web_app` 没有 `Depends`、没有 header 校验、没有 IP 限制。
- **触发**：默认监听 `127.0.0.1`（`web_app/config.py:69`），但为了多人使用把 `APP_HOST` 改成 `0.0.0.0` 之后，内网任意主机 `GET /api/history` 就能拿到 30 家企业的信用代码和风险分，再逐个 `/api/reports/<id>` 拿完整报告。
- **最小修法**：给 `/api/*` 加统一鉴权依赖（共享 token 即可），或至少加内网 IP 白名单；历史按用户/会话隔离。

## 11. `/api/analyze` 绕过全系统唯一的并发闸门，而前端根本没在用这个接口

- **位置**：`web_app/main.py:171-180`；对照 `web_app/main.py:144-152` + `web_app/task_manager.py:23,34`
- **现状**：正式入口 `/api/research` 走 `TaskManager` 的 6 并发 semaphore；`/api/analyze` 直接 `await research_company(...)`，不过 semaphore、不去重、不限流。已确认前端只用 `/api/research`（`frontend/query.js:162`、`frontend/query.js:169`），README 也没提 `/api/analyze`——它是死接口。
- **触发**：同一 query 并发两次 POST `/api/analyze` → 两份完整 Tavily 五主题检索 + DeepSeek 抽取并行跑，费用和耗时 ×2；开 20 个并发就是 20 份。
- **最小修法**：**直接删掉 `/api/analyze` 这 10 行**。没有调用方，删掉同时解决限流、限费和 422 伪装三个问题（见第 14 条）。

## 12. `GET /api/search/debug` 每请求烧 1 个 Tavily credit，可被一个 `<img>` 标签打穿

- **位置**：`web_app/main.py:183-211`（docstring 自己写明消耗 1 credit）、`web_app/config.py:105-109`
- **现状**：调用即真实请求 Tavily，只校验 q 长度 2–120，无鉴权、无限流。config 注释明确说明本地不设 credit 上限，"只有 Tavily 账户真实额度能停下请求"。
- **触发**：内网任意页面放一个 `<img src="http://host:8000/api/search/debug?q=xx">`，每次刷新烧 1 credit（GET 无自定义头属简单请求，CORS 只拦读取不拦发送）。额度耗尽后所有正式查询在 `/api/research` 返回 503，整套系统当天不可用。
- **最小修法**：生产环境删掉该路由（它是开发诊断工具），或加鉴权 + 每分钟个位数限流。

## 13. `_is_public_url` 是字符串前缀黑名单，14 种内网写法全部放行

- **位置**：`web_app/search_service.py:131-145`、唯一调用点 `web_app/search_service.py:722`
- **现状**：只拦 `localhost`、`127.`、`10.`、`192.168.`、`169.254.`、`172.16.`–`172.19.`、`172.2` 这些**字面前缀**，没做 IP 解析归一。
- **实测放行**（返回 True）：`http://2130706433/`、`http://0x7f000001/`、`http://0177.0.0.1/`、`http://[::1]/`、`http://[fd00::1]/`、`http://[fe80::1]/`、`http://localhost./`、`http://foo.localhost/`、`http://0.0.0.0/`、`http://172.30.0.1/`、`http://172.31.255.255/`、`http://metadata.google.internal/`
- **当前实际危害有限**：本文件内没有对 `source.url` 做本地 `client.get`，所以不是本机 SSRF；这些 URL 会被送进 Tavily Extract 并展示。它是唯一的来源 URL 闸门，值得修但不紧急。
- **最小修法**：`ipaddress.ip_address()` 解析主机名（十进制/十六进制/八进制形式直接拒），按 `is_private/is_loopback/is_link_local/is_reserved` 判，另加 `hostname == "localhost" or hostname.endswith(".localhost")`。

## 14. 内部异常一律伪装成 HTTP 422 并原样回传异常文本

- **位置**：`web_app/main.py:171-180`（`except Exception as exc: raise HTTPException(status_code=422, detail=str(exc))`）、`web_app/task_manager.py:62-74`（`error=str(exc)`）
- **现状**：`/api/analyze` 用裸 `except Exception` 把未知异常转成 422 + 原始异常文本，并且**不打日志**；后台任务把 `error=str(exc)` 存进 `TaskState`，再由无鉴权的 `/api/research/{task_id}` 直接吐给前端。
- **触发**：DeepSeek 输出被 max_tokens 截断时抛 `DeepSeekResponseError("模型JSON对象未闭合，可能因输出截断")`（RuntimeError，不被前两个 `except` 捕获）→ 接口返回 422 + 这句内部细节，调用方按"参数错误"处理并重试，真正原因没人告警。任务失败时"模型响应中未找到JSON对象"这类文案直接显示给银行用户。
- **最小修法**：未知异常一律 `logger.exception` + 固定文案 500/503；`TaskState.error` 只放错误码，详情进服务端日志。

## 15. 调查失败不落库，已花的 Tavily/DeepSeek 钱全丢

- **位置**：`web_app/task_manager.py:50-53`（`research_cache.archive(report)` 只在成功分支）
- **现状**：只有 `research_company` 成功返回才会 `archive`；任何异常走 `except` 分支，只更新内存状态，不留下任何持久记录。
- **触发**：一次调查跑 3 分钟、消耗 30+ credits，最后 Pro 决策通道超时抛异常 → 前端看到"尽调任务未完成"，历史里查不到，用户重试要再花一遍钱。服务重启后连失败记录都消失（`/api/research/<task_id>` → 404 "任务不存在或已过期"）。
- **最小修法**：失败分支也写一条历史记录（状态=失败 + 已完成阶段 + 已消耗 credits），让用户能看到"跑过但失败了、花了多少"。

## 16. `_contextual_cap` 首个分支命中就返回，句子里多写"关联交易"四个字就把 1.2 亿诉讼压到 24 分

- **位置**：`web_app/risk_engine.py:189-206`
- **现状**：顺序是 担保 → 关联交易 → 诉讼(≥5亿/≥1亿) → 被执行 → fallback，`return` 在第一个命中处，后面金额更大的分支不再执行。
- **实测复现**（审计员实测）：`JudicialEvent(event_type="诉讼", title="关联交易纠纷引发诉讼，涉案金额1.2亿元", severity=85, amount=1.2, amount_unit="亿元")` → cap=24、事件分 29.2；把"关联交易"四个字删掉、其余完全相同 → cap=86、事件分 50.2、43.8 **中风险**。
- **最小修法**：各分支算出的 cap 用 `max(...)` 汇总后返回，而不是首个命中即 `return`。

## 17. "上年同期亏损"被当成当期亏损 → 连续两年盈利的公司被判"连续两年亏损"

- **位置**：`web_app/risk_engine.py:469-482`（`_is_negative_value`）、`web_app/risk_engine.py:536-543`、`web_app/risk_engine.py:599-600`
- **现状**：只要文本出现未被否认的"亏损/为负/负值"就返回 True，不区分当期还是同比基数。`web_app/risk_engine.py:543` 本有"比较类判断"豁免，但前面的 `active` 分支先命中"亏损"就绕过了豁免。
- **实测复现**（审计员实测）：两条 `AnnualFact(metric="净利润", value="1.2亿元，上年同期亏损")` / `"1.5亿元，上年同期亏损"` → 52 分亏损 observation ×2 + "连续2个年度出现亏损/负利润" 68 分 → 财务分 55.28、总分 44.7 **中风险**，brief 写"连续2个年度出现亏损"。实际上两年都盈利。
- **最小修法**：先按 `上年|去年|同期|同比|较上期` 把文本分段，只对当期分句判负；同一文本能解析出正金额时直接返回 False。

## 18. 高风险结论仍带"未形成灾难性风险闭环"的缓释语，因为缓释语不看财务数据

- **位置**：`web_app/risk_engine.py:951-962`
- **现状**：判断要不要加"现有公开证据未形成失信、破产或重大违约等灾难性风险闭环"时，`severe_text` 只拼 `risk_signals` 和 `judicial_events` 的文本，`annual_facts` 永远不参与。
- **实测复现**（审计员实测）：`annual_facts` 含 "审计意见: 无法表示意见" + "债务: 到期债务尚未清偿"，无 signal/event → 风险 73.4 **高风险**，但 `credit_judgment["mitigants"][0]` 仍然是那句"未形成灾难性风险闭环"，与同一份报告里的事实直接矛盾。
- **最小修法**：`severe_text` 里追加 `f"{f.metric}{f.value}" for f in annual_facts`（一行），或删掉这条固定缓释语、改成按已检出事实生成。

## 19. 建议列表截断到 3 条时把分档动作丢掉，高风险也不出现"暂停新增信用敞口"

- **位置**：`web_app/risk_engine.py:858-900`（`_personalized_suggestions`）、`web_app/risk_engine.py:986-987`
- **现状**：先按维度追加"针对…逐项核对"建议（满 3 条就 break），之后才追加补件、分档结论、季度监测，最后 `_unique_text(suggestions, 3)` 只保留前 3 条。
- **实测复现**（审计员实测）：中风险样本（诉讼 5000 万 + 循环交易 + 股权冻结 + 亏损 + 负债率 88%）→ `actions` 只有 3 条"针对…逐项核对"，没有"采用有条件准入：控制额度和期限"；同样构造的高风险样本也没有"暂停新增无保障信用敞口"。只要有 ≥3 个维度带证据，分档结论永远进不来。
- **最小修法**：把分档结论与监测语排在维度建议之前（或固定分配"分档 1 条 + 维度 2 条"）。

## 20. 纯字母企业名被当成"代码格式不正确"拒绝

- **位置**：`web_app/query_utils.py:106-109`
- **现状**：任何只含 `[0-9A-Za-z._:-]` 的输入在进入名称分支前就抛 `QueryValidationError`。
- **实测复现**（审计员实测）：`parse_entity_query("BYD")`、`"Apple"`、`"Siemens"`、`"Bosch"`、`"3M"` 全部报"代码格式不正确：支持6位股票代码、SH/SZ/BJ前后缀格式，或18位统一社会信用代码"；带空格的 `"Apple Inc"` 才通过。
- **最小修法**：代码形状判断收窄为"纯 6 位数字或带 SH/SZ/BJ 前后缀"，其余落到名称分支（长度 ≥4 即接受）。

---

# 三、可选：可以顺手清掉的

## 21. `requirements.txt` 里有 3 个全仓库没人 import 的依赖

`networkx>=3.3`、`jsonschema>=4.23` 在**整个仓库（含测试、工具、脚本）零 import**；`neo4j>=5.23` 只在旧版 `pipeline/03_graph_neo4j/neo4j_loader.py:8` 用到，而 `pipeline/` 不参与 Web 服务。
删掉前两个（顺手把 neo4j 移到单独的 requirements 里）可以直接减少安装体积和三个升级负担。

## 22. `task_manager` 的两个字典只增不减

`web_app/task_manager.py:20-21` 的 `_states` / `_reports` 没有任何 TTL 或淘汰。每份报告约 51 KB（实测当前库 37 份 = 2.05 MB），每天 30 单一年约 600 MB 常驻内存。
按第 9 条的修法删掉 `_reports` 后，剩下的 `_states` 只需加一个"完成/失败 N 分钟后清理"。顺带：`web_app/task_manager.py:30` 的 `asyncio.create_task(...)` 返回值无人保存，官方文档明确说事件循环只持弱引用、任务可能执行中被 GC——把 task 存进 set 并在 done 回调里移除，一行。

## 23. `purge_expired()` 写好了但全仓库没人调用

`web_app/cache.py:213-217` 定义了过期清理，但除了定义处再无引用。结果是 `reports` 表的过期行只能靠"恰好被别人用同一 query 查询"时被动删除。
挂到启动时 + 每小时一次后台任务（或直接在 `set()` 里顺手删过期相邻行）即可。

## 24. `report_history` 表没有上限，且 `list_history` 先 LIMIT 后过滤

- `report_history` 只增不减，每行约 51 KB。要保住"历史"功能就需要一个保留策略（按条数或按月数封顶）。
- `web_app/cache.py:177-206` 的 `list_history` 先 `LIMIT ?` 再做 `_report_is_current` 过滤，被过滤掉的行不补位。当库里新旧 `scoring_version` 交叠时，`/api/history` 会少返回甚至返回空列表，而库里的合格记录还有。改成在 SQL 里就按版本过滤，或把版本作为一列存下来。

## 25. `cache_schema_version` 一改动，所有历史报告立刻 404 但数据永久留在库里

`web_app/cache.py:88-94` 在版本变化时只 `DELETE FROM reports`，不动 `report_history`；而 `get_report` 会因为版本不匹配返回 None。于是改版本后 `/api/history` 变空、所有旧 `report_id` 全部 404，但 768 KB 历史仍躺在 SQLite 里。
**这条对阶段四尤其重要**：改评分标准必须同时改 `cache_schema_version`（现在硬编码在 `web_app/config.py:66`），否则用户会在 168 小时的 TTL 内继续拿到旧标准的报告。至少要决定：是清空历史，还是保留只读查看。

## 26. `credit_budget` 参数全流程失效，真实消耗是声称值的 3–8 倍

`web_app/search_service.py:509-545` 只把预算打成一行 warning 就继续全跑；`search_details(credit_budget=5)` 实际 16–17 credits，`search_followup(credit_budget=2)` 实际 12 credits。`tests/test_tavily_pipeline.py:266` 明确断言"credit_budget=0 仍全跑"，说明这是有意为之——但参数名仍在承诺一个不存在的能力。要么删掉形参，要么真的拿它裁剪低优先级 lane。

## 27. `filter_relevant_sources` 用相关性覆盖域名可信度，新闻站被抬到 0.88 高于企查查 0.78

`web_app/search_service.py:429`：`source.reliability = min(1.0, max(reliability, 0.42 + min(score,16)/35))` → 任何过线来源至少 0.88，把域名权威值直接抹平。而 `extract_sources` 按 `(reliability, search_score, len(snippet))` 降序取 URL，于是新闻稿排在企查查前面抢走 Extract 名额。
最小修法：`reliability` 保持域名原值，新增独立 `relevance` 字段承接这个分数，Extract 排序用原 `reliability`。

## 28. Tavily 400 降级重试会静默丢掉检索范围，并多记 credit

`web_app/search_service.py:680-685` + `web_app/search_service.py:642-654`（`_payload(minimal=True)` 提前 return）：400 后用最小 payload 重发，丢掉 `include_domains/exclude_domains/exact_match/topic/include_usage`，advanced 降 basic，但 `credits` 仍取 `plan.estimated_credits`。
实测：600282"证券主体官方核验"计划（advanced、2 credits、`include_domains=cninfo/sse/szse/bse/neeq/csrc`）首次 400 → 重试 payload 实测 `search_depth=basic, include_domains=None, include_usage=None`；响应无 usage → 记 `credits=2`（实际 basic=1）。后果：官方域限制在重试后消失，全网普通结果被标成"官方核验"。
最小修法：minimal payload 保留 `include_domains` 与 `include_usage`；credits 按重试后的 depth 计。

## 29. 部分检索失败被记成"全部成功"

`web_app/search_service.py:548-574`：`gather(..., return_exceptions=True)` 后失败只 append warning，`query_count` 永远等于计划数；只有"零成功"才抛错。
实测：9 个计划中 8 个抛 `TavilySearchError`、唯一成功的那条被相关性过滤掉 → 返回 `query_count=9, credits=1, sources=0` 且**不抛** `TAVILY_ALL_QUERIES_FAILED`（`failed=8 ≠ 9`）。在信贷初筛里这等价于"9 路检索都做了、没风险"。
最小修法：`query_count` 记成功数，新增 `failed_queries`；全部失败或过线源为 0 时按现有错误码抛。

## 30. 配置布尔解析"认不出就当 False"，一个拼写错误静默关掉整条 Extract 通道

`web_app/config.py:23-27` 的 `_as_bool` 只认 `1/true/yes/on`，其余任何值（含拼错的 `enable`、`Enabled`、`tru`）都返回 False 且无任何警告；`_as_int/_as_float/_model/_depth` 解析失败也静默回落默认值。
触发：`.env` 写成 `TAVILY_EXTRACT_ENABLED=enable` → 启动成功、无日志，`web_app/search_service.py:774,862` 的定向 Extract 整条通道被跳过，报告只靠检索摘要。`/api/health` 虽有 `extract_enabled:false`，但前端只调 `/api/config`（该字段不在其中，见 `frontend/query.js:100`）→ 用户看到的仍是"完整报告"，证据少了一层却无人知情。
最小修法：布尔解析遇到未知值直接抛配置错误（或至少 WARNING + 启动横幅打印），关键开关补进 `/api/config`。

## 31. 安全与计费核心函数零测试

`tests/test_search_and_config.py:1-68` 只测 `build_search_queries`、`source_relevance_score` 两个样本；`tests` 下 grep 不到对 `_is_public_url`、`_reliability`、`_is_noise_host` 的任何断言。
实测验证：把 `web_app/search_service.py:143` 的 `172.2` 改成 `172.3`、把 `web_app/search_service.py:155` 的 `in` 改回 `==`、把 `web_app/search_service.py:753` 改成 `credits = 1`，`pytest` 仍全绿。
本报告第一组 9 条里，只有第 3、9 条可能被现有测试间接碰到；其余没有任何一条会被现有测试拦住。

---

---

# 四、补充：报告生成层（第二轮审计，编号 R1–R8）

> 这一层在上面的 1–31 条之外单独测了一轮（`web_app/report_service.py` 实际 1587 行）。其中 R1、R2、R3、R5 与第一组的严重程度相当。

## R1（必须修）. 官方公告正文用"公司／本公司"指代发行人时，真实的失信事实被静默丢掉，报告反而写"未确认重大异常"

- **位置**：`web_app/report_service.py:297-435`（关键判断 `web_app/report_service.py:378-383`，丢弃动作 `web_app/report_service.py:512-513`）
- **现状**：`_risk_evidence_support` 要求风险词和企业别名出现在**同一个**按 `。；;\n` 切出的小句里；别名只认 identity 的法定名/简称/代码，**不认"公司／本公司"**。随后 `_sanitize_extraction` 把判为"无证据支持"的司法事件和风险信号直接 `continue` 丢掉。
- **触发**：巨潮式页面 `title="南京钢铁股份有限公司关于收到执行通知书的公告"`，`text="本公司近日收到…《执行通知书》。公司被列为失信被执行人，案号(2024)苏01执123号。"`。标题句有别名无风险词，正文句有"失信被执行人"但主体写作"公司"，`target_aliases` 为空 → 判为不支持 → 事件被删 → `decision_cards` 落到"当前公开证据未确认重大异常"。
- **为什么必须修**：**这和我第 2 条正好是两个方向的错误**——第 2 条把别家的风险算到目标头上，R1 把目标自己的风险丢掉。而丢掉的恰恰是最典型的场景：上市公司公告正文永远用"公司／本公司"自称。这条链路上"证据与结论方向相反"是最坏的结果。
- **最小修法**：对 `official_source(source)` 且标题/站点含发行人别名的**单一发行人页面**，允许正文的"公司／本公司"作为发行人指代。

## R2（必须修）. `risk_level="证据不足"` 时所有决策卡片被压成"低风险"，与同一份报告里的"暂缓结论"自相矛盾

- **位置**：`web_app/report_service.py:437-449`（`_cap_decision_cards_to_overall`，调用在 `web_app/report_service.py:1488`）
- **现状**：等级上限用 `"高" in risk_level → high， "中" → medium，否则 low` 求。`"证据不足"` 既无"高"也无"中"，`maximum` 落到 `low`，把所有卡片 severity 统一压为 low。
- **触发**：identity 已核验但完整度低（小微企业只有名称/代码/法人等少量字段，完整度 <0.30）且没有直接红线把 `risk_floor` 抬到 52 → `scorable=False`、`risk_level="证据不足"`。此时抽取到一条两源互证、severity=85 的"行政处罚"（普通"行政处罚"不在 `web_app/risk_engine.py:1214-1225` 的抬分词表里）→ 卡片从 high 被压成 low → 前端 `state.decisionFilter` 取首个可用等级即 low（`frontend/report.js:501`、`frontend/report.js:525`），把这条 85 分证据显示在"低风险"页签，而顶部 `credit_judgment` 同时写"暂缓结论"。
- **最小修法**：`risk_level` 不属于三档时不要下压卡片等级（保留原 severity，或统一映射为"待核验"并给前端对应档）。

## R3（必须修）. Pro 决策卡只要有任意 source_id 形状就放行，零证据的高风险结论照样进报告

- **位置**：`web_app/report_service.py:1019-1040`（调用 `web_app/report_service.py:1482`，被复制进 findings/recommendations 在 `web_app/report_service.py:1489-1490`）
- **现状**：`_sanitize_decision_cards` 只把 `source_ids` 过滤到允许集合，**过滤后为空仍保留卡片**；也不校验卡片 title/summary 是否对应 `_compact_decision_packet` 里任何事实。
- **触发**：`ENABLE_PRO_DECISION_ANALYSIS` 默认 True（`web_app/config.py:91`）。模型返回 `{severity:"high", title:"控股股东非经营性资金占用", source_ids:["S777"]}` 而本次 sources 里没有 S777 → `source_ids=[]` 卡片照样入 payload → findings/recommendations 由它生成 → 前端因 `sourceIds.length === 0` 不渲染"查看证据"按钮（`frontend/report.js:546`）→ 报告里出现一条点不出证据的"高风险"结论。
- **最小修法**：medium/high 卡片至少保留一个有效 `source_id`，否则丢弃或降级并在 trace 标注。

## R4（应该修）. 关系抽取只校验 source_id 存在，不校验主体归属，图谱和"关联企业数量"会混入与目标无关的公司

- **位置**：`web_app/report_service.py:498-502`
- **现状**：`_sanitize_extraction` 对 `relationships` 只做"source_ids 是否在本次 sources 内"的过滤。司法事件和风险信号都过了 `_risk_evidence_support` 的主体归因检查，**关系完全没有**。
- **触发**：一篇"南京钢铁股份有限公司主要客户"的页面写"客户A的控股股东为C集团"；关系通道按提示词的"必须保留真实 source_name → target_name"（`web_app/deepseek_client.py:510`）输出 A→C，`source_ids=[该页]`。A、C 都不在 identity 别名里仍被保留 → `build_graph` 为 A、C 建节点和 A–C 边（两端都不连 core，前端作为孤立一对渲染）→ `web_app/risk_engine.py:1409-1421` 的 `related_company_count` 把 A、C 计入"关联企业数量"。
- **最小修法**：关系至少一端命中 identity 别名（或与已接受关系在图上连通），否则丢弃。

## R5（必须修）. 缓存命中时改写 `analysis_completed_at` 并沿用旧 report_id，历史记录被当成新报告覆盖

- **位置**：`web_app/report_service.py:1059-1065`（report_id 在 `web_app/report_service.py:1496`；归档见 `web_app/task_manager.py:50-53`、`web_app/cache.py:148-164`）
- **现状**：命中缓存时在返回副本上把 `summary.analysis_completed_at` 改成当前时间、`cache_hit=True`，但 report_id 仍是上一次生成的。`task_manager` 随后 `research_cache.archive(report)` 用这个 report_id 做 `ON CONFLICT(report_id) DO UPDATE`，`created_at` 取的就是被改写的时间。
- **触发**：8/1 生成"600282"报告 A（report_id=X）；8/5 在 168h TTL 内再查同一 query 命中缓存 → `report_history` 里 X 的 `created_at` 变成 8/5 并排到最前，8/1–8/5 之间生成的新报告被压到后面；从历史打开 A 时前端按 `cache_hit` 显示"缓存命中 · 0新增Token"（`frontend/report.js:238-240`），而它其实是 8/1 真正跑出来的。
- **为什么必须修**：审计要求"哪一天用哪一版标准得出的结论"可追溯。现在日期被人为刷新了。
- **最小修法**：缓存命中时不改 `analysis_completed_at`、不重复 archive（另存 `cache_hit_at` 字段）。

## R6（应该修）. 主体核验的任意异常被吞成"未通过格式校验"，排查方向被带偏

- **位置**：`web_app/report_service.py:1132-1135`
- **现状**：`_resolve_with_model` 的所有异常（401/429/超时/网络）被 `except Exception` 捕获后只往 trace 写死"模型主体核验未通过格式校验"；异常对象既不进 trace 也不进 logger。
- **触发**：第一次 `resolve_identity` 被限流（HTTP 429）、第二次成功 → 报告里永久留下"模型主体核验未通过格式校验，已使用结构化来源继续核验"，真实原因是限流。两次都失败时用户只看到 `web_app/report_service.py:1240-1243` 的泛化文案"外部模型状态"，没有原始错误可查。
- **最小修法**：按异常类型写 trace（`DeepSeekResponseError` 才算格式问题），其他异常保留原文并 `logger.warning`。

## R7（应该修）. 外部服务配置检查放在缓存查询之前，缺 key 时连已有缓存都取不到

- **位置**：`web_app/report_service.py:1053-1065`
- **现状**：`if not settings.deepseek_ready: raise`、`if not settings.tavily_ready: raise` 在 `research_cache.get(query)` **之前**执行；命中缓存的分支根本不需要这两个外部服务。
- **触发**：`.env` 缺 `TAVILY_API_KEY`（**当前这台机器就是这个状态**），但 `runtime/cache/research_cache.db` 里有上周同 query、`scoring_version` 仍是 45 的有效报告 → 请求在缓存检查前直接抛"请先在项目根目录 .env 中配置 TAVILY_API_KEY"，用户看到配置错误而不是那份已归档报告。
- **最小修法**：先查缓存、命中即返回，再校验 API key。

## R8（应该修）. 核心校验函数零测试，E2E 用例还把缓存和补查路径替换掉了

- **位置**：`tests/test_tavily_pipeline.py:139-155`；`tests/test_final_rebuild.py:63-84`
- **现状**：E2E 测试 `monkeypatch.setattr(report_service.research_cache, "set", lambda query, report: None)` 且 `adaptive_followup_enabled=False`，所有外部客户端都是 fake。单测只覆盖 `_build_decision_cards`、`_risk_evidence_support` 三条、`_enrich_profile_fields`、`_company_payload`。`_sanitize_extraction`、`_sanitize_decision_cards`、`_cap_decision_cards_to_overall`、缓存命中/归档**没有任何用例**（grep 全 `tests/` 无引用）。
- **触发**：把 R2 的 `maximum` 映射写错、或删掉 R4 的关系过滤、或让 R3 保留零证据 high 卡片，现有测试全部保持绿色；只有真实跑一次带风险的报告才能发现。
- **最小修法**：为上述 4 个函数补确定性单测，并加一条用临时 SQLite 库走 `research_cache` 写入/命中/归档的测试。

---

# 五、补充：主体识别与画像质量（第三轮审计，编号 P1–P8）

> 这一层在上面的 1–31 和 R1–R8 之外单独测了一轮，覆盖 `stock_resolver.py`、`listed_profile_resolver.py`、`listed_relations_resolver.py`、`profile_quality.py`、`benchmark_calibration.py`（5 个文件全部读完）。**这一层的问题比前面两层更靠前——它在"锁定主体"这一步就已经把主体搞错了。** P1、P3、P4、P6 与第一组同级。

## P1（必须修）. 网页回退抽取把页面里第一个 18 位字符串当成发行人的统一社会信用代码

- **位置**：`web_app/listed_profile_resolver.py:288-299`
- **现状**：当标签单元格抽不到信用代码时，代码会去掉标签、在全文匹配 `统一社会信用代码\s*[:：]?\s*([0-9A-Z]{18})`，**取第一个命中的字符串**。既不校验 GB32100 校验位，也不判断这段文字说的是本公司、控股股东还是子公司。注册地址缺失时同样退而取"办公地址"（`web_app/listed_profile_resolver.py:298`）。
- **实测复现**：按 `tests/test_v84_quality.py` 同款页面结构构造样本——正文先出现"控股股东中国建筑集团有限公司（统一社会信用代码：91110000100004152T）"，后出现"本公司统一社会信用代码：91110000710935082F" → `_fill_profile_from_visible_text` 返回 `credit_code='91110000100004152T'`，即**控股股东的代码**，而且校验位本身也不合法。只给"办公地址：北京市海淀区三里河路15号"时，`registered_address` 取到的也是办公地址。
- **影响链**：该值经 `web_app/report_service.py:851` 进入 `IdentityResolution`，在股票代码查询（此时 `identity.credit_code` 为空）时由 `web_app/report_service.py:1266`／`web_app/report_service.py:1347` 写进 `identity.credit_code`，最终出现在报告顶部的"统一社会信用代码"里。
- **最小修法**：只从"本公司／发行人"同一句或同一标签单元格取信用代码，并让它通过 `is_valid_uscc`；删掉注册地址的"办公地址"回退分支。

## P2（必须修）. 信用代码只校验长度和字符形状，合并档案时"非法码"还能压过"合法码"

- **位置**：`web_app/profile_quality.py:39-41`；`web_app/listed_profile_resolver.py:56-64`
- **现状**：`clean_profile_value` 对 credit_code 只用 `\b[0-9A-Z]{18}\b` 取串并转大写；`profile_value_quality` 对任何非空 18 位串都给字段重要度 +1，**校验位不参与打分**；`merge` 直接按 `quality + reliability` 排序取高者。
- **实测复现**：`clean_profile_value("credit_code","91110000MA01AB1O2X")` 原样返回（`O` 是 GB32100 明确排除的字符），`"91330100799655058C"` 原样返回（校验位错，正确值应为 `…58B`），小写 `b` 也放行。构造两份档案实测：A(`91110000MA01AB1O2X`, reliability .94) + B(`91330100799655058B`, .88) 合并后 **`credit_code` 仍是非法的那条**。
- **影响链**：真实路径是东方财富 F10 缺记录或字段为空时，10jqka 网页里抽到的错误码成为唯一候选，再经 `web_app/report_service.py:851`／`1266` 进入身份。
- **最小修法**：credit_code 分支改用 `is_valid_uscc`；至少做到"非法码在 `profile_value_quality` 记 0 分、合并时不允许覆盖合法码"。

## P3（必须修）. 交易所前缀被丢弃，`sh000001`（上证指数）被当成 `000001.SZ`（平安银行）解析

- **位置**：`web_app/stock_resolver.py:42-49`、`web_app/stock_resolver.py:395-411`；`web_app/listed_profile_resolver.py:158-163`
- **现状**：`parse_entity_query` 对 6 位数字直接判为 stock_code，把 sh/sz/bj 前缀剥掉后**不再校验**；`resolve_stock_hint` 用纯数字去猜市场，猜不出（5xx/01x/1xx）时东方财富、腾讯、新浪、baostock 四路全部 `return None`，只剩巨潮一路；`_market` 对猜不出的代码默认按 BJ 处理。
- **实测复现**：`parse_entity_query("sh000001")` 得到 `000001`（前缀被丢弃），而 `_market_prefix("000001")` 返回 `sz` → **sh000001 实际按 000001.SZ 平安银行解析**。`_market_prefix` 对 510300、019547、110001 都返回 None，`_market` 则给出 `("BJ","0")`。monkeypatch 让只有巨潮返回"沪深300ETF"时，`resolve_stock_hint("510300")` 返回 `provider="证券主数据共识（巨潮资讯证券主数据）"`、`reliability=0.97`，并把结果写进 **30 天缓存**。
- **为什么必须修**：单源结果被标成"共识"并锁 30 天。用户输入一个指数或基金代码，系统会拿另一家公司的全套档案当真。
- **最小修法**：保留并校验 sh/sz/bj 前缀与代码段一致；`_market_prefix` 为 None 的输入直接拒绝为"非 A 股股票代码"；"共识"至少要有 2 个 provider 一致才允许给 0.97。

## P4（必须修）. 10jqka 档案页不与请求代码做任何比对，`verified=True` 是拿入参代码和它自己比

- **位置**：`web_app/listed_profile_resolver.py:342-392`、`web_app/listed_profile_resolver.py:432-469`；下游 `web_app/report_service.py:846-857`
- **现状**：`_tonghuashun_profile` 只要抽到 3 个字段就返回，并把**入参 `code` 写进 `profile.stock_code`**（`web_app/listed_profile_resolver.py:359`），从不去读页面里的证券代码；`_identity_from_listed_profile` 的 `verified = bool(name and profile.stock_code == entity.normalized)`（`web_app/report_service.py:856`）因此**恒为真**。东方财富/巨潮那两条路径有 `row_code[-6:] == code` 校验，这条路径没有。
- **实测复现**：构造样本页（title 写"中国建筑(601668)公司资料"，公司名写"中国建筑股份有限公司"，含法人/注册资本/成立日期/注册地址），以 `code="600000"` 调用 `_tonghuashun_profile("600000", 样本页)` → 返回 `company_name='中国建筑股份有限公司'`、`stock_code='600000'`、`field_count=7`、`credit_code='91110000710935082F'`。也就是说**查询 600000（浦发银行），拿回了中国建筑的整套档案，还被标成已核验**。
- **最小修法**：从页面抽取证券代码或公司全称与入参比对，不一致就丢弃；`verified` 改成对比页面字段，而不是回写的入参。

## P5（应该修）. 六个 provider 共用一个 gather 等待：一个超时就把已返回的 5 份结果全丢掉

- **位置**：`web_app/stock_resolver.py:403-411`
- **现状**：`asyncio.gather(*tasks)` 外层套 `asyncio.timeout(timeout+0.5)`，超时后直接 `rows=[]`，**已完成的 StockHint 全部作废**；`valid` 为空就返回 None，调用方分不清"代码不存在"和"外部全挂"。
- **实测复现**：monkeypatch 6 个 provider，5 个立即返回一致的南钢股份 hint、1 个 `sleep(30)`，`settings.stock_resolver_timeout_seconds=3` → 3.97 秒后 `resolve_stock_hint` 返回 **None**（而不是用已有的 5 份算共识）。生产默认窗口 7.5 秒。`/api/stock/debug` 对 999999 这种格式合法但无效的代码，和真实故障返回同一句"证券主数据暂未返回"。
- **最小修法**：改 `asyncio.wait(tasks, timeout=...)` 取已完成集合，只丢弃未完成的 provider；返回 None 时区分"未找到"与"外部失败"，后者直接报错。

## P6（必须修）. 发行人自己的回购专用证券账户、客户信用担保账户被当成前十大关联股东

- **位置**：`web_app/listed_relations_resolver.py:169-183`
- **现状**：跳过持有人时只做 `holder == issuer_name` **精确相等**比较（`web_app/listed_relations_resolver.py:171`），没有名称归一化、没有前缀/别名比较，也没有排除"回购专用证券账户""客户信用交易担保证券账户"这类通道账户。
- **实测复现**：issuer=「上海浦东发展银行股份有限公司」+ 持有人行=「上海浦东发展银行股份有限公司回购专用证券账户」(ratio 1.2) → `_bundle_from_rows` 生成 `Relationship(source_name='上海浦东发展银行股份有限公司回购专用证券账户', target_name='上海浦东发展银行股份有限公司', relation_type='前十大股东', share_ratio=1.2, confidence=0.94)`，即**发行人被自己的回购专户"持股"**。
- **为什么必须修**：这直接给关联图谱凭空造出一条高置信度的持股边，而关联方是关联交易欺诈判定的核心。
- **最小修法**：按归一化名称判断，`holder.startswith(issuer_name)` 或名称包含发行人全称即跳过；同时排除 `回购专用|信用担保|客户信用交易担保证券账户|转融通` 等通道账户。

## P7（可选）. 标定基准的类型判定用子串正则，"资产负债率"被记成"欠债"，但确实不改分

- **位置**：`web_app/benchmark_calibration.py:40-45`、`web_app/benchmark_calibration.py:120-150`
- **现状**：`_TYPE_PATTERNS["欠债"]` 含 `负债|债务|逾期|违约` 等宽词，任何提到"资产负债率"的 fact 都命中。`calibrate_score_with_benchmark` 始终 `adjusted = score`，只输出 `mode=evidence_only`、`prior_score`、`benchmark_role=audit_only` 元数据。生产路径确实调用（`web_app/risk_engine.py:1391` → `web_app/report_service.py:1526`），但前端没消费该 metadata，**分数不受影响**。另 `_has_material_adverse_evidence`（`web_app/benchmark_calibration.py:106-117`）定义后全项目无调用，是死函数。
- **实测**：`AnnualFact(metric="资产负债率", value="76.10%")` → `detected_reference_types=['欠债']`、`prior_score=63.2`；`calibrate(raw_score=35.0)` 返回 `score=35.0`、`adjustment=0.0`。
- **最小修法**：欠债类正则收紧到 `债务逾期|违约|欠债|未兑付|偿债`，删掉 `负债|流动性`；死函数直接删除，并注明该模块只产出审计元数据。

## P8（应该修）. 这 5 个文件的核心解析路径基本没有行为测试

- **现状**：`grep "resolve_stock_hint|_market_prefix|resolve_listed_profile|resolve_listed_relations"` 在 `tests/` 下只有 `tests/test_final_rebuild.py` 引用 `StockHint` 和做源码文本检查。`_fill_profile_from_visible_text` 只测了"页面只有一个信用代码"的 happy path，`_bundle_from_rows`/`_parse_subsidiary_rows` 只测正常行。共识打分的超时分支、`_market_prefix` 的市场矩阵、merge 的合法/非法信用代码、关系去重与 48 条截断、缓存命中**都没有测试**。
- **实测**：把 `_market_prefix` 的 90 分支删掉、把 `web_app/stock_resolver.py:407` 的 `rows=[]` 改成 `rows=None`、或把 merge 的比较方向反过来，现有 pytest **仍然全绿**。
- **最小修法**：补表驱动测试——6 位代码/前缀矩阵（含 sh000001、510300、430047）、6 个 fake provider 的一致/单源/超时三态、credit_code 校验位与 merge、回购专户过滤、48 条截断。

---

# 我已复现的部分（第一手）

| 编号 | 结论 | 我的复现方式 |
|---|---|---|
| 1 | 信用代码查询锁定到担保人而非目标公司 | 构造 `parse_entity_query("91110108551385082Q")` + 一页两家公司的来源 → 解析出 `'神州长城有限公司'`，`verified=True` |
| 2 | 别家失信事实记到目标公司 | 构造标题=河北某某置业的来源 → 目标公司河南华英拿到 98/88/84 三条信号 |
| 3 | 一句"无重大影响"删掉整条失信证据 | 同一句加/不加"该事项对公司经营无重大影响" → 2 条 vs 0 条 |
| 4 | `1.2亿元` 读成 `1.2` | 直接调 `_as_float`，4 个样本全部丢单位 |

另外这些是我读源码确认、无需再跑的：
- 第 9 条（删除不删内存副本）：`task_manager.get_report` 先查 `_reports` 再查 SQLite，`cache.clear()` 只删表。
- 第 11 条（`/api/analyze` 是死接口）：全仓库 grep，前端只有 `/api/research`，README 也无 `/api/analyze`。
- 第 21 条（3 个未使用依赖）：全仓库 grep `import networkx|jsonschema|neo4j`，只有 `pipeline/03_graph_neo4j/neo4j_loader.py:8` 一处。
- 第 25 条（改版本号历史全 404）：`_report_is_current` + `_initialize` 只删 `reports` 表。

# 性能实测（不是问题，记录在此以免重复怀疑）

在真实 4.81 MB 缓存库上实测（Python 3.14.4）：
- `list_history(30)` → 13.5 ms；`list_history(100)` → 8.2 ms
- `archive()` → 7.12 ms（在事件循环线程上同步写盘）
- `get_report()` → 1.24 ms
- `PRAGMA journal_mode` = `delete`（非 WAL）

结论：**当前规模下没有需要修的性能问题**。`archive()` 7 ms 在事件循环上不构成卡顿，`journal_mode` 非 WAL 只是并发读写的理论风险，本地单机没必要改。这几项我不列为发现。

# 我没覆盖的部分

- 没有连真实 Tavily / DeepSeek / 东方财富 / 巨潮 / 10jqka 跑端到端（本机无外网）。所有涉及外部 API 的行为都是静态阅读 + MockTransport/monkeypatch 模拟。**具体来说，P3 里"510300 是否在巨潮 companyListCn 里"、P4 里"10jqka 对 510300 实际返回什么"，只证明了代码路径，没有证明线上真实数据**。
- `pipeline/`（旧版离线流水线）完全没审。
- 未做并发/压力实测，第 10–12 条的放大效应是按代码路径推断的。
- `risk_engine.py` 的 8 条来自审计员的实测数字，我复核了第 3 条的机制并第一手确认了 `_risk_match_is_negated` 的窗口逻辑，但没逐条重跑 16–19 条。
- 第四节的 R1–R8 全部来自逐行阅读 + 跨文件调用点核对，**没有实跑**（导入 `report_service` 会在真实缓存库上执行建表或 schema 版本 DELETE，与"审计不改文件"冲突）。R1、R2 的阈值和正则假阴性只验证了代码路径，未用真实网页语料复核。
- 第五节的 P1–P8 有实测，但样本是**自己构造的页面结构**（照 `tests/test_v84_quality.py` 的形状），不是真实抓取的网页。真实页面里"控股股东代码排在本公司代码之前"是否常见，需要拿到真实页面才能确认。
- 审计期间 `runtime/cache/stock_master.json`（证券主数据缓存）被清掉过一次，源码未改。

# 结论

**健康的部分**：主链路设计是清醒的——分档、证据分级、缓存、多 key、按域可信度加权、Python 确定性打分不信任模型，这些都对。性能在预期负载下没有瓶颈。

**必须先修的**是第一组 9 条 + R1、R2、R3、R5 + P1、P2、P3、P4、P6，共 18 条。它们有一个共同特征：**系统会给出一个看起来很确定、但实际是错的结论，且没有任何地方会报警**。

其中有三组是同一个病灶的不同表现，值得当成一件事来修：

- **事实归属**——第 2 条（页面提一句目标名，别家的失信就记到它头上）和 R1（页面用"公司"自称，它自己的失信就被删掉）是相反方向的两个错误。两条一起存在，意味着现在既会误报也会漏报，且都从报告表面看不出来。
- **主体锁定**——第 1 条（信用代码查询锁到担保人）、P1（控股股东的信用代码被当成发行人的）、P3（sh000001 被当成平安银行）、P4（查 600000 拿回中国建筑的档案并标"已核验"）。这四条指向同一件事：**"锁定唯一主体"这一步实际上没有真正锁定**。而这正是用户最初要的"加强搜集材料准确性"的第一环。
- **证据校验的方向**——第 3 条（否定词把高风险洗成低风险）、R2（"证据不足"把卡片压成低风险）、R3（零证据的"高风险"进报告）。三个方向都在让等级失真。

**建议顺序**：
1. **先修主体锁定**（1、P1、P2、P3、P4、P6）——这是最上游，改完后面所有事实才有意义。同时正好是阶段三"搜集材料准确性"的地基。
2. **再修事实归属与否定词**（2、R1、3、4）——我第一手复现过的四条，改完立刻能用现有测试断言。
3. **然后修结论呈现**（7、R2、R3、9、R5）——等级映射、证据校验、删除承诺、缓存归档。
4. **最后做减法**（11 删死接口、21 删死依赖、P7 删死函数、22–24 清理内存与过期）。

**关于"查询报错"**：R7 说明了当前这台机器上即使有缓存也取不到报告——`.env` 缺 `TAVILY_API_KEY`，而 key 检查被放在缓存查询之前。这与我勘察阶段发现的 `/api/research` 直接 503 是同一条链。
