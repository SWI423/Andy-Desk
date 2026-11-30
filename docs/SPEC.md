# Andy 功能规格说明书（FRS）

| 项 | 内容 |
|---|---|
| 产品 | Andy（Baymax_pro）· 单机桌面三线管理助理 |
| 版本 | FRS v1.0 |
| 日期 | 2026-11-29 |
| 对应代码 | 提交 `9f5ba98`（`SWI423/Andy-Desk` main） |
| 运行环境 | Windows 10/11，Python 3.10（打包版免 Python） |
| 唯一用户 | Wen（`user_profile` 首位用户） |
| 文档用途 | 开发对照实现 / 验收照 AC 卡执行 / 交接看边界 |

> 本文件所有数字取自代码与实测：工具签名来自 `core/tools.py` 的 `TOOLS`，表结构与字段来自 `data/baymax.db` 的 `sqlite_master`/`pragma table_info`，配方来自 `capabilities/recipes/*.yaml`，配置默认值来自 `config.py`，测试数来自 `pytest --collect-only`。
> 凡标 ⚠️ 的是**已知限制**，不是缺陷隐藏；标 ✅ 的是本轮实测通过。

---

## 0. 怎么用这份文档

三种读法，各取所需：

1. **想验收**：直接翻第 8 章「验收总表」，32 张 AC 卡按场景排好，每张卡写清“前置 → 点什么 → 预期看到什么 → 失败去哪查”。不用读前面。
2. **想改代码**：看第 3 章 FR 条目（规则与边界）和第 4～6 章（工具/数据/配置契约），改动前先确认不破坏契约。
3. **想交接**：看第 1 章范围、第 9 章限制、附录 B 文件地图。

编号约定：`FR-xx` 功能需求，`AC-xx` 验收用例，`NFR-xx` 非功能需求。`[UI]` 指桌面界面，`[对话]` 指自然语言入口，`[CLI]` 指命令行，`[数据]` 指数据库/日志可查证。

---

## 1. 产品定位与范围

### 1.1 是什么

一个**只跑在自己电脑上**的个人助理：把“学习 / 工作 / 生活”三线的任务、提醒、记忆、资料收在一处，用自然语言驱动，关键动作必须经用户确认并留审计。

四个设计取向，决定了后面所有规格：

- **本地优先**：任务、提醒、记忆、知识、审计全在本地 SQLite；只有对话与向量会调用模型 API。
- **可核对**：任何“帮你办好了”都能在界面或数据库里查到对应记录，模型不能空口报喜。
- **可拒绝**：写、执行、联网默认要确认；没有确认通道时按拒绝处理，不静默放行。
- **可搬走**：程序目录与用户数据分开，整个 `dist\Andy` 拷到别的机器能跑。

### 1.2 不做的事（明确排除，避免验收时误判）

- 多用户、账号体系、多设备同步；
- 移动端、Web 端、云端常驻服务；
- 远程 MCP（HTTP/SSE）、OAuth、MCP 断线重连；
- 支付、下单、登录类“账号级”真实操作（只留拒绝位）；
- 任意 shell 命令、任意路径启动程序、按坐标模拟点击；
- 浏览器执行 JavaScript、自动填表、自动点按钮；
- 扫描版 PDF 的 OCR。

### 1.3 运行形态

| 形态 | 入口 | 说明 |
|---|---|---|
| 桌面（主） | `python main.py` / `Andy.exe` | 7 页签主窗口 + 对话区 |
| 终端 | `python main.py --cli` | 无窗口，事件流打印；`--voice` 开播报 |
| 自检 | `python main.py --selftest` | 17 模块健康检查，约 4 秒退出，截图存 `logs/` |
| 向导 | `python main.py --setup` | 三步配置；打包版首次启动自动弹 |
| 打包 | `dist\Andy\Andy.exe` | onedir，189.6 MB，免 Python |

命令行参数（实测 `--help`）：

```
--cli                       终端模式
--selftest                  窗口自检后自动退出
--setup                     首次设置向导
--voice                     终端模式下开启语音播报
--lang auto|zh-CN|zh-TW|en-US|en-GB|en-CA|en-HK
--voice-mode follow|zh-CN|zh-TW|en-US|en-GB|en-CA|en-HK|sapi
```

---

## 2. 信息架构与界面规格

### 2.1 主窗口布局

固定三块，左右分栏（`QSplitter`，可拖动，比例约 44:56）：

```
┌────────────────────────────────────────────────────────────┐
│ [A] Andy  学习·工作·生活助手            2026-11-29 星期日  │ 顶部品牌栏
├───────────────────────────┬────────────────────────────────┤
│ 三线看板  服务对象：Wen    │ 和 Andy 说        ● 在线·可调用工具│
│ ┌今日到期┐┌进行中┐┌待提醒┐│  ┌ Andy 气泡（左对齐）          │
│ │   1   ││   2  ││   2  ││  └──────────────────────────────│
│ └───────┘└──────┘└──────┘│        ┌ 用户气泡（右对齐）───┐  │
│ 今天到 1 项，先挑一件动工。│        └──────────────────────┘  │
│ [学习][工作][生活][提醒][记忆][知识][能力]                    │
│ ┌───────────────────────┐ │                                │
│ │ 页签内容（表格为主）   │ │ [今日概览][+ 新建任务][+ 新建提醒]│
│ └───────────────────────┘ │ ┌────────────────────────────┐ │
│ [新建][开始][完成][编辑][删除] │ 输入框  语音输入 □朗读 语种/音色 [发送]│
│ □ 显示已完成   function calling · 可扩展工具层                │
└───────────────────────────┴────────────────────────────────┘
```

### 2.2 七个页签与控件

| # | 页签 | 主体 | 底部/顶部控件 |
|---|---|---|---|
| 1 | 学习 | 任务表：任务 / 截止 / 进度 / 状态 | 新建、开始、完成、编辑、删除；勾选“显示已完成” |
| 2 | 工作 | 同上，按 `domain=work` 过滤 | 同上 |
| 3 | 生活 | 同上，按 `domain=life` 过滤 | 同上 |
| 4 | 提醒 | 提醒表：内容 / 规则 / 下次 | 新建、编辑、启用/停用、测试、铃声、删除 |
| 5 | 记忆 | 记忆表：内容 / 类别 / 来源·置信 / 更新时间 / 状态 | 类别下拉、状态下拉、刷新；编辑、停用/启用、历史、删除 |
| 6 | 知识 | 文档表：文档 / 空间 / 片段 / 导入时间 | 空间下拉、导入文档；查看片段、删除文档 |
| 7 | 能力 | 能力表：类型 / 名称 / 说明·版本 / 权限 / 状态 / 错误 | 刷新、启用/禁用、读取技能、打开目录；下方“最近工具审计” |

三张统计卡常驻左侧，含义：

- **今日到期**：`due_at` 落在今天或已逾期的未完成任务数；
- **进行中**：`status=doing` 的任务数；
- **待提醒**：`enabled=1` 的提醒条数。

三张卡都可点击：前两张弹出任务清单（双击或“打开”跳到对应页并选中），待提醒卡直接切到提醒页。

### 2.3 弹窗清单

