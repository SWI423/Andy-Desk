# Andy Desk

> 桌面端 AI 学习 / 工作 / 生活三线管理助手

Andy Desk 是一个运行在 Windows 桌面的个人事务管理助手：左边是三线看板，右边是左右分列的流式对话（Andy 在左、用户在右），顶部显示日期和在线状态。用户用自然语言说“把软考冲刺记到学习里，12 月 5 号截止”“每天 19:30 提醒我复盘”，后台大模型会自主判断该调用哪个工具、传什么参数，再把结果回填成回复。

它不靠“聊完就忘”的通用对话，而是把任务、提醒、长期事实都落到本地 SQLite；事实按身份/人的偏好/项目/阶段事件/协作规则五类归档，改值会留历史；下一次对话还能通过 embedding 语义检索找回相关内容。数据留在本机，单用户运行，不需要服务器。

除了内置的 9 个工具，它还可以通过 MCP（Model Context Protocol）接外部能力：配置文件里加一个 server，模型就能看到对方提供的工具，不用改对话核心。你也可以把 PDF/DOCX/MD 导入“软考/求职/Baymax/课程”四个知识空间，回答时会带 `[文档#片段]` 来源。回复可以开语音播报，edge-tts 为主、Windows SAPI 离线兜底。

![三线看板](docs/images/selftest_window.png)

![对话与提醒](docs/images/gui_flow.png)

记忆面板：五类块、来源/置信度、有效/停用/被替代状态，可编辑或查看历史。

![记忆面板](docs/images/memory_panel.png)

知识空间：按软考/求职/Baymax/课程分空间，导入 PDF/DOCX/MD/TXT 后可查看片段。

![知识空间](docs/images/knowledge_panel.png)

---

## 功能

| 能力 | 示例说法 | 实现 |
|---|---|---|
| 记任务 | “把软考冲刺记到学习里，12 月 5 号截止” | `task_create` → `tasks` 表 |
| 拆任务 | “帮我拆一下挑战杯答辩准备” | `task_breakdown` → 子任务 |
| 改进度 | “算法题那项做到一半了” | `task_list` 找 id → `task_update` |
| 定时提醒 | “每天 19:30 提醒弟弟写作业” | `reminder_create` → 30 秒心跳调度 |
| 问今天 | “今天还有什么要紧的” | `overview_today` + 三线看板 |
| 记长期事实 | “以后十点后别提醒我学习” | `memory_save` → `semantic_facts`，五类记忆块 |
| 纠错记忆 | 左侧“记忆”页选中一条 → 编辑/停用/删除 | `memory.py` + 记忆面板；改值保留历史 |
| 导入资料 | 左侧“知识”页选空间 → 导入 PDF/DOCX/MD/TXT | `rag.import_file` → 文档/片段表 |
| 查资料带来源 | “软考关键路径怎么算” | 自动注入 `[文档#片段]` 摘录 |
| 周复盘 | “这周怎么样” | `weekly_review` 工具 / `scripts/weekly_review.py` |
| 换说法找往事 | “我那个证的事怎么样了” | embedding-3 语义检索 + 关键词 RRF |
| 接外部工具 | “用 demo 回显一下这句话” | MCP stdio 客户端 + 权限门 |
| 语音输入 | 点输入框旁“语音输入”，说完再点“停止录音” | Vosk 离线识别 + sounddevice 麦克风采集 |
| 语音播报 | 打开输入框旁“朗读”开关；在“语言/音色”里分开选回复语种和朗读音色 | 回复完整后整段合成一次；edge-tts 六音色 / SAPI 兜底 |
| 手动管理 | 左侧看板新建 / 开始 / 完成 / 编辑 / 删除 | PyQt6 |

时间规则：说“提醒”但没给钟点时，Andy 会先反问，不会瞎猜一个时间。

---

## 技术栈

