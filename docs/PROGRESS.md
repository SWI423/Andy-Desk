# Andy（Baymax_pro）开发进度表

> 任务编号与 `docs/WBS.md` 对齐；需求见 `docs/PRD.md`；记忆层决策见 `docs/MEMORY_DESIGN.md`；本轮测试与缺陷明细见 **`docs/TEST_REPORT.md`**；**换窗口/换人接手先读 `docs/HANDOVER.md`**。
> 项目路径：`D:\my_project\PythonProject\Baymax_pro`；运行环境：conda `baymax`（Python 3.10.21）。

---

## 一、当前结论

**Phase 2、Phase 3 全部落地：五级权限闸门 + 脱敏审计、只读浏览器、桌面有限操作、四 provider 模型层与兜底、三类定时例程、路径解耦、能力目录与能力页、首次向导、PyInstaller onedir 打包。**
当前基线：**单测 192 项全过、离线功能审计 67/67、任务评测 19/19、11 轮多轮对话 4/4、GUI 冒烟 PASS、17 模块自检全 OK、打包冒烟 10/10（189.6 MB，8.3 秒退出）**。

Phase 0 的运行时骨架和 Phase 1 的个人大脑也已完成：五类记忆块、改值历史、记忆面板、四个知识空间、三类检索评测、一页周复盘都已落地并验证。

记忆检索是这轮的重点：换说法问旧事，第一条就命中的比例从 **70% 提到 100%**；top3 里无关内容的平均条数从 **0.7 降到 0.1**。

本轮还补了四块扩展能力：**stdio MCP 客户端**（配置化接外部工具，带读写权限门）、**TTS 整段语音播报**（edge-tts 为主、Windows SAPI 兜底）、**语种/音色分离设置**（六套音色，回复语种七档单独选，朗读音色默认跟随语种、也可单独指定；选英文语种后中文提问也用英文回答）和**离线语音输入**（Vosk 中文小模型 + sounddevice，说完转文字进输入框，不自动发送）。

需要说清楚的边界：主评测是 10 个问句、24 条合成语料，扩展复核是 15 个问句、39 条语料（两套都满分）；仍不等于真实聊天永远不错。长时间挂机、关机提醒、多用户、远程 MCP 仍未验证/未实现；ASR 用中文合成音验证了模型与识别链路，但还没用真人麦克风做端到端复测。打包只在当前这台 Windows 上冒烟，没在无 Python 的干净机器验证；浏览器是正则抽正文、不执行 JS；`desktop_click` 未装 `uiautomation` 时明确不可用。

---

## 二、里程碑总览

| 里程碑 | 范围 | 状态 | 完成度 |
|---|---|---|---|
| MVP | M1-M12（14 项） | 🟢 功能就绪，可试用 | 100%（14/14） |
| 质量加固 Q1 | 测试体系 + 缺陷修复 + 记忆/任务可靠性 | 🟢 本轮完成 | 100% |
| V1.0 | S1-S7 | 🟡 部分完成（S1 MCP、S3 TTS） | 29%（2/7） |
| Phase 2 | P2-1～P2-6 权限/审计/浏览/桌面/模型/例程 | 🟢 完成并验证 | 100%（6/6） |
| Phase 3 | P3-1～P3-6 路径/能力目录/能力页/打包/向导/冒烟 | 🟢 完成并验证（干净机器未验） | 100%（6/6） |
| V2.0 | C1-C4 | ⚪ 未开始 | 0% |

---

## 三、本轮我们完成了什么（大白话版）

### 1. 从“跑个冒烟”升级成三层测试

以前只有“能不能启动、能不能聊一句”的冒烟脚本；这轮补了三层，出了问题能定位到具体模块：

- **离线功能审计**：不连模型、不花钱，50 项检查把数据库、任务、提醒、工具、上下文、调度全部过一遍。
- **真实模型评测**：18 个任务场景、11 轮连续对话，真调 `glm-4-flash`，检查“说的事有没有真的写进库”。
- **记忆专项评测**：24 条带时间的语料 + 8 条噪声 + 10 个换说法问句，量 R@1、R@3、MRR 和噪声。

这些脚本都可重复跑，全部使用独立测试库，不碰正式数据：

```powershell
python scripts\functional_audit.py   # 50 项离线检查
python scripts\memory_eval.py        # 记忆检索评测（会调 embedding）
python scripts\task_eval.py          # 任务场景评测（会调模型）
python scripts\chat_flow.py          # 11 轮连续对话
```

### 2. 修掉 23 个真问题，重点是“假办好”

最严重的一类不是报错，而是**嘴上说办好了、库里什么都没有**。例如多轮聊天里说“明天下午两点提醒我”，Andy 回“已设置”，但提醒表是空的。

现在加了三道保险：

1. 动作意图明确时，首轮就锁定对应工具；
2. 回复声称“已设置/已记下/已标记”，但本轮没有任何成功写操作 → **丢掉多轮历史，只带当前这句话重试**；
3. 重试仍不调工具 → 如实说“没写进系统，请再说一次”，不再骗用户。

另外修了：截止时间解析失败却静默丢、同一任务重复建、拆解子步骤继承父截止导致“今日到期”虚增、长期记忆工具字段名写错永远存不进去、问句被反写成事实、提醒只给日期不追问钟点、错过 2 小时却记 0 次、界面未完成计数把已完成算进去、提醒开关空选崩溃等。完整清单（现象/根因/修法/验证）在 `docs/TEST_REPORT.md`。

### 3. 记忆机制：从“能搜”到“搜得准、搜得干净”

用通俗的话说，改了三件事：

- **只记该记的**：用户原话才参与召回，Andy 自己的复述不再抢排名；“我对花生过敏”能正确抽出“花生”，问“我是不是过敏”不会再写一条假事实。
- **该中的排前面**：排序从“按名次融合”改成“语义分为主，名次和时间只做小幅修正”；再加主题加权——问健康就优先健康那条，问吃饭就优先过敏那条。问“今天状态”不会再被“今天天气不错”压住。
- **不该中的别进来**：加了语义门槛和近义去重，top3 里无关内容的平均条数从 0.7 降到 0.1。

同时修了小语料冷启动（只有 3 条记忆时也能召回）、最近高分误杀老记忆、称呼被 12 条偏好挤掉等问题。

### 4. 任务完成更准、更省事