| 弹窗 | 触发 | 关键控件 |
|---|---|---|
| 新建/编辑任务 | 任务页“新建”/“编辑” | 任务、领域、优先级（高/中/低）、截止（日期与时间分开，可键盘改，带浅色日历与快捷按钮）、备注；保存/取消 |
| 新建/编辑提醒 | 提醒页“新建”/“编辑”/双击行 | 内容、重复（一次性/每天/每周）、日期与时间；保存后重算下次触发 |
| 提醒铃声 | 提醒页“铃声” | 导入本地 wav/mp3/ogg、试听、恢复默认、关闭 |
| 设置 | 顶部“设置” / 首次启动 / `--setup` | 三步：模型（provider/base_url/model/key + 测试连接）→ 数据目录 → 麦克风/扬声器 |
| 语种与音色 | 输入区“语种/音色” | 回复语种下拉、朗读音色下拉（默认 `follow`）；跨语言组合给提示不拦截 |
| 编辑记忆 | 记忆页“编辑” | 内容、类别（五类）、置信度；保存/取消 |
| 记忆历史 | 记忆页“历史” | 改值前后、时间、原因，只读 |
| 例程预览 | 到点触发 / 能力页手动 | 只读正文；“稍后再看”/“收下” |
| 首次向导 | 首次启动 / `--setup` | 三步：模型（provider/base_url/model/key + 测试连接）→ 数据目录 → 麦克风/扬声器 |
| 权限确认 | 模型请求写/执行/联网 | 工具名、权限级别、脱敏参数；中文按钮“允许这次 / 不允许”，默认焦点与回车都落在“不允许” |

### 2.4 交互约定

- **Enter 发送**；输入框是 `QLineEdit` 单行控件，**Shift+Enter 不换行**，长句横向滚动。输入区底部常驻“需要写入数据时 Andy 会先向你确认”。
- **停止生成**：生成过程中按钮变为可点，点击后停止出字并保留已生成内容，事件流补 `done(cancelled)`。
- **语音输入**：点“语音输入”开始录音，再点一次结束，识别结果写进输入框但**不自动发送**。
- **朗读**：勾选后整段回复合成一次再播，不逐句起播。
- **权限弹窗**：自定义 `QDialog`，默认焦点在“不允许”，回车等同拒绝；参数经过脱敏，敏感键显示 `****`。
- **权限状态行**：聊天里等待确认时只显示一行浅灰无边框文字（`需要确认：工具名 · 级别`），不再用黄色边框气泡打断阅读。
- **回复排版**：流式阶段保持纯文本；一轮结束后把常见 Markdown（段落、`**粗体**`、行内代码、代码块、`#` 标题、有序/无序列表）转成富文本，未知语法原样保留，所有内容先做 HTML 转义。

---

## 3. 功能规格（FR）

### 3.1 对话与工具调用

**FR-01 流式对话** `[UI][对话]`
输入一句话，Andy 逐字输出；左侧 Andy 气泡带名字，右侧用户气泡。首字延迟取决于模型，非本地指标。
规则：对话历史取最近 `HISTORY_LIMIT=6` 条；上下文预算 `CONTEXT_TOKEN_BUDGET=2500` token（中文 1 字≈1，其它 4 字符≈1，估算值）。
边界：模型不可用时提示错误并保留用户输入，不吞消息。

**FR-02 本地确定性时间问答** `[对话]`
“今天星期几 / 今天几号 / 现在几点”走本地计算，不调模型；模型回复里的星期/日期/时间若与本机时钟冲突，按本机时钟纠正。
边界：非今日日期不改写；条件句（“如果是周五就……”）不误改。

**FR-03 工具循环** `[对话]`
模型可连续调用工具，最多 `MAX_TOOL_ROUNDS=4` 轮；每轮把工具结果回灌模型，直到不再调工具或触顶。
边界：4 轮后强制收尾并说明“还有步骤没做完”，不静默截断。

**FR-04 假报喜拦截** `[对话][数据]`
识别到“记为/提醒我/更新”等写入意图但本轮没有任何成功写入时，判定为假报喜：丢弃本轮历史，重试一次；仍失败则如实告知“没写进系统，请再说一次”。
边界：重试只做 1 次；查询类回复不触发（避免误伤“我设了哪些提醒”）。

**FR-05 工具进度与可解释** `[UI]`
工具调用时气泡旁显示“正在调用 xxx”；失败显示错误摘要，不打印堆栈。
边界：错误摘要截断，密钥类参数不出现原文。

**FR-06 停止生成** `[UI]`
见 2.4；已生成内容保留，不写半截事实：被取消的轮次不落库。

**FR-07 日程问答（今天/明天/本周安排）** `[对话][数据]`
问“今天有什么安排 / 明天呢 / 这周有什么要做的”时，走本地 `core/agenda.py` 聚合：按范围取任务（逾期、到期、进行中）与启用中的提醒（内容 + 触发时间），三处共用同一份口径——`overview_today` 工具、上下文【今日状态】、兜底回复。
规则：意图明确时首轮锁定 `overview_today`，不靠模型自行决定要不要查；明细同时注入上下文，模型不必先调工具也能答。
兜底：回复出现“我无法提供/看不到/建议你自己去看任务列表”这类“假不会”，或回复为空时，直接用本地汇总替换，保证答出真实条目。
覆盖校验：回复发出前，用本地条目逐条核对（去空白与标点、统一大小写；标题按二字片段命中率容忍“交软考报名表→软考报名”这类缩写，两字以内标题只认原文）。漏哪条就在末尾追加“另外还有：已逾期/到期/进行中/提醒 + 时间 + 标题”，原文不改、不调模型。问“最要紧的/紧急的”时只核对逾期与到期，不要求把进行中与提醒也念一遍。
边界：只校验“漏项”，不判断时间写错、类型说错或编造条目；时间范围认不出、或句子里是“提醒我/帮我安排”这类要办事的说法时，不按日程问答处理；查日程仍属只读，不触发假报喜重试。

**FR-08 删提醒先确认目标** `[对话][数据]`
“删提醒”类请求没有目标（“删除提醒的内容”“删掉提醒”）时，本地先列出候选（内容 + 下次时间 + 周期/停用状态）问一句，**不调模型**；用户提到某条内容或说“全删”才走 `reminder_delete`。
规则：不把 `reminder_id`、`content` 这类参数名说给用户；模型被锁定工具却一次没调时，同样回退到候选清单。
边界：没有提醒时直接说“现在没有提醒”，不算缺目标。

### 3.2 三线任务

**FR-07 新建任务** `[UI][对话]`
字段：标题（必填）、领域（学习/工作/生活）、优先级（1 高 / 2 中 / 3 低）、截止时间（可空，精确到分钟）、备注。
规则：同领域同标题的**未完成**任务不重复创建，返回已有记录并标记 `duplicate`。
边界：标题为空拒绝；截止时间无法识别时不静默丢弃，返回 `due_warning` 让 Andy 追问。

**FR-08 任务状态流转** `[UI][对话]`
`todo → doing → done`，可回退；进度 0–100；完成后从默认列表消失，勾“显示已完成”可见。
规则：改状态写 `task_events`（事件类型 + 载荷 + 时间），便于事后追溯。

**FR-09 任务拆解** `[对话]`
一句话把任务拆成子任务（`parent_id` 指向父任务），子任务独立计算进度。

**FR-10 标题模糊匹配** `[对话]`
用户说“答辩稿那项”时按标题相似度找任务，阈值 0.45；命中多条时反问编号而不猜。