- Python 3.10、PyQt6
- 智谱 GLM-4-flash，经 OpenAI SDK 调用（`function calling` + 流式输出）
- SQLite：任务、提醒、对话事件、语义事实/版本、知识文档/片段、向量索引
- Embedding-3（2048 维）：语义检索与向量编解码
- pypdf / python-docx：知识空间 PDF/DOCX 文本抽取
- MCP（stdio + JSON-RPC 2.0）：外部工具发现与调用
- Vosk + sounddevice：离线语音输入（中文小模型，16kHz 单声道）
- edge-tts、pyttsx3、pygame：在线 TTS、离线兜底、音频播放
- numpy、python-dotenv、pytest

---

## 快速开始

### 1. 环境要求

- Windows 10 / 11（主力支持；Linux / macOS 可跑 CLI，但 PyQt6 需要额外图形库）
- Python 3.10
- 一个智谱开放平台的 API Key

### 2. 克隆与安装

```powershell
git clone https://github.com/SWI423/Andy-Desk.git
cd Andy-Desk

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Linux / macOS：

```bash
git clone https://github.com/SWI423/Andy-Desk.git
cd Andy-Desk
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置密钥

```powershell
Copy-Item .env.example .env
notepad .env
```

把 `ZHIPU_API_KEY` 换成自己的 Key。`ZHIPU_BASE_URL`、`ZHIPU_CHAT_MODEL`、`ZHIPU_EMBED_MODEL` 已有默认值，一般不用改。`.env` 已被 `.gitignore` 排除，不会进仓库。

### 3.1 可选：接 MCP 工具

```powershell
Copy-Item mcp_servers.example.json mcp_servers.json
notepad mcp_servers.json
```

示例里配了一个本地 demo server，提供 `echo` / `now` / `write_note` 三个工具。启动后可以在对话里说“用 demo 回显一下：你好”。要接真实服务，把 `command` 换成对应 MCP server 的启动命令即可，**不用改 Andy 的代码**。

写入型工具默认拒绝；确认安全后，在 `.env` 设 `MCP_ALLOW_WRITE=1`，并在 server 配置里写 `"allow_write": true`，每次执行还会弹确认框。

### 3.2 可选：语音输入（离线 ASR）

语音输入把“说话”转成输入框里的文字，默认不自动发送，识别完可以改字再按回车。

1. 下载 Vosk 中文小模型（约 42MB）：

```powershell
New-Item -ItemType Directory -Force models | Out-Null
curl.exe -L -o models\vosk-model-small-cn-0.22.zip https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip
Expand-Archive models\vosk-model-small-cn-0.22.zip -DestinationPath models
```

2. 确认目录是 `models\vosk-model-small-cn-0.22\am`，不是多套一层。
3. 启动后点输入框旁的“语音输入”，首次会加载模型；再点一次“停止录音”，文字会填进输入框。
4. 模型目录可以用 `.env` 的 `ASR_MODEL_DIR` 改成绝对路径；没有模型时按钮会提示，但键盘输入不受影响。

> 当前用轻量中文模型，安静环境下短句识别够用；嘈杂环境或长句准确率会下降。它不把录音上传到云端，模型和识别都在本机完成。

### 3.3 可选：语音播报、语种与音色

窗口输入框旁有“朗读”开关，勾选即生效；旁边的“语言/音色”按钮打开两个独立下拉框：**回复语种**决定 Andy 用哪种语言回答，**朗读音色**只决定用哪个声音读出来，两者不再捆绑。

回复语种（7 档）：

- **自动**：中文问题用中文回答，英文问题用英文回答。
- **中文（大陆）**：简体中文。
- **中文（台灣）**：繁體中文（台灣用語）。
- **English (US)**：美式英语。
- **English (UK)**：英式英语（`colour / organise / centre`）。
- **English (Canada)**：加拿大英语（`colour / centre`）。
- **English (Hong Kong)**：清晰英文，必要时带香港语境。

朗读音色（8 档，默认 **跟随语种**）：