- 拆任务最多 6 步，子步骤不再继承父任务的截止时间，不会把“今日到期”算多。
- 建任务重复会识别出来，不再一问两遍出现两条。
- 截止时间看不懂会明确让用户补，不假装记好。
- 只说“明天提醒我”会追问几点，不让模型自己编 09:00。
- 说“做到一半”只报进度时，任务会自动从“待办”转“进行中”，不再出现“进度 50% 还是待办”。
- 同一轮里重复调同一个工具会跳过，避免重复写库。
- 用“那个答辩的活儿”这类别名找任务，匹配到多条会反问编号，不会闷头改错一条。

### 5. 界面小修

- “未完成 N 项”不再把已完成算进去。
- 提醒页没选中就点开关，给提示而不是崩溃。
- 补发提醒文案不再出现“补发：启动时补发提醒”这种重复前缀。

### 5.1 桌面改成左右分列气泡（2026-11-28）

按参考图把桌面从“整块文本聊天框”改成卡片式布局，不追求一比一还原，颜色保持浅绿：

- `desktop/main_window.py`：新增 `MessageBubble` 与 `ChatView`，不再用 `QTextBrowser` 拼 HTML。用户消息右对齐浅绿气泡，Andy 消息左对齐白底卡片并带绿色左边线，提醒/错误居中浅黄提示条。
- Andy 气泡最宽约聊天区 82%、最窄约 72%，用户气泡最宽约 68%；流式回复逐块追加到同一个 Andy 气泡，不会一句一个框。
- 顶部品牌栏：圆形 A logo、Andy、学习·工作·生活助手、右侧本机日期；右侧对话卡片加“● 在线 · 可调用工具”徽标。
- 左侧新增今日到期/进行中/待提醒三张统计卡，数据来自 `tasks.today_overview()`；下面仍是三线看板与任务表。
- 底部快捷按钮改成浅绿 pill，输入区改成圆角 composer；语音输入、朗读、语种/音色、发送都在同一行，下面补一行 Enter 发送提示。
- `desktop/theme.py` 整体换成浅绿主题：背景 `#edf6f0`、白卡 16px 圆角、主色 `#2f7d62`、用户气泡 `#e7f5ed`、Andy 气泡白底 + `#62b394` 左边线。
- `scripts/smoke_gui.py` 改用 `ChatView.plain_text()` 读取聊天快照，不再调用旧 `QTextBrowser.toPlainText()`。

验证：`python main.py --selftest` 11 项健康检查全 OK；`python scripts/smoke_gui.py` PASS（建任务 → 对话 → 工具结果 → 提醒 → 截图，并断言没有残留“正在思考”）；`pytest tests -q` 95 passed。README 两张截图已换成新版布局。

### 5.2 Phase 0 运行时骨架（2026-11-28）

先把 UI 和 Agent 循环拆开，后面加记忆、知识、浏览器不用两边同时改：

- `core/agent_runtime.py`：定义 `text_delta / tool_start / tool_result / approval_request / done / error` 六类事件；桌面 `ChatWorker` 与 CLI 都只消费事件，不再各自调 `brain.ask_baymax`。
- `core/brain.py`：新增可选 `on_event` 与 `should_stop`；流式片段转 `text_delta`，工具执行前后转 `tool_start/tool_result`，MCP 写入前转 `approval_request`；用户停止抛 `TurnCancelled`，保留已流出的文字，`done` 标 `cancelled`。
- `core/trajectory.py`：每轮写 `logs/trajectory.jsonl`，含输入、事件、工具参数/结果摘要、上下文摘要、耗时；`read_trajectory(turn_id)` 可回放一轮。
- 桌面：`ChatWorker` 改成事件线程；右侧新增工具进度条（正在查任务/正在写入/等待确认），输入区新增“停止”按钮；`done` 统一补写硬拦截/工具结果/流式结尾，空占位气泡会被移除。
- CLI：新增事件打印（工具开始/结果、等待确认、错误、`turn_id` 与耗时），硬拦截的 `done.reply` 也会打印。

验证：`pytest tests -q` 95 passed（新增 `test_agent_runtime.py` 4 项）；`main.py --selftest` 11 项 OK；`smoke_gui.py` PASS（并断言没有残留“正在思考”）；真实提醒链路事件顺序为 `turn_start → tool_start → tool_result → done → turn_end`，轨迹 5 条；`main.py --cli` 输入“现在几点”能直接打印本地时间并给出 `turn_id`；窗口级停止实测：生成 1.8 秒后点“停止”，`done.cancelled=true`、没有空白气泡、停止按钮自动隐藏。

### 5.3 Phase 1 个人大脑（2026-11-29）

这轮把“记什么、怎么改、怎么查、怎么复盘”补成闭环，而不是只往库里塞几行事实：

- **五类记忆块**：`semantic_facts` 新增 `block/source/status/valid_from/valid_to/superseded_by`。身份（persona）、稳定偏好/健康/习惯（human）、项目（projects）、考试/截止等阶段节点（episodic）、协作规则（procedural）分开；旧库在 `init_db()` 时自动 `ALTER TABLE` 并按 predicate 回填，不改原有内容。
- **改值不静默覆盖**：`memory_revisions` 记录新旧值、置信度、时间与原因（merge/replace/user_edit）。`replace=true` 时旧记录标 `superseded`、写 `valid_to`，新值单独一行；`memory_save` 工具也支持 `block/replace`。
- **每日 consolidation**：`consolidate()` 合并同块同 predicate 的完全重复条目、补齐 `valid_from/valid_to`；`consolidate_if_due()` 每天最多跑一次，正常对话结束时触发。
- **记忆面板**：左侧新增“记忆”页，可按五类与状态筛选，显示内容/类别/来源·置信/更新时间/状态；支持编辑、停用/启用、查看历史、永久删除。旧值在“历史”里能看到“什么时候从什么改成了什么”。
- **知识空间**：`core/rag.py` 从占位实现为文档库，按“软考/求职/Baymax/课程”分空间；支持 PDF（pypdf）、DOCX（python-docx）、MD、TXT 导入与同路径增量更新，同空间相同内容自动跳过。切块后存 `knowledge_docs/knowledge_chunks`，回答上下文自动注入 `[文档#片段]` 来源。
- **知识面板**：左侧新增“知识”页，可切换空间、批量导入、查看片段、删除文档。
- **检索评测**：`scripts/memory_blocks_eval.py` 用独立临时库跑“稳定块/时间变化”“冲突事实”“跨文档引用”三类用例，结果写入 `docs/MEMORY_BLOCK_EVAL.md`；失败会单独列样例。
- **周复盘**：`core/review.py` 汇总本周新建/完成、完成率、逾期、提醒错过、记忆变化；`scripts/weekly_review.py` 写 `docs/weekly_review_<日期>.md`；对话里问“这周怎么样”会走 `weekly_review` 工具。