**FR-11 今日概览** `[UI][对话]`
左侧统计卡 + “今日概览”按钮给出：今日到期、进行中、逾期、待提醒四项，附一句行动建议。

**FR-12 周复盘** `[对话][数据]`
统计本周新建/完成/逾期、记忆变化，输出一页 Markdown；`scripts/weekly_review.py` 可离线生成到 `docs/weekly_review_<日期>.md`。

### 3.3 提醒

**FR-13 创建提醒** `[UI][对话]`
字段：内容（必填）、重复方式（一次性 / 每天 / 每周）、时间表达式、可选关联任务。
规则：创建时即算 `next_fire_at`；表达式非法返回可读错误，不落库。

**FR-14 心跳调度** `[数据]`
`scheduler.TICK_SECONDS=30`，每 30 秒扫一次 `reminders`；命中即弹浮层 + 可选朗读，并写 `last_fired_at`。
边界：程序关闭期间不响；30 秒精度；单机单进程。

**FR-15 启动补发与错过计数** `[数据]`
启动时若发现“刚到点”的提醒（迟到 ≤ `MISS_GRACE_MINUTES=10` 分钟）补发一次；超过 10 分钟记 `missed_count+1`，在界面标注“错过”，不重复轰炸。

**FR-16 启用/停用/测试** `[UI]`
停用后不再触发但保留记录；“测试”立即弹一次浮层，不改 `next_fire_at`。

**FR-17 一次性提醒自停** `[数据]`
`once` 型触发后自动 `enabled=0`，避免第二天重复。

### 3.4 记忆

**FR-18 五类记忆块** `[UI][数据]`
`persona` 身份 / `human` 人的偏好 / `projects` 项目 / `episodic` 阶段事件 / `procedural` 协作规则；未知 predicate 默认 `human`，可在面板改。

**FR-19 写入与去重** `[对话]`
完全相同只刷新置信度与时间；高度相似（>0.9）合并为一条并先写 `memory_revisions`；用户明确“改主意”时用 `replace=true`，旧记录标 `superseded`，**不删除**。

**FR-20 来源与置信** `[UI]`
来源三档：`rule` 规则抽取 / `model` 模型抽取 / `user` 用户手改；置信 0–1，界面显示两位小数。

**FR-21 记忆面板操作** `[UI]`
编辑（内容/类别/置信）、停用/启用、查看历史、删除；筛选“全部类别/全部状态”。

**FR-22 记忆注入** `[对话]`
按稳定块优先注入上下文，遵守 `CONTEXT_TOKEN_BUDGET`；`disabled` 与 `superseded` 不注入。

**FR-23 时间有效性** `[数据]`
`valid_from/valid_to/superseded_by` 记录有效期；问旧事时能回答“当时是什么”，问现在用最新有效值。

### 3.5 知识

**FR-24 四个知识空间** `[UI]`
软考 / 求职 / Baymax / 课程；空间是硬分类，不跨空间混检。

**FR-25 文档导入** `[UI]`
支持 PDF（需文字层）、DOCX、MD、TXT；按 `sha256` 去重，同空间同文件跳过，同路径改内容则替换片段。
规则：切片 `CHUNK_SIZE=520` 字、重叠 `CHUNK_OVERLAP=80` 字。

**FR-26 片段检索与引用** `[对话]`
按关键词覆盖度打分取前若干片段，回答里带 `[文档#片段]`；点“查看片段”可看原文。
边界：不做向量召回（跨句同义改写可能漏）；扫描版 PDF 无 OCR，导入时返回原文“没有抽取到可读文字”。

**FR-27 删除文档** `[UI]`
删除文档级联删除片段；不影响已产生的对话记录。

### 3.6 例程（定时主动服务）

**FR-28 三个内置配方** `[UI][数据]`

| 配方 | 调度 | 生成内容 | 限制 |
|---|---|---|---|
| `morning_brief` 早间简报 | 每天 08:00 | 任务 + 提醒概览 | 只在 08:00–08:45 触发（`limit_minutes: 45`），过了当天不补 |
| `deadline_watch` 截止盯防 | 每 120 分钟，09:00–21:00 | 逾期 + 24 小时内到期 | 只在 09:00–21:00 检查；无压力则跳过。yaml 里的 `limit_minutes: 20` 对 interval 型不生效 |
| `interview_prep` 面试准备 | 每天 21:00 | 3 天内关键词“面试”的事项 | 只在 21:00–21:30 触发（`limit_minutes: 30`）；没有则跳过 |

**FR-29 安静时段** `[数据]`
支持跨午夜（如 `23:00-07:30`）。**生效顺序：配方里的 `quiet_hours` 优先于全局 `QUIET_HOURS`**——三个内置配方都写死了 `23:00-07:30`，所以只改 `.env` 不会生效，要改配方或删掉该键才会回落到全局值。
规则：安静时段内到点不弹，`run()` 返回 `skip` 并给出顺延时间（该原因写 debug 日志，INFO 级看不到）。

**FR-30 当天去重** `[数据]`
`routine_runs` 以 `name` 为主键，`run_date` 记最近一次运行日期。**daily 型**（早间简报、面试准备）当天已跑过则跳过，改参数也不会当天重跑；**interval 型**（截止盯防）不看 `run_date`，按 `every_minutes` 反复检查。

**FR-31 先预览再进对话** `[UI]`
触发后弹“例程预览”，只读；“收下”才写入对话气泡，“稍后再看”只关窗。后台 `RoutineRunner` 每 `ROUTINE_TICK_SECONDS=60` 秒检查一次。

### 3.7 能力目录与 MCP

**FR-32 四插槽能力目录** `[UI][数据]`
`capabilities/{mcp,skills,recipes,plugins}`，位于 `USER_DATA_DIR`；首次启动播种 3 配方 + 示例技能“复习冲刺” + 示例插件。启停状态写 `capabilities_state.json`。

**FR-33 技能读取** `[UI][对话]`
`skill_catalog()` 只注入一行式目录（≤12 条、≤900 字）；`read_skill(name)` 读取 `SKILL.md`，做 realpath 校验，拒绝目录穿越。

**FR-34 MCP（stdio 与远程 HTTP）** `[数据]`
配置 `mcp_servers.json`（不入库）；握手 → `tools/list` → 工具名映射为 `mcp__<server>__<tool>`；单 server 坏了只记错误，不影响内置工具。
- `transport: "stdio"`：`command` / `args` / `env` / `cwd`，走本地子进程。
- `transport: "http"`（或只给 `url` 自动推断）：POST JSON-RPC 到 `url`，支持 `application/json` 与 `text/event-stream` 两种响应、回传 `Mcp-Session-Id`；`headers` 支持 `${ENV_VAR}` 展开。
- 工具级权限 `tools: {"工具名": "read|confirm|deny"}`，覆盖 server 级开关：`deny` 直接拒绝，`confirm` 逐次弹确认，`read` 视为只读。
边界：远程 server 必须是 Streamable HTTP；不支持 WebSocket、OAuth 交互式登录（鉴权靠静态头）。

**FR-35 插件不执行代码** `[数据]`
只校验清单 `api_version==1`；不兼容即禁用并在“错误”列标注；插件当前只是占位，真正扩展走 MCP。

### 3.8 权限与审计