- **跟随语种**：按回复语种自动选音色——中文用 `zh-CN-YunxiNeural`，繁體用 `zh-TW-HsiaoChenNeural`，英文用 `en-US-BrianMultilingualNeural`（美式）/ `en-GB-RyanNeural`（英式）/ `en-CA-LiamNeural`（加拿大）/ `en-HK-SamNeural`（香港）。
- **中文（大陆）/ 中文（台灣）/ English (US/UK/Canada/Hong Kong)**：固定指定对应音色，不随回复语种变化。
- **离线 SAPI**：只走 Windows 系统语音，断网也能用。

语种和音色可以自由组合。比如回复语种选 **English (UK)**、音色选 **中文（大陆）**，Andy 会用英式英语回复，但用 `zh-CN-YunxiNeural` 去读——这种跨语言组合可能不自然，弹窗里会给出提示，但不会阻止你保存。音色列表里的 `en-US-BrianMultilingualNeural` 是多语音色，跨语言相对更稳；其余按地区设计的音色念另一种语言时，建议先点“确定”听一句示例再决定。

![语种与音色分开设置，跨语言组合给出提示](docs/images/voice_dialog_decoupled.png)

选英文语种后，即使你用中文提问，Andy 也会用对应英文回答；中文提问的历史不会把它带回中文。切换后会按当前音色朗读一句示例，方便试听。

也可以先跑终端：

```powershell
python main.py --cli --voice
python main.py --cli --voice --lang en-GB
python main.py --cli --voice --lang zh-CN --voice-mode en-GB
```

或在 `.env` 里设 `TTS_ENABLED=1`。回复完整后整段合成一次，不再边流式边一句一句读；在线用 edge-tts，网络或接口失败会自动退回 Windows SAPI；两者都不可用时只显示文字，不影响对话。

### 4. 启动

```powershell
python main.py
```

首次启动会自动在 `data/` 下建库，并在 `logs/` 写日志。

---

## 其他入口

```powershell
python main.py --cli        # 终端对话，不打开窗口
python main.py --cli --voice  # 终端 + 语音播报
python main.py --selftest   # 窗口自检，3.5 秒后自动退出，截图存 logs/

python scripts/smoke_core.py            # 核心链路（独立库 data/smoke_<时间>）
python scripts/smoke_core.py --no-llm   # 只测本地逻辑，不调模型、不联网
python scripts/smoke_gui.py             # GUI 全流程 + 截图（独立库）
python scripts/check_retrieval.py       # 关键词 / 向量 / 混合检索对照
python scripts/functional_audit.py      # 50 项离线功能审计（不调模型）
python scripts/memory_eval.py           # 记忆检索 R@1 / R@3 / MRR / 噪声
python scripts/eval_memory.py --variant hybrid   # 扩展复核（39 条语料 / 15 问句）
python scripts/task_eval.py             # 18 个任务场景评测（真调模型）
python scripts/chat_flow.py             # 11 轮连续对话流程（真调模型）
python scripts/backfill_embeddings.py --status   # 查看向量索引状态
python scripts/memory_blocks_eval.py    # Phase 1 记忆块/冲突/跨文档 3 类评测
python scripts/weekly_review.py         # 生成本周复盘 Markdown
python scripts/mcp_demo_server.py       # demo MCP server（一般由客户端自动拉起，不用手跑）

python -m pytest tests -q               # 106 项单测
python -m pytest tests/test_basic_answers.py -q   # 基本问答校准 16 项
python -m pytest tests/test_voice.py -q           # 语音与语种解绑 15 项
python -m pytest tests/test_asr.py -q             # 语音输入纯逻辑 7 项
python -m pytest tests/test_memory_blocks.py tests/test_knowledge.py tests/test_review.py -q  # Phase 1 11 项
```

测试脚本默认使用独立数据库（`data/audit_*`、`data/memeval_*` 等），不会污染正式库 `data/baymax.db`。

---

## 界面