验证：`pytest tests -q` **106 passed**（新增记忆块 5 项、知识空间 5 项、周复盘 1 项）；`functional_audit.py` **50/50**；`memory_blocks_eval.py` **3/3 PASS**；`smoke_gui.py` PASS；`main.py --selftest` 11 项 OK。真实库迁移后 1 条 `name` 事实正确落到 `persona`，未丢失。知识导入实测 MD/DOCX/PDF 均可抽到片段；PDF 只支持有文字层的文件，扫描件没有 OCR。

**边界**：知识检索目前是本地关键词打分，不调 embedding（离线可用、零延迟成本，但跨句同义改写召回弱）；记忆块按 predicate 规则归类，未知 predicate 默认 `human`，需要时可在面板手动改。

### 5.4 Phase 2 受控执行（2026-11-29）

先解决“模型能不能动手”而不是“动手多不多”：所有写、执行、联网动作都要经过同一个闸门，并且留痕。

- **权限分级（P2-1）**：`core/permissions.py` 定义 `read/write_local/execute/network/account` 五级；默认 `read=allow、write_local=confirm、execute=confirm、network=confirm、account=deny`，可用 `PERMISSION_POLICY=execute=allow,...` 覆盖。`request()` 只判定不写库，返回 `allow/confirm/deny/auto/missing`；没有确认通道时 `missing` 并拒绝执行。`APPROVAL_MODE=ask|auto` 区分“真人确认”和“受信任自动化”。
- **审计（P2-2）**：新表 `audit_log`，字段含 `ts/turn_id/user/source/tool/permission/args_digest/decision/executed/ok/error/duration_ms`。`redact()` 把 `api_key/token/secret/password/authorization/cookie/session/credential` 打码为 `****`，单值截 120 字、整条截 500 字；`stats()` 的 `unapproved_executed` 专门检查“拒绝却执行了”的脏数据，当前恒为 0。
- **只读浏览器（P2-3）**：`core/browser.py` 默认白名单 9 个域名；`check_url` 校验协议、域名后缀、DNS 解析后的私有/回环地址；`_http_get` 手动跟最多 3 次重定向且每跳重新过白名单；正文用正则去脚本样式、按块换行、压重复行；有查询词时按段落覆盖度挑选并用【】高亮；截图调用本机 Edge/Chrome 的 `--headless=new`，找不到就明确报错。每次读取写 `logs/browser.jsonl`。
- **桌面有限操作（P2-4）**：`core/desktop_ops.py` 只允许 9 个固定应用（notepad/calculator/explorer/paint/cmd/edge/chrome/vscode/taskmgr），用 `shutil.which` + Program Files 兜底，`Popen` 不走 shell；窗口列表用 `EnumWindows` 只读标题；截图用 `ImageGrab` 存 `logs/desktop_*.png`；`focus_window` 只置顶；`click_control` 必须窗口标题 + 控件名，依赖 `uiautomation`，没装返回“不可用”，**不按坐标兜底**。
- **模型层（P2-5）**：`core/llm.py` 支持 `zhipu/openai/ollama/lmstudio` 四种 OpenAI 兼容 provider；本地 provider 只需 base_url，不要 Key；`client()` 复用连接；`switch_to_fallback()` 只在首次失败时切一次并标记 `degraded`；`brain._stream_once` 调模型失败时切兜底再试一次。
- **定时例程（P2-6）**：`core/routine.py` 从 `capabilities/recipes/*.yaml` 读配方；`parse_quiet("23:00-07:30")` 支持跨午夜；`due_now` 支持 `daily at + limit_minutes` 与 `interval every_minutes start-end`；`build()` 三类：概览、24 小时内截止（没压力就 skip）、3 天内面试（没有就 skip）；`run()` 遵守安静时段与当天去重并写 `routine_runs`；`RoutineRunner` 每 60 秒检查，桌面先弹 `RoutineDialog` 预览，点“收下”才进对话。
- **接入**：17 个工具全部登记 `TOOL_PERMISSIONS`；`brain.run_calls` 顺序为 `tool_start → 重复调用判定 → approval_request → permissions.request() → 执行/拒绝 → 审计`；`desktop/main_window.py` 增加“能力”页、权限确认弹窗、例程预览、`ApprovalBridge`/`RoutineBridge`，后台线程的确认经信号回主线程。

验证：`pytest tests -q` **192 passed**（Phase 2 新增权限 11、审计 8、浏览器 12、桌面 9、例程 18 项）；`functional_audit.py` **67/67**；`task_eval.py` 19/19（首次跑有 1 次模型没填 `due_at`，隔离复测 2/2、二次全量 19/19）；`chat_flow.py` 4/4；`smoke_gui.py` PASS。

**边界**：确认弹窗会打断多步写操作，连续写要在“安全”和“顺滑”之间取舍；浏览器是正则抽正文、不执行 JS；`desktop_click` 未安装 `uiautomation` 时不可用；账号级能力只留了拒绝位，没有真实支付/登录工具。

### 5.5 Phase 3 打包与扩展（2026-11-29）

把“换台电脑还能不能用、加能力要不要重新打包”补上。