**FR-36 五级权限闸门** `[数据]`

| 级别 | 含义 | 默认 | 覆盖工具示例 |
|---|---|---|---|
| `read` | 读取 | allow | `task_list` `reminder_list` `overview_today` `skill_read` `routine_list` `routine_run` `weekly_review` `desktop_windows` |
| `write_local` | 写入本地数据 | confirm | `task_create` `task_update` `task_breakdown` `reminder_create` `reminder_delete` `memory_save` |
| `execute` | 执行本机操作 | confirm | `desktop_open` `desktop_screenshot` `desktop_click` |
| `network` | 访问网络 | confirm | `web_fetch` |
| `account` | 账号/支付 | deny | 目前无工具 |

规则：`PERMISSION_POLICY` 可按级别覆盖；`TOOL_PERMISSIONS` 可按单个工具再覆盖（`工具名:allow|confirm|deny`，优先级最高）；`request()` 只判定不执行；**没有确认回调时返回 `missing` 并拒绝**；`APPROVAL_MODE=ask|auto` 只决定“要不要真人点”，不改变级别。

**FR-37 脱敏审计** `[数据]`
`audit_log` 记 13 个字段（见第 5 章）。参数经 `redact()`：`api_key/token/secret/password/authorization/cookie/session/credential` 一律 `****`，单值 ≤120 字、整条 ≤500 字。

**FR-38 未确认执行监控** `[数据]`
`stats()["unapproved_executed"]` 统计“决策为 deny/missing 却 executed=1”的记录，必须恒为 0；能力页顶部直接显示。

### 3.9 联网只读

**FR-39 域名白名单** `[数据]`
默认 9 个：`docs.python.org` `developer.mozilla.org` `github.com` `learn.microsoft.com` `zhihu.com` `csdn.net` `juejin.cn` `baike.baidu.com` `open.bigmodel.cn`；只允许 http/https。
规则：解析后命中私有/回环/链路本地地址直接拒绝（`BROWSER_ALLOW_LOCAL=1` 才放行）；重定向最多 3 跳，**每跳重新过白名单**。

**FR-40 正文抽取** `[对话]`
去脚本样式、按块换行、压重复行；上限 `BROWSER_MAX_BYTES=3 MB`、送模型 `BROWSER_MAX_CHARS=4000` 字、超时 `BROWSER_TIMEOUT=15` 秒；有查询词时按段落覆盖度挑选并用【】高亮。
静态正文 <200 字或显式 `dynamic=true` 时，用本机 Edge/Chrome `--headless=new --dump-dom --virtual-time-budget=4000` 渲染后再抽取，返回值带 `rendered` 标记；没有浏览器则保持静态结果并说明。

**FR-41 网页截图** `[数据]`
调用本机 Edge/Chrome `--headless=new` 截图；找不到浏览器明确报错，正文能力不受影响。每次读取写 `logs/browser.jsonl`。

### 3.10 桌面有限操作

**FR-42 固定应用白名单** `[数据]`
仅 `notepad` `calculator` `explorer` `paint` `cmd` `edge` `chrome` `vscode` `taskmgr`；`shutil.which` + Program Files 兜底，`Popen` 不走 shell，参数按列表传。
边界：拒绝任意路径、拒绝“应用 + 任意参数”（如 `powershell -c ...`）。

**FR-43 窗口列表与截图** `[数据]`
`EnumWindows` 只读标题（可按关键词过滤）；截图存 `logs/desktop_<时间戳>.png`。

**FR-44 控件点击** `[数据]`
必须同时给“窗口标题 + 控件名”，依赖 `uiautomation`（已列入 `requirements.txt` 的 Windows 依赖并打进安装包）；未安装时返回“不可用”，**不按坐标兜底** ⚠️。

### 3.11 语音

**FR-45 语音播报（TTS）** `[UI]`
edge-tts 在线为主，Windows SAPI 兜底；整段回复合成一次再播；上限 `TTS_MAX_CHARS=240` 字（按句号截断，不截半句）；连续请求超队列上限丢最旧。

**FR-46 语种与音色分离** `[UI]`
回复语种七档：`auto/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK`；朗读音色：`follow`（跟随语种）+ 六套固定音色 + `sapi`。两者互不覆盖；跨语言组合只提示不拦截。
默认音色：`zh-CN-YunxiNeural`、`zh-TW-HsiaoChenNeural`、`en-US-BrianMultilingualNeural`、`en-GB-RyanNeural`、`en-CA-LiamNeural`、`en-HK-SamNeural`。

**FR-47 语音输入（ASR）** `[UI]`
Vosk 中文小模型离线识别，16 kHz 单声道，单次上限 `ASR_MAX_SECONDS=30`；边说边出临时结果；结束后写输入框，不自动发送。
边界：嘈杂环境、口音、长句识别率下降；标点不一定准；模型缺失时按钮给出可读提示，键盘输入不受影响。

**FR-48 语音健康检查** `[数据]`
`asr.health_check()` 只查依赖是否齐全；模型是否下载由 `model_available()` 单独说明，避免把“没下载模型”判成“模块坏”。

### 3.12 配置、路径与首次运行

**FR-49 路径解耦** `[数据]`
`APP_DIR`（源码=仓库根，打包=exe 目录）与 `USER_DATA_DIR`（`ANDY_HOME` > 打包时 `%LOCALAPPDATA%\Andy` > 源码时仓库根）分离；`data/ logs/ capabilities/` 都在用户数据目录。

**FR-50 环境变量优先级** `[数据]`
先读程序目录 `.env`，再读用户目录 `.env` 并覆盖；向导写用户目录，合并保留已有键。

**FR-51 旧数据迁移** `[数据]`
`migrate_legacy_data()` **只复制不删除**，同名文件跳过，不覆盖用户数据。

**FR-52 首次向导与自检** `[UI][CLI]`
三步向导；`needs_setup()` 判断“缺 Key 或无用户名”；`--selftest` 不弹向导，输出 17 项检查 + “模型配置”“语音输入模型”两行明细。

### 3.13 打包与分发

**FR-53 onedir 打包** `[数据]`
`packaging/andy.spec` + `build.ps1`；窗口程序（无控制台）；排除 tkinter/matplotlib/pandas/scipy/PyQt5/PySide6；**必须收集 `sys.base_prefix\Library\bin\*.dll`**（conda 环境），否则 `_sqlite3` 导入失败或缺 `libssl/libcrypto` 导致启动无响应。
实测：189.6 MB，`--selftest` 8.3 秒退出，17 模块 OK。

**FR-53b 安装器与签名** `[数据]`
`packaging/andy_installer.iss`（Inno Setup 6，装到 `%LOCALAPPDATA%\Programs\Andy`，不需要管理员，卸载不删用户数据）；`build.ps1 -Installer` 在构建后调用 `iscc`，`-CertThumbprint` 在打包前调用 `scripts/sign_build.ps1` 签 exe。
边界：当前机器没有 Inno Setup、Windows SDK `signtool` 与代码签名证书，**安装包 exe 与签名尚未产出**；脚本可用，装好工具链/证书后一条命令生成。