- **左侧三线看板**：学习 / 工作 / 生活 / 提醒 / 记忆 / 知识 六个页签；任务页列为任务、截止、进度、状态。双击行可编辑；高优先级红色，逾期橙色。记忆页可按五类块与状态筛选、纠错、停用/启用、查看历史；知识页可切换空间、批量导入文档、查看片段。
- **右侧对话**：流式输出；快捷按钮为今日概览 / 新建任务 / 新建提醒。
- **顶部状态条**：今日到期、逾期、进行中、提醒数。
- **提醒浮层**：到点在右下角弹出，同时写入对话流。

---

## 目录

```text
Andy-Desk/
├─ main.py              入口（GUI / CLI / 自检）
├─ config.py            配置与路径（全部基于 BASE_DIR）
├─ console.py           日志双写（终端 + logs/）
├─ prompts.py           人设 + 处理范式
├─ core/
│  ├─ db.py             连接 / 建表 / 通用查询（含版本、知识表）
│  ├─ embedding.py      embedding-3 调用、余弦、向量编解码、查询缓存
│  ├─ memory.py         事件流水、五类事实、改值历史、上下文组装、混合检索
│  ├─ tasks.py          三线任务 CRUD、子任务、今日概览
│  ├─ scheduler.py      提醒规则、心跳调度、启动补发
│  ├─ tools.py          9 个内置工具 + MCP 工具动态合并
│  ├─ mcp_client.py     MCP stdio 客户端、工具发现、权限门
│  ├─ asr.py            离线语音输入（Vosk + sounddevice）
│  ├─ voice.py          TTS 清洗、edge-tts / SAPI、整段异步播放
│  ├─ brain.py          流式对话 + 工具循环 + 时间硬拦截
│  ├─ agent_runtime.py  事件协议 + 轨迹记录
│  ├─ trajectory.py     JSONL 轨迹读写
│  ├─ rag.py            知识空间、PDF/DOCX/MD 导入、片段检索
│  └─ review.py         周复盘统计与 Markdown
├─ desktop/
│  ├─ main_window.py    三线看板 + 记忆/知识页 + 对话 + 语音
│  └─ theme.py          浅色主题
├─ docs/                PRD / WBS / MEMORY_DESIGN / DECISIONS / PROGRESS / DEVELOPMENT_PLAN
│  └─ images/           README 截图
├─ models/              离线语音模型（体积大，不入库）
├─ scripts/             冒烟、评测、审计、补索引、MCP demo server
├─ tests/               pytest
├─ mcp_servers.example.json  MCP 配置模板
├─ data/                SQLite（不入库）
└─ logs/                运行日志与截图（不入库）
```

---

## 架构

```text
PyQt6 窗口 / CLI
   ↓ 用户输入
AgentRuntime：事件流（text_delta / tool_start / tool_result / approval_request / done / error）
   ↓                              ↓
brain：时间拦截 → 上下文组装 → 模型（流式）→ 工具循环
   ↓                              ↓
memory（事件 / 五类事实 / 版本 / 知识检索）   tools：内置 9 个 + MCP 动态工具
   ↓                              ↓
SQLite（tasks / reminders / chat_events / semantic_facts / memory_revisions / knowledge_docs / knowledge_chunks）
   ↑                              ↑
scheduler（30s 心跳 → 到点回调）   MCP server（stdio / JSON-RPC）
   ↓
voice（edge-tts → SAPI 兜底 → pygame 播放）
```

每轮对话写 `logs/trajectory.jsonl`（输入、事件、工具参数/结果摘要、上下文摘要、耗时），可用 `read_trajectory(turn_id)` 回放。

记忆设计见 `docs/MEMORY_DESIGN.md`；关键取舍与升级条件见 `docs/DECISIONS.md`。

---

## 扩展一个新能力

以“查天气”为例，只改 `core/tools.py`：

1. 在 `TOOLS` 里加 schema：

```python
{"type": "function", "function": {
    "name": "weather_query", "description": "查某地天气",
    "parameters": {"type": "object",
                   "properties": {"city": {"type": "string"}},
                   "required": ["city"]}}}
```