- **路径解耦（P3-1）**：`config.py` 区分 `APP_DIR`（源码=仓库根，打包=exe 目录）与 `USER_DATA_DIR`（`ANDY_HOME` 或打包时 `%LOCALAPPDATA%\Andy`，源码时仍是仓库根）；先读程序目录 `.env`，再读用户目录 `.env` 且覆盖；`migrate_legacy_data()` 只复制不删除，已有同名文件跳过；`paths_report()` 供启动日志与向导展示。
- **能力目录（P3-2）**：`USER_DATA_DIR/capabilities/{mcp,skills,recipes,plugins}`；首次播种 3 个配方、示例技能“复习冲刺”、示例插件 `example_plugin`；启停写 `capabilities_state.json`；`skill_catalog()` 只注入一行式目录（≤12 条/900 字），`read_skill()` 校验名字并限制 realpath 在 skills 根内；插件只校验 `api_version==1`，不兼容标错误并禁用，不执行代码。
- **能力页（P3-3）**：表格列出类型/名称/说明/权限/状态/错误，支持启用禁用、读技能、打开目录；下方显示最近 15 条审计与 `total/auto/confirm/deny/未确认执行` 计数。
- **打包（P3-4）**：`packaging/andy.spec`（onedir、windowed）+ `packaging/build.ps1`；关键修复是 conda 的 `Library\bin\*.dll` 必须一起收：缺 `sqlite3.dll` 会 `DLL load failed while importing _sqlite3`，缺 `libssl-3-x64.dll`/`libcrypto-3-x64.dll` 会卡在 Windows“缺少 DLL”对话框、表现为启动无响应且没有日志。
- **首次向导（P3-5）**：`desktop/wizard.py` 三步（provider/base_url/model/api_key + 测试连接 → 数据目录展示与打开 → 麦克风检测/扬声器试听）；`save_env()` 合并写入 `USER_DATA_DIR/.env` 并保留已有键；`needs_setup()` 判断缺 Key 或无用户名；`--setup` 走同一向导，`--selftest` 不弹。
- **打包冒烟（P3-6）**：`scripts/smoke_package.py` 用临时 `ANDY_HOME` 启动 `Andy.exe --selftest`，核对数据库/日志/截图/能力目录都落在临时目录、没有写回 exe 目录、日志里 17 个模块全 OK。

验证：`pytest` 新增能力 12、路径 7、模型 9 项（合计 192）；`scripts/smoke_package.py` **10/10 PASS**，产物 **189.6 MB**、自检 **8.3 秒**退出；`main.py --selftest` 17 项全 OK；能力页/例程预览/向导截图已生成到 `docs/images/`。

**边界**：打包只在当前 Windows 机器冒烟，**没在“从未装 Python”的干净机器验证**；包未签名；Vosk 模型不随包分发；`desktop_click` 仍需额外装 `uiautomation`。

### 7. MCP 客户端框架

以前接一个外部能力就要改 `core/tools.py` 再重启；现在加服务只改配置：

- `core/mcp_client.py`：自己实现 stdio JSON-RPC 2.0，不依赖第三方 `mcp` 包；负责启动子进程、`initialize` 握手、`tools/list` 分页发现、`tools/call` 调用、超时和 stderr 留存。
- `MCPManager`：读 `mcp_servers.json`，把每个工具改成 `mcp__<server>__<tool>`，转成 OpenAI function schema，和内置工具合并；单个 server 失败只记录、不影响其他。
- 权限门：只读工具（`readOnlyHint=true`）直接放行；写入工具要 `MCP_ALLOW_WRITE=1` + server 配置 `allow_write=true` + 每次确认，缺一项就拒绝。
- `scripts/mcp_demo_server.py`：只用标准库的 demo，提供 `echo` / `now` / `write_note`，用来验证链路。
- 主入口启动时拉起所有 server，退出时关闭；窗口里写入确认通过信号切回主线程弹框，避免后台线程直接开 Qt 对话框。

真实集成验证：demo 1 个 server、3 个工具；`tools.get_tools()` 暴露内置 8 + MCP 3；`call_tool("mcp__demo__echo")` 返回 `echo: 路由成功`；`write_note` 确认后写入成功。

### 8. 语音播报与语种/音色分离

- `core/voice.py`：先清洗文本（去代码块、链接、Markdown 符号、emoji，超 240 字按句截断），再合成播放。
- 合成优先 edge-tts。回复语种和朗读音色拆成两套设置：`language_mode` 管回复语言（`auto/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK`），`voice_mode` 管嗓子（`follow/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK/sapi`）。默认音色 `follow` 跟随语种；手动选到跨语言组合时界面提示“可能不自然”，但不阻止保存。失败退回 Windows SAPI（按文本语言选系统声音），两者都失败只显示文字。
- 语种不只是换音色：`prompts.LANGUAGE_INSTRUCTIONS` 给模型硬性回复语言约束，并在首条 system、用户句前 system、中文提问句尾各压一次，避免历史中文把回复带回去。
- 独立 daemon 线程 + 12 条队列，新消息打断上一段；pygame 播放，可被 `stop()` 中断；启动预热音频设备。
- 整段播报：回复完成后对完整 `reply` 合成一次，不再边流式边按句起播；`core/voice.py` 的 `_play_edge` 只生成一个音频文件，减少断续和重复起播。
- 窗口输入框旁加“朗读”复选框和“语言/音色”按钮（两个下拉框），两项分别写 `QSettings` 的 `language_mode` 与 `voice_mode`，旧单档设置自动迁移；CLI 用 `--voice --lang`，可再加 `--voice-mode` 单独指定音色；默认关闭，不主动打扰。
- 真实链路：6 个音色均合成成功，总耗时 13.52 秒；真实模型切到 `en-GB/en-HK/en-US/en-CA` 均英文回复，`zh-TW` 繁體中文回复；解绑后 `en-GB` 语种 + `zh-CN` 音色仍保持英文回复、中文嗓子，两项互不覆盖。

### 8.1 语音输入（ASR）

- `core/asr.py`：Vosk 离线模型 + `sounddevice` 采集 16kHz / 单声道 / 16bit PCM；模型懒加载，缺模型/缺依赖/没麦克风时抛 `AsrError`，界面给可操作提示。
- 桌面 `ASRWorker` 子线程录音识别，`partial` 信号实时回填临时结果，`done` 信号把最终文本填入输入框；不自动发送，用户可改字后回车。
- 输入框旁“语音输入”按钮：点一下开始，再点一下停止；模型准备阶段显示“准备中…”，录音阶段显示“停止录音”。按钮文案去掉了 emoji，避免 Qt/Windows 渲染成奇怪字形。
- 识别结果做中文空格归一化；长句按 Vosk 的停顿结果用逗号连接，避免“你 好 世 界”这种空格文本直接进模型。
- 真实模型：官方 `vosk-model-small-cn-0.22.zip` 完整下载 43,898,754 字节并解压；把中文 TTS 样本转成 16kHz 单声道 WAV 后识别，输出“你好我是安迪”。`sounddevice` 已识别本机 `麦克风阵列 (Realtek(R) Audio)`，16kHz/单声道/int16 参数校验通过；真人麦克风端到端复测还没做。

### 9. 文档