**FR-54 打包冒烟与静态依赖** `[数据]`
`scripts/smoke_package.py`：临时 `ANDY_HOME` 启动 exe，核对 DB/日志/截图/能力目录都在临时目录、未写回 exe 目录（10/10）。
`scripts/check_package_deps.py`：解析 245 个 PE 的导入表，判断每个 DLL 能否由 `_internal`、系统目录或系统 API Set 满足（PASS）。

---

## 4. 工具接口规格（18 个）

签名取自 `core/tools.py`；`*` 为必填。所有工具经 FR-36 闸门，调用写 FR-37 审计。

| 工具 | 权限 | 参数 | 作用 | 主要失败情形 |
|---|---|---|---|---|
| `task_create` | write_local | `title*` domain* priority due_at notes | 建任务，同领域同标题未完成则返回已有 | 标题空；截止时间认不出（回 `due_warning`） |
| `task_list` | read | domain status | 列任务 | 无 |
| `task_update` | write_local | `task_id` title status progress due_at | 改状态/进度/截止 | 目标不存在；进度越界 |
| `task_breakdown` | write_local | `task_id*` `steps*` | 拆子任务 | 父任务不存在；steps 非数组 |
| `reminder_create` | write_local | `content*` `rule_type*` `rule_expr*` task_id | 建提醒 | 表达式非法（不落库） |
| `reminder_list` | read | include_disabled | 列提醒（默认含停用）、下次时间与启用状态 | 无 |
| `reminder_delete` | write_local | reminder_id content all | 按 id/内容/全部删除；多条匹配返回候选 | 没给目标；同名多条；目标不存在 |
| `overview_today` | read | scope（today/tomorrow/week） | 按时间段返回任务（逾期/到期/进行中）+ 提醒（内容与触发时间）明细，附 `text` 人话版 | 无；无条目时返回空数组与“没有”文本 |
| `memory_save` | write_local | `predicate*` `object*` domain block replace | 写/改记忆 | object 空；predicate 未知（归 human） |
| `weekly_review` | read | — | 生成本周复盘 | 无 |
| `web_fetch` | network | `url*` query screenshot | 只读抓正文 | 非白名单；内网地址；超时；超 3 MB 截断 |
| `desktop_open` | execute | `app*` | 开白名单应用 | 不在白名单；带参数注入 |
| `desktop_windows` | read | keyword | 列窗口标题 | 非 Windows |
| `desktop_screenshot` | execute | — | 全屏截图存 `logs/` | 无显示设备 |
| `desktop_click` | execute | `window_title*` `control_name*` | 点已知控件 | 未装 `uiautomation` → 明确不可用 |
| `skill_read` | read | `name*` | 读技能正文 | 名字非法/目录穿越 → 拒绝 |
| `routine_list` | read | — | 列配方与下次时间 | 无 |
| `routine_run` | read | `name*` | 立即生成预览 | 配方不存在；安静时段外仍可手动跑 |

`tools.health_check()` 同时校验 `TOOL_REGISTRY`、`TOOLS`、`TOOL_PERMISSIONS` 三方同名一致，缺一个就报警。

---

## 5. 数据规格（13 张表）

| 表 | 字段 | 说明 |
|---|---|---|
| `tasks` (12) | id, title, domain, status, priority, due_at, progress, parent_id, source, notes, created_at, updated_at | 任务主表；`parent_id` 自关联子任务 |
| `task_events` (5) | id, task_id, event_type, payload, ts | 任务状态变更流水 |
| `chat_events` (7) | id, session_id, role, content, ts, importance, summarized | 对话历史；`importance` 供摘要/检索加权 |
| `event_vectors` (5) | event_id, model, dim, vec, created_at | 对话向量索引（2048 维） |
| `semantic_facts` (15) | id, subject, predicate, object, domain, confidence, source_event_id, created_at, updated_at, block, source, status, valid_from, valid_to, superseded_by | 记忆事实；`block` 五类，`status` valid/superseded/disabled |
| `memory_revisions` (8) | id, fact_id, old_object, new_object, old_confidence, new_confidence, reason, changed_at | 改值历史，只增不删 |
| `reminders` (10) | id, content, rule_type, rule_expr, next_fire_at, enabled, last_fired_at, missed_count, task_id, created_at | 提醒规则与状态 |
| `session_summary` (5) | id, session_id, summary, covered_until_event_id, ts | 会话摘要，长对话压缩用 |
| `knowledge_docs` (9) | id, space, title, filename, path, sha256, chars, created_at, updated_at | 文档元数据；`space` 四类 |
| `knowledge_chunks` (5) | id, doc_id, seq, text, created_at | 片段，520/80 切分 |
| `user_profile` (3) | key, value, updated_at | 键值画像（姓名、偏好等） |
| `audit_log` (13) | id, ts, turn_id, user, source, tool, permission, args_digest, decision, executed, ok, error, duration_ms | 工具调用审计，脱敏 |
| `routine_runs` (4) | name, run_date, fired_at, status | 例程当天去重 |

可核对的 SQL（只读，随便跑）：

```sql
-- 最近 10 次工具调用
SELECT ts, tool, permission, decision, executed, ok, duration_ms
FROM audit_log ORDER BY id DESC LIMIT 10;

-- 未确认却执行的异常（必须为 0）
SELECT COUNT(*) FROM audit_log WHERE decision IN ('deny','missing') AND executed=1;

-- 五类记忆块分布
SELECT block, COUNT(*) FROM semantic_facts WHERE status='valid' GROUP BY block;

-- 今天到期的任务
SELECT id, title, domain, status, due_at FROM tasks
WHERE due_at LIKE date('now','localtime') || '%' AND status != 'done';
```

---

## 6. 配置参数规格（关键项，实测默认值）

| 参数 | 默认 | 作用 | 误设后果 |
|---|---|---|---|
| `APPROVAL_MODE` | `ask` | `ask` 弹确认，`auto` 放行并记 `auto` | 设 `auto` 等于放弃人工把关 |
| `PERMISSION_POLICY` | read=allow, write_local=confirm, execute=confirm, network=confirm, account=deny | 按级别覆盖策略 | 级别名写错则该级回落默认 |
| `LLM_PROVIDER` | `zhipu` | zhipu/openai/ollama/lmstudio | 未知值回落 zhipu |
| `LLM_FALLBACK` | 空 | 兜底 provider，只在首次失败切一次 | 与主 provider 相同等于没兜底 |
| `MAX_TOOL_ROUNDS` | 4 | 单轮对话最多工具轮次 | 调大易死循环，调小复杂任务做不完 |
| `CONTEXT_TOKEN_BUDGET` | 2500 | 注入上限（估算） | 调大费用涨、可能超模型窗口 |
| `HISTORY_LIMIT` | 6 | 最近对话条数 | 调大上下文变长、指代更准 |
| `TICK_SECONDS` | 30 | 提醒心跳（`scheduler.py`） | 调小更准但唤醒多 |
| `MISS_GRACE_MINUTES` | 10 | 迟到宽限，超过算错过 | 调大更多算“刚到点” |
| `QUIET_HOURS` | 23:00-07:30 | 例程安静时段，支持跨午夜 | 清空回落默认 |
| `ROUTINE_TICK_SECONDS` | 60 | 例程检查间隔 | 触发误差 ≤60 秒 |
| `BROWSER_TIMEOUT` / `MAX_BYTES` / `MAX_CHARS` | 15 秒 / 3 MB / 4000 字 | 联网边界 | 调大卡住更久、上下文更长 |
| `BROWSER_ALLOW_LOCAL` | 0 | 是否允许内网/回环 | 设 1 可读本机服务，风险自负 |
| `TTS_ENABLED` | 0 | 播报开关 | 开则每轮合成一次 |
| `TTS_MAX_CHARS` | 240 | 单次播报上限 | 调大念很久 |
| `ASR_ENABLED` | 1 | 语音输入开关 | 设 0 按钮提示已关闭 |
| `ASR_MAX_SECONDS` | 30 | 单次录音上限 | 调大误触时占麦更久 |
| `ANDY_HOME` | 空 | 用户数据根目录 | 指到只读目录会建库失败 |