2. 写实现函数 `_tool_weather_query(city)`，返回 `dict`。
3. 在 `TOOL_REGISTRY` 登记 `"weather_query": _tool_weather_query`。

对话层和窗口层不用动。要接外部 HTTP 服务，把实现函数换成对应的请求即可。

---

## MCP 扩展层

MCP 让 Andy 用“插头”的方式接外部能力，而不是每加一个功能就改一次核心代码。

- **启动**：主程序读 `mcp_servers.json`，为每个 server 起一个 stdio 子进程，完成 `initialize` 握手，再 `tools/list` 发现工具。
- **暴露**：MCP 工具名统一加前缀 `mcp__<server>__<tool>`，转成 OpenAI function schema 后和内置工具一起给模型。
- **调用**：模型选中 MCP 工具后，`tools.call_tool()` 按前缀路由到对应 server，执行 `tools/call`。
- **隔离**：某个 server 起不来、超时或中途退出，只记错误并跳过，内置任务/提醒不受影响。

权限分两层：

1. **只读工具**（MCP 返回 `annotations.readOnlyHint=true`）直接放行；
2. **写入工具**必须同时满足 `MCP_ALLOW_WRITE=1` 和 server 配置 `"allow_write": true`，执行前还会弹确认框（终端是 y/N，窗口是 Qt 对话框）。没有确认回调时默认拒绝。

配置示例见 `mcp_servers.example.json`。本地 demo server 提供：

| 工具 | 类型 | 作用 |
|---|---|---|
| `echo` | 只读 | 原样回显，验证链路 |
| `now` | 只读 | 返回当前时间 |
| `write_note` | 写入 | 追加到 `MCP_DEMO_NOTE` 指定的文件；没配这个环境变量就拒绝写入 |

真实接入时只需要换 `command` / `args` / `env`，例如官方 filesystem、calendar、browser 类 server。**不要把带密钥或本机私密路径的 `mcp_servers.json` 提交到仓库**，它已被 `.gitignore` 排除。

---

## 语音播报、语种与音色