- 新增 `docs/TEST_REPORT.md`：测试范围、指标、23 个缺陷的根因与修法、未解决项、复现命令。
- 本文件重写：完成内容、指标、交接与后续优化。
- `docs/MEMORY_DESIGN.md` 增加 ADR-009：本轮检索排序、角色过滤、事实方向抽取、主题加权。
- `docs/DECISIONS.md` 新增决策 8（MCP）与决策 9（TTS + 语种/音色分离），并把决策 5 标注为“MCP 已接 stdio、HTTP 仍未做”。
- `README.md` 更新验证命令与结果，补 MCP 配置、语音开关、扩展层说明。

---

## 四、关键指标（都是本机实跑）

| 指标 | 上轮 | 本轮 | 说明 |
|---|---|---|---|
| 离线功能审计 | 50/50 | **67/67** | 13 张表、任务、提醒、工具，新增“权限与审计”7 项、“执行边界”10 项 |
| 单元测试 | 106 | **192 passed** | 新增 Phase 2：权限 11、审计 8、浏览器 12、桌面 9、例程 18；Phase 3：能力 12、路径 7、模型 9 |
| 记忆混合 R@1 | 70% | **100%** | 第一条就命中的比例 |
| 记忆 R@3 | 100% | **100%** | 前三条内命中 |
| 记忆 MRR | 0.85 | **1.00** | 命中位置越靠前越接近 1 |
| top3 噪声 | 0.70 | **0.10** | 每条问句前三里平均无关条数 |
| 记忆扩展复核 | — | **15 问句/39 条语料全中** | 另一套概括式问句，防小样本过拟合 |
| 任务评测 | 19/19 | **19/19** | 18 场景，真调模型 |
| 多轮流程 | 有 2 处失败 | **4/4** | 11 轮连续对话 |
| GUI 冒烟 | PASS | **PASS** | 建任务→问答→提醒浮层→截图 |
| 窗口自检 | 11 项检查 | **17 项检查全 OK** | 17 个模块；`llm.health_check` 改为结构自检（认 provider、base_url/model 非空），Key 状态另由“模型配置”一行说明 |
| 打包冒烟 | — | **10/10 PASS** | `dist/Andy/Andy.exe` 189.6 MB、onedir、8.3 秒自检退出、数据全落 `ANDY_HOME`、未写回 exe 目录 |
| 权限闸门 | — | **11/11 PASS** | 读放行、写/执行确认、拒绝不执行、账号默认拒绝、无通道 `missing`、policy 覆盖、summary |
| 审计脱敏 | — | **8/8 PASS** | 密钥打码、长值截断、`recent/stats/clear`、`unapproved_executed=0`、`DELETE` 返回受影响行数 |
| 只读浏览 | — | **12/12 PASS** | 白名单/子域/协议/内网、重定向复核、正文抽取、段落高亮、日志 |
| 桌面边界 | — | **9/9 PASS** | 9 应用白名单、拒绝任意命令、窗口列表、截图、无 `uiautomation` 时降级 |
| 例程 | — | **18/18 PASS** | 跨午夜安静时段、daily/interval、三类预览、当天去重、后台线程 |
| 能力目录 | — | **12/12 PASS** | 四插槽、默认配方、目录注入、目录穿越拦截、插件版本不兼容即禁用 |
| 路径解耦 | — | **7/7 PASS** | `APP_DIR`/`USER_DATA_DIR` 分离、旧数据只复制不删除、目录创建 |
| 模型层 | — | **9/9 PASS** | 四 provider、本地免 Key、只切一次兜底、客户端复用、`ping` 缺 Key |
| MCP 链路 | — | **7/7 PASS** | 握手、发现、只读、写入拒绝/确认、坏命令隔离 |
| 语音与语种 | — | **15/15 PASS** | 清洗/截断/音色路由/语种与音色独立/旧值迁移/跨语种提示/整段一次合成/队列/降级；6 音色真实合成；5 档真实模型语种实跑 |
| 语音输入 | — | **7/7 单测 PASS，真实模型 PASS** | 文本归一化、缺模型、假流录音、partial、状态；真实 Vosk 中文模型识别合成音成功；真人麦克风未复测 |
| 解绑独立性 | — | **PASS** | 切语种不改音色、切音色不改语种；`follow` 按语种选音色；跨语言组合提示但不拦截 |
| 记忆块/知识评测 | — | **3/3 PASS** | 稳定块、冲突改值、跨文档引用；失败样例会写入 `docs/MEMORY_BLOCK_EVAL.md` |
| 知识导入 | — | **MD/DOCX/PDF 均 PASS** | PDF 需有文字层；扫描件无 OCR，会明确报“没有抽取到文字” |

截图：`logs/gui_flow.png`（完整界面与提醒浮层）、`logs/selftest_window.png`（空库自检窗口）。

---

## 五、需要交接和继续优化的地方

### 交接清单（换人/换电脑先看这里）

| 项 | 内容 |
|---|---|
| 代码位置 | `D:\my_project\PythonProject\Baymax_pro` |
| Python | `D:\prgramf\Anaconda3\envs\baymax\python.exe`（3.10.21）；系统 Python 3.14 没有依赖，别用 |
| 密钥 | 智谱 key 只在 `.env`；`config.py` 从环境变量读，仓库里没有明文 |
| 正式库 | `data/baymax.db`（`data/` 已 gitignore） |
| 测试库 | `data/audit_*`、`data/memeval_*`、`data/taskeval_*`、`data/chatflow_*`、`data/smoke_*`，可整目录删除，不影响正式数据 |
| 本轮改动 | Phase 2：`core/{permissions,audit,browser,desktop_ops,llm,routine}.py`、`core/{tools,brain,mcp_client,agent_runtime,db}.py`、`desktop/main_window.py`、`prompts.py`；Phase 3：`config.py`、`core/capabilities.py`、`desktop/wizard.py`、`main.py`、`packaging/{andy.spec,build.ps1,README.md}`；新增 `scripts/{smoke_package,shots_phase23}.py`、8 个测试文件；改动在公开仓库 `SWI423/Andy-Desk` 的 `main` |
| 回归入口 | `pytest tests -q`（应 192 passed）→ `scripts/functional_audit.py`（应 67/67）→ `scripts/task_eval.py`（应 19/19）→ `scripts/smoke_package.py`（应 10/10） |
| 打包 | `pwsh packaging/build.ps1` 产出 `dist/Andy/`（onedir，约 190MB）；换 conda 环境要确认 `sys.base_prefix\Library\bin\*.dll` 存在，否则启动无响应 |
| 能力目录 | `USER_DATA_DIR/capabilities/`；默认配方/技能/插件随仓库提交，启停状态与 `mcp/servers.json` 已 gitignore |
| 知识依赖 | `pypdf` 抽 PDF、`python-docx` 抽 DOCX；扫描版 PDF 无 OCR，需先做文字识别 |
| 知识数据 | `knowledge_docs/knowledge_chunks` 在正式库 `data/baymax.db`；导入文件路径记录在本机，迁移电脑后原文件不存在不影响已抽出的片段 |
| MCP 配置 | `mcp_servers.json` 不入库（已在 `.gitignore`）；从 `mcp_servers.example.json` 复制后改 `command/args/cwd` |
| 语音依赖 | `edge-tts` 需联网；离线走 Windows SAPI；`logs/tts/` 是合成缓存，可删 |
| ASR 模型 | `models/vosk-model-small-cn-0.22`（约 42MB，`models/` 已 gitignore）；缺失时语音按钮提示，不影响键盘输入 |
| 模型 | 对话 `glm-4-flash`，向量 `embedding-3`（2048 维）；换模型要重建向量并重标阈值 |