完整清单见 `.env.example`（60+ 项）与 `docs/DECISIONS.md` 附录 A。

---

## 7. 非功能需求

| 编号 | 项 | 指标 / 约束 | 验证方式 |
|---|---|---|---|
| NFR-01 | 启动 | 源码 ~2 秒出窗口；打包版 8.3 秒完成 `--selftest` | `--selftest` 计时 |
| NFR-02 | 单测 | 192 项全过，约 13.5 秒 | `pytest tests -q` |
| NFR-03 | 离线可用性 | 断网仍可：建/改任务、提醒、记忆、知识检索、例程预览 | 断网操作界面 |
| NFR-04 | 数据安全 | 密钥只在 `.env`；审计脱敏；`unapproved_executed=0` | 第 5 章 SQL |
| NFR-05 | 并发 | 8 线程同时建任务 0 错误、无重复；SQLite 单写锁 | `scripts/functional_audit.py` |
| NFR-06 | 可移植 | 整个 `dist\Andy` 目录可拷走；数据在 `USER_DATA_DIR` | 改 `ANDY_HOME` 跑 |
| NFR-07 | 依赖体积 | 打包 189.6 MB（onedir） | 目录大小 |
| NFR-08 | 语音延迟 | 整段合成，长回复需等文字生成完；无逐句起播 | 实测听感 |
| NFR-09 | 审计可查 | 每次工具调用可在能力页与 `audit_log` 双向核对 | 第 8 章 AC-24 |
| NFR-10 | 兼容性 | Windows 10/11 x64；未在 Win7/8 验证；未在无 Python 干净机验证 ⚠️ | — |

---

## 8. 验收总表（32 张卡）

> 每张卡的“失败定位”给的是**可直接搜的关键字或 SQL**，不是让你猜。
> 建议顺序执行 A→J；每张卡 1～3 分钟，全程约 40 分钟。

### 场景 A：启动与配置

**AC-01 冷启动** ✅
前置：关掉所有 Andy 进程。
步骤：`python main.py`（或双击 `Andy.exe`）。
预期：约 2 秒出窗口；顶部日期为今天；左侧三张统计卡有数字；右上有“● 在线·可调用工具”；`logs/baymax.log` 出现 17 行 `: OK`。
失败定位：搜 `: FAIL`；看 `logs/startup_trace.txt`（设 `ANDY_TRACE_STARTUP=1` 时生成）。

**AC-02 自检** ✅
步骤：`python main.py --selftest`。
预期：约 4 秒退出，退出码 0；日志里 17 个模块逐行 OK，末尾另有“模型配置”“语音输入模型”两行明细；截图 `logs/selftest_window.png`。
失败定位：`logs/baymax.log` 中 `模块检查` 段。

**AC-03 首次向导** ✅
步骤：`python main.py --setup`。
预期：三步可前后切换；第 1 步填 provider/base_url/model/key，“测试连接”给出成功/失败；第 2 步显示 `APP_DIR` 与 `USER_DATA_DIR` 并可打开；第 3 步能检测麦克风、试听扬声器。保存后 `USER_DATA_DIR\.env` 出现对应键，且原有键不丢。
失败定位：`.env` 内容；`core/llm.ping` 的报错文本。

**AC-04 路径解耦** ✅
步骤：`set ANDY_HOME=D:\andy_test` 后启动，建一条任务。
预期：`D:\andy_test\data\baymax.db` 生成；仓库目录 `data/` 不变；能力目录播种到 `D:\andy_test\capabilities`。
失败定位：`python -c "import config;print(config.paths_report())"`。

### 场景 B：三线任务

**AC-05 新建与即时刷新** ✅
步骤：学习页点“新建”→ 填“软考真题一套”、优先级高、勾截止选今天 21:00 → 保存。
预期：列表立即出现该行，进度 0%、状态“待办”；“今日到期”+1；`tasks` 表新增 1 行。
失败定位：`SELECT * FROM tasks ORDER BY id DESC LIMIT 3;`

**AC-06 状态与进度** ✅
步骤：选中该任务 → 点“开始” → 再点“完成”。
预期：状态依次“进行中”→“已完成”；“进行中”计数先 +1 后 -1；完成后默认列表消失，勾“显示已完成”可见；`task_events` 多两条。
失败定位：`SELECT task_id,event_type,ts FROM task_events ORDER BY id DESC LIMIT 5;`

**AC-07 重复创建防护** ✅
步骤：同领域再建一条同名未完成任务。
预期：不新增行，界面提示已存在；`tasks` 总数不变。
失败定位：`SELECT COUNT(*) FROM tasks WHERE title='软考真题一套' AND status!='done';`

**AC-08 对话建任务 + 权限确认** ✅
步骤：对话输入“明天下午三点前把实验报告写完，帮我建个任务”。
预期：弹出权限确认（写入本地数据），参数里能看到标题与 `due_at`；“允许”后气泡回报，任务出现在“学习”页且截止为明天 15:00；`audit_log` 新增一条 `decision` 为 `confirm`（或 `auto`）、`executed=1`。
失败定位：`SELECT tool,permission,decision,executed FROM audit_log ORDER BY id DESC LIMIT 3;`
注意：模型偶发漏填 `due_at`（`glm-4-flash` 已知波动），重说一次通常正常。

### 场景 C：提醒

**AC-09 一次性提醒到点** ✅
步骤：提醒页“新建”→ 内容“喝水”、一次性、设为 1 分钟后 → 保存。
预期：列表显示“下次”时间；到点弹浮层并（若开朗读）播报；`last_fired_at` 有值，`enabled` 变 0。
失败定位：`SELECT content,next_fire_at,last_fired_at,enabled FROM reminders ORDER BY id DESC LIMIT 3;`
注意：心跳 30 秒一次，最多晚 30 秒；程序关着不响。

**AC-10 每天提醒与停用** ✅
步骤：建“每天 22:30 收拾书包”→ 点“停用”→ 点“测试”→ 再“启用”。
预期：停用后 `enabled=0` 且到点不弹；“测试”无论启停都立即弹一次且不改“下次”；启用后恢复。
失败定位：同上 SQL 看 `enabled/next_fire_at`。

**AC-11 启动补发** ⚠️（需构造）
步骤：建一条“2 分钟前”的一次性提醒（可先停用程序），再启动。
预期：启动后补发一次，浮层提示“刚到点”；不重复弹第二次。
失败定位：`missed_count` 与 `last_fired_at`。

### 场景 D：对话与工具

**AC-12 本地时间问答** ✅
步骤：依次问“今天星期几”“今天几号”“现在几点”。
预期：三条都即时回答且不触发工具调用（气泡旁无“正在调用”）；答案与系统时间一致。
失败定位：`logs/baymax.log` 搜 `round=`，应无新工具调用记录。