- 窗口输入框旁有“朗读”开关和“语言/音色”按钮，两项设置分别存 `QSettings` 的 `language_mode` 与 `voice_mode`，下次启动保持。
- **回复语种**七档：自动、中文（大陆）、中文（台灣）、English (US/UK/Canada/Hong Kong）。它只决定回复语言，不决定音色。
- **朗读音色**八档：跟随语种（默认）、大陆中文、台灣中文、English (US/UK/Canada/Hong Kong)、离线 SAPI。它只决定 `edge-tts` 声音，不改变回复语种。
- 默认音色：`zh-CN-YunxiNeural`（大陆中文）、`zh-TW-HsiaoChenNeural`（台灣中文）、`en-US-BrianMultilingualNeural`（美式英语）、`en-GB-RyanNeural`（英式）、`en-CA-LiamNeural`（加拿大）、`en-HK-SamNeural`（香港）。语速/音调默认 `+0% / +0Hz`。
- 语种与音色可自由组合。选到跨语言组合时界面会提示“可能不自然”，但不阻止保存；`en-US-BrianMultilingualNeural` 是多语音色，跨语言相对更稳，其余地区音色的跨语言效果建议试听后再定。
- 选英文语种后，中文提问也会用对应英文回答；中文历史不会把回复拉回中文。`zh-TW` 会压成繁體中文，避免简体混用。
- 终端可用 `python main.py --cli --voice --lang en-GB` 只切语种，或再加 `--voice-mode zh-CN` 单独指定音色；也可在 `.env` 设 `TTS_ENABLED=1`。
- 合成顺序：**edge-tts 在线**（按当前音色设置）→ 失败退回 **Windows SAPI**（按文本语言选系统语音）→ 都失败只显示文字。
- 播放走独立线程 + 队列，不阻塞对话；新消息会打断上一段播报。
- **整段合成**：回复流式显示时不再边出字边朗读；等 `_on_done()` 拿到完整回复，整段交给 TTS 一次合成、一个音频文件后播放。这样句子衔接更自然，但长回复要等整段生成完才出声；`TTS_MAX_CHARS` 仍会把超长文本截断。
- 音频设备启动时会预热，第一次播放仍有初始化开销；edge-tts 首段约有 3 秒网络/服务延迟。
- 播报前会去掉 Markdown、代码块、链接，超过 `TTS_MAX_CHARS` 自动截断，避免念一大段代码。

---

## 部署说明

这是桌面应用，**不需要服务端部署**。源码跑起来就是完整形态：

- 依赖、密钥、启动三步见“快速开始”。
- 数据库、日志都在本机 `data/`、`logs/`，首次运行自动创建。
- 不要把 `.env`、`data/`、`logs/` 提交到仓库；`.gitignore` 已处理。
- 当前未提供正式安装包。若要分发给没有 Python 的电脑，可自行用 PyInstaller 打包；打包参数需要按本机环境调整，不属于本仓库已验证范围。

---

## 已知限制

- **程序关着不会提醒**：提醒依赖进程内 30 秒心跳；关机提醒需要系统计划任务或常驻服务。
- **触发精度 30 秒**；启动时只补发一次汇总，不逐条补。
- **检索依赖 embedding 接口**：接口不可用时自动退回关键词，换说法可能漏召回。阈值 0.10 是当前小语料标定值，语料变大需复核。
- **检索不做时间衰减 / rerank**：三个月前和昨天的权重一样，前 3 条可能同题挤占。
- **不做医疗诊断**；身体不适只给常识建议。
- **不自动发微信 / 邮件**：只生成内容，发送由用户确认。
- **单用户、无登录**；数据在本地 `data/baymax.db`。
- 对话依赖网络与智谱 API；断网时看板和提醒仍可用，对话会提示失败原因。
- **MCP 只支持 stdio server**；远程 HTTP/SSE 传输尚未实现。MCP 工具描述来自外部 server，接入前要确认来源可信，防止提示注入。
- **语音播报**：在线音色依赖 edge-tts 网络；离线退回 Windows SAPI（音色较机械，且不强制语种）。回复完整后整段合成一次，长回复要等文字全部生成完才出声；edge-tts 合成本身仍有网络/服务延迟。没有音频设备时只显示文字，不重试轰炸。
- **语音输入**：Vosk 中文小模型离线识别，安静环境短句够用；嘈杂环境、口音、长句准确率会下降，标点不保证；模型缺失/麦克风打不开时按钮给提示，不影响键盘输入。

---

## 验证记录（2026-11-25 ~ 2026-11-29）

| 检查 | 方式 | 结果 |
|---|---|---|
| 克隆复跑 | 从 GitHub 重新 clone 后 `pytest tests -q` | 上一轮 **84/84 PASS**（提交 `a97b9e4`，2026-11-27）；本轮改动尚未重跑克隆 |
| 本地全量 | D 盘 `pytest tests -q` | **106/106 PASS**（含 MCP 7 项、语音与语种解绑 15 项、基本问答 16 项、ASR 7 项、运行时事件 4 项、Phase 1 11 项） |
| 单测 | `pytest tests -q` | 本地 106 项全部通过 |
| 离线功能审计 | `scripts/functional_audit.py` | **50/50 PASS** |
| 记忆检索评测 | `scripts/memory_eval.py` | 混合 **R@1 100% / R@3 100% / MRR 1.00 / 噪声 0.10** |
| 记忆扩展复核 | `scripts/eval_memory.py --variant hybrid` | 39 条语料 / 15 问句 **hit@1 100%、MRR 1.00** |
| 任务场景评测 | `scripts/task_eval.py` | 18 场景 **19/19 PASS** |
| 多轮连续对话 | `scripts/chat_flow.py` | 11 轮 **4/4 PASS** |
| 检索降级 | 单测 `test_fallback_when_embedding_down` | 向量不可用时仍按关键词召回 |
| MCP 链路 | `tests/test_mcp.py` + demo server | 握手、发现、只读调用、写入拒绝/确认、坏命令隔离 **7/7 PASS** |
| 语音与语种 | `tests/test_voice.py` + 真实合成 | 清洗/截断/音色路由/语种音色解绑/跨语种提示/整段一次合成/降级 **15/15 PASS**；选定音色真实合成成功 |
| 语音输入 | `tests/test_asr.py` + 真实 Vosk 模型 | 文本归一化/缺模型/假流录音/partial/状态 **7/7 PASS**；中文 TTS 样本转 16k WAV 后识别出“你好我是安迪” |
| 解绑独立性 | `set_language_mode` / `set_voice_mode` / `pick_profile` | 切语种不改音色、切音色不改语种；`follow` 按语种自动选音色；跨语言组合给出提示但不拦截 **PASS** |
| 跨语言合成抽样 | 中文文本 + `en-GB`、英文文本 + `zh-CN`、中文文本 + `en-US` | **3/3 合成成功**；只证明接口接受组合，音质是否自然未主观评分，样本在 `logs/voice_cross/` |
| 语种实跑 | `brain.ask_baymax("你是谁？")` 切到 en-GB / en-HK / en-US / en-CA / zh-TW | 中文提问分别得到英文/繁體中文回复；`zh-CN` 与 `auto` 保持中文 |
| 基本问答校准 | `tests/test_basic_answers.py` + `ask_baymax` 实跑 | 中英星期/日期/时间 **16/16 PASS**；中英文错误星期/时间均按本机时钟纠正 |
| GUI 全流程 | `scripts/smoke_gui.py` | 建任务 → 对话 → 工具结果 → 提醒浮层 → 截图 |
| 窗口自检 | `python main.py --selftest` | 11 项检查；配好 `.env` 与 ASR 模型时全 OK，缺 key 仅“对话核心”FAIL |
| Phase 1 记忆/知识 | `tests/test_memory_blocks.py`、`tests/test_knowledge.py`、`tests/test_review.py` | 五类块、replace 历史、consolidation、MD/DOCX/PDF 导入、citation 注入、周报 **11/11 PASS** |
| Phase 1 可复现评测 | `scripts/memory_blocks_eval.py` | 稳定块/时间变化、冲突事实、跨文档引用 **3/3 PASS** |
| 并发写 | 8 线程建任务 | 0 错误、8 条全在、无重复 |

未覆盖：长时间挂机跨天、真实到点触发、100 次混合读写压测、多用户 / 多设备、真实第三方 MCP server 兼容性、真人麦克风端到端识别、嘈杂环境识别率。缺陷与修法见 `docs/TEST_REPORT.md`。

---

## 路线图

- [x] 三线任务看板与流式对话
- [x] 9 个内置工具与 function calling 循环
- [x] 三层记忆与 embedding-3 语义检索
- [x] 提醒心跳、启动补发与错过计数
- [x] 回归测试、记忆评测、任务评测
- [x] MCP 客户端框架（stdio、工具发现、权限门）
- [x] 语音播报（edge-tts + SAPI 兜底）
- [x] 语音输入（ASR，点击开始/停止，离线 Vosk）
- [x] Phase 0 事件运行时、轨迹、停止生成
- [x] Phase 1 五类记忆块、改值历史、记忆面板、知识空间、检索评测、周复盘
- [ ] 远程 MCP（HTTP/SSE）与工具级权限配置
- [ ] Windows 安装包

---

## 安全与隐私

- API Key 只放在本地 `.env`，仓库只保留 `.env.example` 占位符。
- 任务、提醒、对话记录、向量索引全部存在本地 SQLite。
- 对话内容会发送给智谱 API 用于生成回复和 embedding；除此之外没有额外上报。
- 本项目为个人学习与自用项目，暂未指定开源许可证。