### 下一步优化（按优先级）

**P0：先补“真实使用”这一课**

0. 打包产物目前只在本机冒烟（`scripts/smoke_package.py`，10/10）。下一步拷到**没装 Python 的干净 Windows 机器**跑 `--selftest` 和一轮真实对话，记录缺 DLL/缺 VC 运行库的问题；这一项没做，就不能说“发出去能用”。
1. 挂机 24 小时，验证跨天提醒、休眠唤醒、补发是否只发一次；现在只做过手动触发。
2. 记忆评测目前主评测 10 问句、扩展复核 15 问句；继续扩到 50+，并直接用真实聊天记录做语料，防止只在合成句上好看。
3. 记录“假报喜拦截”触发次数与最终是否落库，跑一周看还剩多少；如果仍高，考虑换更强的模型或加确定性解析。

**P1：把长尾表达补稳**

4. 自然语言时间目前仍靠模型换算，建议加一个独立的中文时间解析器，覆盖“下下周周五”“月底前”“考试前一天”等。
5. 主题加权词表是人工整理的，遇到新领域（医疗、财务、出行）要补词；也可以改成从事实标签自动生成。
6. 候选 rerank：现在没有 rerank 模型，top3 仍可能带噪声；等语料上千再考虑 cross-encoder 或 LLM 重排。
7. 标题模糊匹配到多条时，界面可以弹出候选让用户点选，比让用户报编号更顺手。

**P2：工程化**

8. SQLite 单写锁 + 单用户；要多设备就得上 FastAPI + 账号体系。
9. 并发只测了 8 线程建任务，建议补 100 次混合读写压测。
10. 关机提醒需要 Windows 计划任务或常驻服务；30 秒精度也取决于这个方案。
11. 向量缓存约 16MB（1000×2048，含中心化副本），几千条后要分片或落盘。

### 已拍板的架构决策（2026-11-26）

- **决策 2（心跳调度）**：保持现状。数据库单表为唯一真相 + 30 秒心跳 + 启动补发；接受“程序关着不响、误差 ≤30 秒”，关机提醒留作 Windows 计划任务的独立增量。
- **决策 4（直连 SDK）**：保持现状。openai SDK 流式 + 自写工具循环（≤4 轮）+ 时间拦截 + 假报喜核对；出现 5 步以上复杂任务或多模型分工时再评估编排层。
- **决策 8（MCP）**：外部能力走 stdio MCP 客户端，配置化发现工具；写入双开关 + 逐次确认；远程 HTTP/SSE 暂不做。
- **决策 9（TTS + 语种/音色）**：edge-tts 在线为主，Windows SAPI 兜底；回复语种和朗读音色拆成 `language_mode` / `voice_mode` 两套独立设置，音色默认跟随语种；跨语言组合只提示不阻止；默认关闭，由窗口复选框或 `.env` 开启；跨语言音质未逐个实测。回复完成后整段合成一次，不再流式逐句起播；`TTS_MAX_CHARS` 仍保留截断上限。
- **决策 10（ASR）**：选 Vosk 离线中文小模型 + `sounddevice`，不接云端识别、不引入 torch/FunASR；模型外置到 `models/`，缺失时按钮给提示；识别结果只填输入框，不自动发送；点一下开始、再点一下停止。

两项均由 Wen 授权 Andy 决定，理由与升级触发条件见 `docs/DECISIONS.md` 对应章节。

---

## 六、任务详情（MVP）

| 编号 | 任务名 | 优先级 | 状态 | 完成日期 | 落地位置 / 备注 |
|---|---|---|---|---|---|
| M1 | 项目骨架初始化 | Must | 🟢 已完成 | 2026-11-04 | 目录 + 空壳 + pytest |
| M2 | 配置与日志模块 | Must | 🟢 已完成 | 2026-11-04 | `config.py` / `console.py`；路径改为 BASE_DIR 绝对化 |
| M3 | 数据库 Schema | Must | 🟢 已完成 | 2026-11-25 | `core/db.py`：12 张表（含 `event_vectors`、`memory_revisions`、`knowledge_docs/chunks`）+ WAL + 单写锁 |
| M4 | 对话核心 | Must | 🟢 已完成 | 2026-11-25 | `core/brain.py`：流式 + 工具循环 ≤4 轮 + 时间硬拦截 + 假报喜拦截 |
| M5a | 记忆写入 chat_events | Must | 🟢 已完成 | 2026-11-25 | `memory.log_event`，用户/AI 双落 |
| M5b | 事实蒸馏 semantic_facts | Must | 🟢 已完成 | 2026-11-25 | 规则抽取 + 方向判断 + 问句排除 + 去重 |
| M5c | 上下文组装 + token 预算 | Must | 🟢 已完成 | 2026-11-25 | `memory.build_context`：facts > overview > recall；中文标签 + 称呼保底 |
| M6 | 任务层 tasks | Must | 🟢 已完成 | 2026-11-25 | 三线、子任务、进度、事件轨迹、概览、重复识别、截止警告 |
| M7 | 工具层 + 工具循环 | Must | 🟢 已完成 | 2026-11-25 | 9 个工具 schema + 注册表 + 重复调用跳过 |
| M8 | 调度层（提醒+补发） | Must | 🟢 已完成 | 2026-11-25 | 30s 心跳 + 启动补发 + 错过计数修复 |
| M9 | 桌面窗口（三线看板） | Must | 🟢 已完成 | 2026-11-25 | `desktop/main_window.py` + `theme.py` |
| M10 | 全链路验证 | Must | 🟢 已完成 | 2026-11-29 | 106 项单测 + 50 项审计 + 记忆/任务/多轮评测 + GUI/自检 + ASR 真实模型 + 窗口停止实测 |
| M11 | 指令拆解 | Must | 🟢 已完成 | 2026-11-25 | `task_breakdown`，≤6 步，子步骤不继承截止 |
| M12 | 今日概览 | Must | 🟢 已完成 | 2026-11-25 | `tasks.today_overview` + 状态条 + `overview_today` 工具 |