**AC-13 查询类不误伤** ✅
步骤：问“我设了哪些提醒”。
预期：直接列出提醒，不出现“没写进系统”的假报喜提示。
失败定位：`chat_events` 最后两条内容。

**AC-14 工具链与进度** ✅
步骤：问“帮我看下这周还有什么没做完，再给我今天的安排”。
预期：连续调用 `task_list` + `overview_today`，气泡显示进度；回答包含未完成任务与今日四项；`audit_log` 有两条 `read` 记录。
失败定位：`SELECT tool,decision FROM audit_log ORDER BY id DESC LIMIT 4;`

**AC-15 停止生成** ✅
步骤：问一个长回答（“给我讲讲这周怎么安排”），生成中点“停止”。
预期：立即停字，已生成内容保留；下一轮对话正常；事件流/轨迹里这一轮的 `done` 带 `cancelled=true`，且不落半截事实。
失败定位：`logs/*.jsonl` 最后一条 `done` 的 `cancelled` 字段。

### 场景 E：记忆

**AC-16 记忆写入与分类** ✅
步骤：对话说“我改主意了，以后晚上十点后别提醒我”。
预期：记忆页新增/更新一条，类别“人的偏好”，来源“规则抽取”或“模型抽取”，置信 0.8±；旧值若存在则进“历史”，状态 `superseded`。
失败定位：`SELECT predicate,object,block,status FROM semantic_facts ORDER BY id DESC LIMIT 5;`

**AC-17 面板改值与历史** ✅
步骤：记忆页选一条 → “编辑”改类别为“协作规则”、置信 0.95 → 保存 → 点“历史”。
预期：列表立即反映；历史里能看到改前改后与时间；对话再问相关事实时按新值回答。
失败定位：`SELECT * FROM memory_revisions ORDER BY id DESC LIMIT 3;`

**AC-18 停用与不注入** ✅
步骤：把一条记忆“停用”，再问它相关的问题。
预期：状态变“停用”；回答不再引用该事实（可能说“没记到”）。
失败定位：`semantic_facts.status`。

### 场景 F：知识

**AC-19 导入与去重** ✅
步骤：知识页选“软考”→“导入文档”选一个 PDF/DOCX/MD → 再导入同一文件一次。
预期：第一次出现 1 行，片段数 >0；第二次提示已存在，文档数不变；`knowledge_chunks` 片段按 520/80 切分。
失败定位：`SELECT title,space,chars FROM knowledge_docs;` `SELECT doc_id,COUNT(*) FROM knowledge_chunks GROUP BY doc_id;`

**AC-20 引用可核对** ✅
步骤：问文档里的一个概念（如“关键路径是什么”）。
预期：回答带 `[文档#片段]`；点“查看片段”能看到对应原文；`audit_log` 无写入记录（只读检索）。
失败定位：`logs/baymax.log` 搜 `knowledge`。

**AC-21 扫描件与坏文件** ✅
步骤：导入一份无文字层的扫描 PDF。
预期：明确提示“没有抽取到可读文字”，不生成空文档、不崩窗口。
失败定位：界面提示文本；`knowledge_docs` 应有 0 行新增。

### 场景 G：例程与能力

**AC-22 例程预览与收下** ✅
步骤（二选一）：
- 对话里说“给我看看早间简报”（模型会调 `routine_run`），弹预览；
- 或命令行直接验证：`python -c "from core import routine,capabilities;r=routine.build(capabilities.recipe('morning_brief'));print(r['text'][:120])"`。
预期：弹“例程预览”，正文为任务+提醒概览；“稍后再看”只关窗，“收下”才进对话；收下后 `routine_runs` 当天该 name 有 1 行。
失败定位：`SELECT * FROM routine_runs ORDER BY fired_at DESC LIMIT 3;`
注意：能力页只有“刷新/启用禁用/读取技能/打开目录”四个按钮，**没有“手动运行”**；手动触发走对话或上面的命令。

**AC-23 安静时段** ✅
步骤（不用改配置，直接验逻辑）：
```powershell
python -c "import sys;sys.stdout.reconfigure(encoding='utf-8');from core import routine;from datetime import datetime;n=datetime.now();print('in_quiet',routine.in_quiet(n,'00:00-23:59'));print('end',routine.quiet_end(n,'00:00-23:59'))"
```
预期：`in_quiet True`；`end` 为今天 `23:59`。跨午夜再验一次 `routine.in_quiet(datetime(2026,1,1,1,0),'23:00-07:30')` 应为 True。
再看真实跳过：`python -c "from core import routine;print(routine.run('morning_brief'))"`，非 08:00 前后应返回 `skip=True, reason='未到时间（08:00）'`。
失败定位：返回字典的 `reason`。**注意**：跳过原因写的是 debug 日志，`LOG_LEVEL=INFO` 时看不到，别在 `baymax.log` 里找“安静时段”。

**AC-24 能力页与审计闭环** ✅
步骤：能力页“刷新” → 看四类清单（MCP 0、技能 1、配方 3、插件 1）→ 点“读技能”→ 看下方审计表。
预期：清单与 `capabilities/` 目录一致；读技能弹出/打印技能正文；审计表出现刚才的 `skill_read`，`决定=allow`；顶部“未确认执行 0”。
失败定位：`SELECT tool,decision,executed FROM audit_log ORDER BY id DESC LIMIT 5;`

**AC-25 能力启停** ✅
步骤：把 `deadline_watch` 点“禁用” → 刷新 → 再“启用”。
预期：状态列切换；`capabilities_state.json` 出现对应布尔；禁用期间例程不跑。
失败定位：`type capabilities\capabilities_state.json`。

### 场景 H：权限与审计

**AC-26 拒绝即不执行** ✅
步骤：对话说“帮我建个任务：测试拒绝，明天交”。
预期：弹出权限确认（写入本地数据），点“拒绝”后：任务没有创建（`tasks` 无该行）；气泡说明未执行；`audit_log` 该条 `decision=deny`、`executed=0`。
失败定位：`SELECT tool,decision,executed FROM audit_log ORDER BY id DESC LIMIT 2;`
说明：任务删除只走界面按钮，没有 `task_delete` 工具，所以别用“删任务”来验闸门。

**AC-27 参数脱敏** ✅
步骤：
```powershell
python -c "import sys;sys.stdout.reconfigure(encoding='utf-8');from core import audit;print(audit.redact({'api_key':'sk-123456','q':'x'*300}))"
```
预期：输出 `{'api_key': '****', 'q': 'xxx…'}`——`api_key` 变成四个星号；300 字的 `q` 被截到 120 字加省略号；整体不超过 500 字。再去 `audit_log.args_digest` 里搜 `sk-`，应搜不到原文。
失败定位：上面命令的输出；`SELECT args_digest FROM audit_log WHERE args_digest LIKE '%sk-%';` 应为 0 行。

### 场景 I：语音

**AC-28 语种与音色独立** ✅
步骤：输入区点“语种/音色”→ 语种选 `en-GB`、音色选 `zh-CN` → 保存 → 发一句中文。
预期：文字回答为英文（语种生效）；朗读用中文音色（音色生效），保存时只提示“可能不自然”不阻止；两个下拉互不重置。
失败定位：`logs/baymax.log` 搜 `voice`、`language`。

**AC-29 语音输入** ✅（需麦克风）
步骤：点“语音输入”→ 说“明天早上八点提醒我交周报”→ 再点一次结束。
预期：过程中出现临时文字；结束后整句进输入框且**未自动发送**；手动发送后能建提醒。
失败定位：`ASR` 相关日志；`models/vosk-model-small-cn-0.22` 是否存在。

**AC-30 整段播报** ✅
步骤：勾选“朗读”→ 问一个 3 句以上的问题。
预期：文字全部出完后才开始播；只播一次，不逐句起播；超过 240 字在句号处截断。
失败定位：`logs/tts/` 下每次只新增 1 个音频文件。

### 场景 J：打包与分发

**AC-31 打包冒烟** ✅
步骤：`pwsh packaging\build.ps1` → `python scripts\smoke_package.py`。
预期：10/10 PASS；`dist\Andy` 189.6 MB；`--selftest` 8.3 秒退出；临时 `ANDY_HOME` 下生成 `data/logs/capabilities`，exe 目录无新增。
失败定位：`scripts/smoke_package.py` 的失败项名；缺 DLL 时看 `packaging/README.md` 的 `Library\bin` 一节。

**AC-32 静态依赖** ✅
步骤：`python scripts\check_package_deps.py`。
预期：解析 245 个 PE；6 个 `api-ms-win-*` API Set 全部可解析；输出 `[PASS]`。
失败定位：输出里列出的“既不在包内、也不在系统目录”的 DLL。

---

## 9. 已知限制（验收时不要当缺陷）

1. 打包产物**没在无 Python 的干净 Windows 上真机跑过**；只做了静态依赖 + 最小 PATH 自检。
2. 包未签名，SmartScreen 提示“未知发布者”。
3. `desktop_click` 需装 `uiautomation`，当前明确不可用。
4. 浏览器不执行 JS，SPA/需登录页面抽不到正文；截图依赖本机 Edge/Chrome。
5. 远程 MCP（HTTP/SSE）未实现；MCP 工具描述来自外部 server，只可信 server + 逐次确认兜底。
6. 知识检索是关键词覆盖度，不是向量召回；扫描版 PDF 无 OCR；引用只到片段级，无页码。
7. 提醒依赖进程心跳，程序关着不响，精度 30 秒；关机提醒未做。
8. 单用户、单写锁、无多设备同步；换电脑要迁 `data/baymax.db`。
9. 语音输入是离线小模型，嘈杂环境与口音识别率下降；跨语言朗读音质未逐个主观评分。
10. 例程 60 秒 tick、关程序不跑；当天按 name 去重，改配方不会当天重跑。

---

## 10. UI/UX 精修落地记录

按 `ui-design-showcase.html` 精修稿实现，原则是**只改呈现，不动结构、工具契约与权限行为**。

### 10.1 已落地

| 区域 | 改动 |
|---|---|
| 顶部 | 品牌标识 37px、日期白底 pill；三张统计卡数值 31px/700，“进行中”主色描边 + 浅绿渐变 + “当前焦点”角标；下方一行浅绿提示 |
| 左栏 | 七个页签加 14px 线性图标，选中态下划线 + 浅绿渐隐；表格行高 38、斑马纹、单行省略 + hover 显示完整文本 |
| 任务表 | 进度列“细进度条 + 百分比”，状态列彩色胶囊；截止列固定 `MM-DD HH:MM`，完整时间进 ToolTip |
| 对话区 | 助手气泡左侧 4px 主色条 + “Andy” + `HH:MM · function calling`；用户气泡浅绿右对齐；工具执行中一行工具名 + 三点呼吸 + 3px 进度条 |
| 空状态 | 任务/提醒/记忆/知识/能力各有图标、灰字说明和主按钮；空对话显示 3 张示例问题卡，点击只填输入框不自动发送 |
| 输入区 | 语音、朗读、语种/音色、发送全部换成线性图标；录音/播报用状态胶囊表达 |
| 权限 | 自定义中文对话框“允许这次 / 不允许”，默认焦点与回车均落在“不允许”，参数 `****`，级别色标；MCP 确认同构 |
| 反馈 | 右下角浅色三态 Toast（成功/失败/信息），2 秒淡出；失败不再弹窗打断 |
| 能力页 | 说明与版本拆两行；权限用四色标签（读灰 / 写蓝 / 执行橙 / 网络紫） |

明确不做：暗色模式。

### 10.2 验证方式

- `scripts/shots_all_ui.py` 生成 14 张界面截图（7 页 + 6 个弹窗 + 权限弹窗），逐张目检。
- `logs/_empty_ui.py` 用临时空库截空状态与 Toast。
- `logs/_ui_behavior_check.py` 核对三件事：默认拒绝、示例卡只填不发、Toast 类型正确。

---

## 附录 A 术语

| 术语 | 含义 |
|---|---|
| 三线 | 学习 / 工作 / 生活三个任务域 |
| 记忆块 | 五类记忆分类：身份、人的偏好、项目、阶段事件、协作规则 |
| 例程 | 定时主动生成的简报/盯防/面试提醒，先预览再进对话 |
| 能力目录 | `capabilities/` 下四类可插拔资源：mcp / skills / recipes / plugins |
| 闸门 | `core/permissions.py` 的统一权限判定 |
| 假报喜 | 模型声称已写入但数据库没有对应记录 |
| 安静时段 | 例程不打扰的时间窗，支持跨午夜 |

## 附录 B 文件地图（改代码先看这里）

| 关心的事 | 文件 |
|---|---|
| 路径、上限、provider、权限默认值 | `config.py` |
| 建表与迁移 | `core/db.py` |
| 任务、提醒 | `core/tasks.py`、`core/scheduler.py` |
| 日程聚合（今天/明天/本周） | `core/agenda.py` |
| 记忆、检索 | `core/memory.py`、`core/embedding.py` |
| 知识空间 | `core/rag.py` |
| 对话与工具循环 | `core/brain.py`、`core/agent_runtime.py` |
| 18 个工具契约 | `core/tools.py` |
| 权限、审计 | `core/permissions.py`、`core/audit.py` |
| 联网、桌面 | `core/browser.py`、`core/desktop_ops.py` |
| 例程、能力 | `core/routine.py`、`core/capabilities.py` |
| 模型层 | `core/llm.py` |
| 界面、弹窗 | `desktop/main_window.py`、`desktop/wizard.py`、`desktop/theme.py` |
| 打包 | `packaging/andy.spec`、`packaging/build.ps1` |

## 附录 C 复现命令

```powershell
cd D:\my_project\PythonProject\Baymax_pro
$py = "D:\prgramf\Anaconda3\envs\baymax\python.exe"

& $py -m pytest tests -q                  # 192 passed
& $py scripts\functional_audit.py         # 67/67
& $py scripts\task_eval.py                # 19/19（真调模型）
& $py scripts\chat_flow.py                # 4/4
& $py scripts\memory_blocks_eval.py       # 3/3
& $py scripts\smoke_gui.py                # PASS + 截图
& $py main.py --selftest                  # 17 项 OK
& $py scripts\check_package_deps.py       # PASS
& $py scripts\smoke_package.py            # 10/10
& $py scripts\shots_all_ui.py             # 刷新桌面截图
```