### 增量（WBS 基线之外）

| 项 | 说明 | 落地位置 |
|---|---|---|
| I1 | 向量检索 | embedding-3（2048 维）+ 中心化余弦 + 关键词 RRF；后台补索引、失败降级 |
| I2 | 提醒补发边界 | 迟到 ≤10 分钟不再静默跳过，标“刚到点”补发一次 |
| I3 | 记忆检索二轮优化 | 只召回 user/system、小语料免中心化、语义为主排序、主题加权、近义去重、语义门槛（ADR-009） |
| I4 | 动作落地保障 | 意图锁定工具 + 假报喜检测 + 丢历史重试 + 如实兜底 |
| I5 | 三层测试体系 | 离线审计 / 记忆评测 / 任务与多轮评测 / 回归单测 |
| I6 | 任务状态语义补全 | 只报进度、未给状态时，待办自动转进行中（`core/tasks.py`） |
| I7 | MCP 客户端框架 | stdio JSON-RPC、工具发现、`mcp__server__tool` 命名、读写权限门、失败隔离（`core/mcp_client.py`） |
| I8 | TTS 语音播报 | 文本清洗、edge-tts 合成、SAPI 兜底、异步队列播放、窗口开关（`core/voice.py`） |
| I9 | 五类记忆块 | 身份/人/项目/阶段/协作规则 + 改值版本历史 + 桌面纠错面板（`core/memory.py`、`MemoryPage`） |
| I10 | 知识空间 | 四空间 PDF/DOCX/MD/TXT 导入、分块去重、`[文档#片段]` 注入（`core/rag.py`、`KnowledgePage`） |
| I11 | 周复盘 | 本周新建/完成/逾期/提醒/记忆变化汇总，Markdown 落盘 + 工具调用（`core/review.py`） |

---

## 七、P1 / P2 规划

| 编号 | 任务名 | 状态 | 备注 |
|---|---|---|---|
| S1 | MCP 客户端 | 🟢 已完成（stdio） | `core/mcp_client.py`；远程 HTTP/SSE 未做 |
| S2 | 对接自建 FastAPI | ⚪ 未开始 | 先走 HTTP 工具路径 |
| S3 | TTS 语音播报 + 语种/音色分离 | 🟢 已完成 | 六套在线音色 + 跟随/离线；回复语种七档、朗读音色八档分开切换；选英文语种后用英文回答；回复完成后整段合成一次；跨语言组合提示但不阻止；默认关闭 |
| S4 | ASR 语音输入 | 🟢 已完成（离线小模型） | `core/asr.py` + 桌面“🎤 语音输入”；点一下开始、再点一下停止；不自动发送；真人麦克风端到端复测待做 |
| S5 | 健康模块回归 | ⚪ 未开始 | 已保留 `save_health_event` 兼容接口 |
| S6 | 微信代发提醒 | ⚪ 未开始 | 人工审查，不自动发送 |
| S7 | 摘要压缩 | ⚪ 未开始 | MVP 不做，避免过早压缩丢事实 |
| C1 | 桌面操作工具集 | ⚪ 未开始 | |
| C2 | 儿童/家人模式 | ⚪ 未开始 | |
| C3 | 手机版 | ⚪ 未开始 | |
| C4 | 情绪识别与主动关怀 | ⚪ 未开始 | |

---

## 八、验证记录（2026-11-25 ~ 2026-11-29）

| 检查项 | 命令 | 结果 |
|---|---|---|
| 单元测试 | `pytest tests -q` | **192 passed**（Phase 2 权限 11 / 审计 8 / 浏览器 12 / 桌面 9 / 例程 18；Phase 3 能力 12 / 路径 7 / 模型 9；其余为前期存量） |
| 离线功能审计 | `scripts/functional_audit.py` | **67/67 PASS**（新增权限与审计 7 项、执行边界 10 项；表数量校正为 13） |
| 记忆评测 | `scripts/memory_eval.py` | 混合 **R@1 100% / R@3 100% / MRR 1.00 / 噪声 0.10** |
| 记忆扩展复核 | `scripts/eval_memory.py --variant hybrid` | **15 问句 / 39 条语料 hit@1 100%、MRR 1.00** |
| 任务评测 | `scripts/task_eval.py` | **19/19 PASS** |
| 多轮流程 | `scripts/chat_flow.py` | **4/4 PASS**（11 轮） |
| MCP 链路 | `tests/test_mcp.py` + `mcp_demo_server.py` | **7/7 PASS**；demo 3 工具可发现、echo 路由成功、write_note 确认后写入 |
| Phase 1 记忆/知识 | `scripts/memory_blocks_eval.py` | **3/3 PASS**：稳定块/时间变化、冲突事实、跨文档引用 |
| 周复盘 | `scripts/weekly_review.py` | 生成 `docs/weekly_review_2026-11-29.md`；当前空任务库为 0 新建/0 完成 |
| 语音与语种 | `tests/test_voice.py` + 真实合成 | **15/15 PASS**；6 音色真实合成成功；5 档真实模型语种实跑符合；语种与音色互不覆盖 |
| GUI 全流程 | `scripts/smoke_gui.py` | **PASS**，`logs/gui_flow.png` |
| 窗口自检 | `main.py --selftest` | **17 项检查全 OK**；`llm.health_check` 改为结构自检，另有“模型配置”“语音输入模型”两行说明 Key 与模型状态；截图 `logs/selftest_window.png` |
| 打包产物 | `dist/Andy/Andy.exe --selftest` | 17 模块 OK，**8.3 秒**退出，产物 **189.6 MB**（onedir） |
| 打包冒烟 | `scripts/smoke_package.py` | **10/10 PASS**：临时 `ANDY_HOME`、DB/日志/截图/能力目录齐全、未写回 exe 目录、17 次 `: OK` |
| 并发写 | 8 线程建任务 | 0 错误、8 条全在、无重复 |

未覆盖：长时间挂机跨天、真实到点触发、100 次混合读写压测、多用户/多设备、真实第三方 MCP server 兼容性、**无 Python 的干净机器上运行打包产物**、浏览器真实联网抓取（只做了白名单/内网/重定向的离线单测）、`desktop_click` 真实控件点击（`uiautomation` 未安装）。

---

## 九、文档清单

| 文档 | 说明 |
|---|---|
| `docs/PRD.md` | 需求基线（三线管理助理定位） |
| `docs/WBS.md` | 任务拆解与变更记录 |
| `docs/MEMORY_DESIGN.md` | 记忆层 ADR-001 + 落地记录 ADR-003~009 |
| `docs/DECISIONS.md` | 架构决策详细说明（场景、两种做法、函数卡片、边界） |
| `docs/TEST_REPORT.md` | **本轮测试与修复报告（新增）** |
| `docs/PROGRESS.md` | 本文件 |
| `docs/HANDOVER.md` | **交接文档（新窗口先读：环境、进度表、待办、坑）** |
| `README.md` | 试用说明、验证命令、已知限制 |

---

## 十、变更记录

| 日期 | 变更 |
|---|---|
| 2026-11-04 | M1/M2 完成（旧编号口径） |
| 2026-11-25 | 对齐 PRD / WBS，任务数扩为 14 项 |
| 2026-11-25 | MVP 全部功能落地；建立首位用户 Wen；测试 17 项 |
| 2026-11-25 | 检索升级为 embedding + 关键词混合；测试 23 项 |
| 2026-11-25 | **质量加固**：三层测试体系 + 23 个缺陷修复 + 记忆 R@1 70%→100% + 假报喜拦截；单测 46 项；新增 `TEST_REPORT.md`、ADR-009 |
| 2026-11-26 | **扩展能力**：stdio MCP 客户端 + 权限门；TTS 语音播报（edge-tts + SAPI 兜底）；单测 59 项；窗口自检 9 模块；README/DECISIONS/PROGRESS 同步 |
| 2026-11-27 | **语音修订 + 基本问答校准**：恢复用户选定英文音色，中文 Yunxi；流式分句 + 音频预热降延迟；星期/日期/时间改为本地确定性回答，模型回复中的错误时间按本机时钟纠正；单测 73 项（含基本问答 8） |
| 2026-11-27 | **语种切换初版**：用户选定 6 个 edge-tts 音色；新增 `zh-TW`、`en-GB`、`en-CA`、`en-HK`、`en-US` 固定档位与 `auto/offline`，共八档；每个档位同时决定回复语言和音色；中文提问选英文档也英文回答；桌面“音色”按钮改为“语种”；单测 82 项（语音与语种 13 + 基本问答 16） |
| 2026-11-27 | **语种/音色解绑**：按用户要求拆开八档绑定，`language_mode` 只管回复语言、`voice_mode` 只管朗读音色，默认 `follow`；旧设置自动迁移；跨语言组合提示但不阻止；桌面改“语言/音色”双下拉；CLI 加 `--voice-mode`；单测 84 项（语音与语种 15 + 基本问答 16） |
| 2026-11-28 | **空白回复修复**：硬拦截回复不走流式，窗口补写最终 reply，提交 `198eb97` |
| 2026-11-28 | **语音输入 + 整段 TTS**：新增 `core/asr.py`（Vosk + sounddevice 离线识别）、桌面“语音输入”按钮、`ASRWorker` 子线程；TTS 去掉流式逐句，改为回复完成后整段合成一次；单测 91 项（ASR 7 + 语音 15 + 基本问答 16） |
| 2026-11-28 | **左右分列气泡 + Phase 0 运行时骨架**：桌面改浅绿双卡布局；新增 `core/agent_runtime.py` 六类事件、`core/trajectory.py` JSONL 轨迹、桌面工具进度与停止按钮、CLI 事件消费；单测 95 项（新增运行时事件 4） |
| 2026-11-29 | **Phase 1 个人大脑**：五类记忆块、改值历史、记忆面板、四知识空间、记忆块评测、周复盘；单测 106 项；提交 `f51107f` |
| 2026-11-29 | **Phase 2 受控执行**：`core/permissions.py` 五级闸门 + `core/audit.py` 脱敏审计（`audit_log`）、`core/browser.py` 只读白名单、`core/desktop_ops.py` 9 应用白名单、`core/llm.py` 四 provider + 一次性兜底、`core/routine.py` 三类例程 + 安静时段；17 工具全部登记权限；**新增单测 58 项**；审计 67/67 |
| 2026-11-29 | **Phase 3 打包与扩展**：`config.py` 路径解耦与旧数据迁移、`core/capabilities.py` 四插槽与能力页、`desktop/wizard.py` 三步向导与 `--setup`、`packaging/` onedir 打包、`scripts/smoke_package.py` 冒烟；**新增单测 28 项**、单测总量 192；打包 10/10、189.6 MB |
| 2026-11-29 | **缺陷修复**：`db.execute` 按语句类型返回 `lastrowid`/`rowcount`（`audit.clear()` 少删一行的假象由此修正）；健康检查语义从“配没配 Key”改为“模块结构是否完好”；conda 打包补收 `Library\bin\*.dll`（`sqlite3.dll`、`libssl/libcrypto` 缺失表现为导入失败或启动无响应） |
| 2026-11-30 | **体验缺陷修复**：新增 `reminder_delete`（按 id/内容/全删），`reminder_list` 默认含停用；新增 `core/agenda.py` 日程聚合层，`overview_today` 支持 today/tomorrow/week 并返回提醒内容；删提醒缺目标先列候选；气泡脚注只在真调工具时写；柯基应用图标（PNG+ICO，窗口与 exe 都换）；新增 `test_agenda.py` 8 项、`test_reminder_delete_intent.py` 4 项，**217 passed**；提交 `808a858`→`a8b7745` |
| 2026-11-30 | **回复覆盖校验**：`agenda.mentions/missing_items/cover` 逐条核对日程回复，漏项追加“另外还有”；气泡支持整段替换，补齐内容能显示到界面；修复启动补发提醒的 `AttributeError`（调度器改到 UI 就绪后启动）；提示词要求逐条列全；新增 `test_agenda_coverage.py` 6 项，**223 passed**；打包 192.9 MB、冒烟 10/10；提交 `da8c181`；新增 `docs/HANDOVER.md` |
