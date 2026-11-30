# Andy 交接文档（新窗口从这里开始）

最后更新：2026-11-30 14:10
项目：`D:\my_project\PythonProject\Baymax_pro`
仓库：`https://github.com/SWI423/Andy-Desk.git`，分支 `main`
最新提交：`da8c181 日程回复覆盖校验：漏哪条补哪条`，工作区干净
当前运行实例：源码 `pythonw main.py`，PID `34156`

> 新窗口只需做两件事：先读这份文档，再按「7. 新窗口开场提示词」把任务贴进第一句。不要凭记忆改代码，所有行号以当场 Grep 为准。

---

## 1. 一分钟上手

### 1.1 运行

```powershell
cd D:\my_project\PythonProject\Baymax_pro
& "D:\prgramf\Anaconda3\envs\baymax\python.exe" main.py        # 前台，有控制台
& "D:\prgramf\Anaconda3\envs\baymax\pythonw.exe" main.py       # 无控制台，日常用这个
```

打包版：`dist\Andy\Andy.exe`（整个 `dist\Andy` 目录要一起带走，不能只拷 exe）。

### 1.2 回归与验证

| 目的 | 命令 | 当前基线 |
|---|---|---|
| 单元测试 | `python -m pytest tests -q` | **223 passed**（约 20 秒） |
| 模块健康检查 | `python main.py --selftest` | **17 个模块 OK**，3.5 秒自动退出并截图 |
| 打包冒烟 | `python scripts\smoke_package.py` | **10/10 PASS**，13 秒 |
| 日程真机 | `python logs\_live_agenda_test.py "今天有什么安排"` | 输出 `LIVE AGENDA OK` |
| 删提醒真机 | `python logs\_live_delete_intent_test.py` | 输出 `LIVE DELETE INTENT OK` |
| 覆盖校验+显示 | `python logs\_coverage_gui_check.py`（需 `QT_QPA_PLATFORM=offscreen`） | 输出 `COVERAGE GUI OK` |
| 表数/工具数 | `python logs\_table_check.py`；`python -c "import core.tools as t; print(len(t.TOOLS))"` | 13 张表 / 18 个工具 |

### 1.3 打包

```powershell
$env:ANDY_PYTHON="D:\prgramf\Anaconda3\envs\baymax\python.exe"
pwsh -NoProfile -File packaging\build.ps1 -Clean
```

产物 `dist\Andy\Andy.exe`，192.9 MB，onedir。**`-Clean` 会先删掉 `dist` 再重建；构建被打断会留下“dist 不存在”的中间态，必须重跑一次完整构建，不要以为构建完成。**

---

## 2. 项目是什么、怎么分层

单人、本机、离线优先的桌面个人助手：PyQt6 桌面 + Python 后端，单进程、单用户、本地 SQLite，不依赖云。

一条主链路：`desktop/main_window.py` 的 `ChatWorker` → `core/brain.py::ask_baymax`（流式 + 工具循环，最多 4 轮）→ `core/tools.py` 的 18 个工具 → `core/permissions.py` 五级闸门 + `core/audit.py` 全量审计 → SQLite。

| 层 | 文件 | 职责 |
|---|---|---|
| 对话核心 | `core/brain.py` | 上下文组装、工具循环、假报喜/假不会/覆盖校验四道兜底、时间校准 |
| 工具层 | `core/tools.py` | 18 个工具 schema + 实现 + 注册表 + 权限级别（约 500 行起） |
| 日程聚合 | `core/agenda.py` | 今天/明天/本周的任务+提醒统一口径，渲染与漏项校验 |
| 数据 | `core/db.py` `core/tasks.py` `core/memory.py` `core/rag.py` `core/scheduler.py` | 13 张业务表、任务三线、五类记忆块、四知识空间、提醒调度 |
| 权限与审计 | `core/permissions.py` `core/audit.py` | read / write_local / execute / network / account，工具级覆盖，脱敏记录 |
| 事件与轨迹 | `core/agent_runtime.py` `core/trajectory.py` | 六类事件协议；每轮写 `logs/trajectory.jsonl` 可回放 |
| 桌面 | `desktop/main_window.py` `desktop/theme.py` | 7 页签、气泡聊天、统计卡、权限弹窗、设置向导 |
| 提示词 | `prompts.py` | 系统提示、硬约束、fewshot、语种指令 |

数据目录：源码运行默认项目根（`D:\my_project\PythonProject\Baymax_pro`），打包版默认 `%LOCALAPPDATA%\Andy`，可用 `ANDY_HOME` 覆盖。库在 `<数据目录>\data\baymax.db`，日志与轨迹在 `<数据目录>\logs`。

---

## 3. 进度表

### 3.1 里程碑

| 里程碑 | 范围 | 状态 | 完成度 | 说明 |
|---|---|---|---|---|
| MVP | M1–M12（14 项） | 🟢 功能就绪 | 100% | 任务三线、提醒、记忆、知识、工具、打包全通 |
| 质量加固 | 测试体系 + 缺陷修复 | 🟢 完成 | 100% | 三层测试（离线审计、真机评测、记忆评测） |
| Phase 2 | 权限/审计/浏览/桌面/模型/例程 | 🟢 完成并验证 | 100% | P2-1～P2-6 |
| Phase 3 | 路径/能力目录/能力页/打包/向导/冒烟 | 🟢 完成 | 100% | 干净机器未验收 |
| V1.0 | S1–S7 | 🟡 进行中 | 3/7 | S1 MCP、S3 TTS、S4 ASR 已完成；S2/S5/S6/S7 未开始 |

> 口径提醒：`docs/PROGRESS.md` 总览里 V1.0 写的 29%（2/7）是 S4 完成前留下的旧数，以该文件 S1–S7 明细表为准（3/7）。

### 3.2 能力覆盖（现行）

| 能力域 | 覆盖 | 边界 |
|---|---|---|
| 任务管理 | 三线、优先级、截止、进度、状态、拆子任务（≤6 步）、标题模糊匹配 | 单用户，无协作 |
| 提醒 | 一次/每天/每周、30 秒心跳、启动补发、编辑、开关、铃声 | 程序退出不响 |
| 日程问答 | 今天/明天/本周，任务（逾期/到期/进行中）+ 启用的提醒带时间点 | 只读本地，不读系统日历 |
| 记忆 | 五类块（persona/human/projects/episodic/procedural）、事实抽取、向量+关键词检索、改值历史 | 复杂推理召回有上限 |
| 知识空间 | 软考/求职/Baymax/课程，PDF/DOCX/MD 导入，`[文档#片段]` 溯源 | 本地检索增强 |
| 对话与工具 | 流式、工具循环 4 轮、意图锁定、假报喜重试、时间硬拦截、停止 | 复杂多步仍依赖模型 |
| 外部只读 | 白名单站点抓取摘要 | 不执行 JS、不通用搜索 |
| 本机操作 | 白名单应用、列窗口、截图、限定点击 | 点击需 `uiautomation` |
| 能力扩展 | Skills / Recipes / Plugins / MCP（stdio+远程 HTTP）、能力页开关 | 远程 MCP 未长稳验证 |
| 语音 | Vosk 离线输入、edge-tts 朗读（SAPI 兜底）、六套音色、七档语种 | 无唤醒词 |
| 安全追溯 | 五级权限 + 工具级覆盖 + 弹窗 + 脱敏审计 + 轨迹回放 | 无账号体系 |

### 3.3 最近一轮（2026-11-30，提交 `da8c181`）

| 项目 | 状态 | 证据 |
|---|---|---|
| 回复覆盖校验（漏哪条补哪条） | 🟢 完成 | `core/agenda.py:273 mentions` / `:309 missing_items` / `:323 cover`；`core/brain.py:760` 4.4 段 |
| 补齐内容能显示到界面 | 🟢 完成 | `desktop/main_window.py:1000 set_text`、`:1158 set_current_text`、`:2416 _finish_turn` |
| 启动补发提醒的 `AttributeError` | 🟢 修复 | `desktop/main_window.py:1890` 调度器改为界面/设置就绪后启动 |
| 提示词要求逐条列全 | 🟢 完成 | `prompts.py` 工具规则第 2 条 |
| 测试 | 🟢 223 passed | 新增 `tests/test_agenda_coverage.py` 6 项 |
| 打包与冒烟 | 🟢 192.9 MB / 10-10 | `python scripts\smoke_package.py` |

覆盖校验的口径（改动前先读，别想当然）：

- 只对“日程类问题”（`agenda.is_agenda_question` 命中）生效，`task_list` 类问题不校验。
- 比对：去掉空白标点、统一小写；标题按二字片段命中率 ≥0.6（≤4 字时 0.5）；两字以内只认原文。
- 补齐方式：在回复末尾追加“另外还有：- 已逾期/到期/进行中/提醒 + 时间 + 标题”，原文不改、不调模型。
- 问“最要紧的/紧急的/优先处理”时只核对逾期与到期，跳过进行中与提醒。
- 不管：时间写错、类型说错、编造条目。

---

## 4. 已知限制（别在文档里写成已解决）

1. **安装包未产出**：本机缺 `iscc.exe`（Inno Setup），只有 onedir 便携版。
2. **exe 未签名**：缺代码签名证书，SmartScreen 会拦。
3. **干净机未验收**：目前是“最小 PATH + 全新数据目录”的替代验收。
4. **提醒依赖程序常驻**：30 秒心跳，退出不响；关机状态更不会响。
5. **检索仍串行**：记忆、知识、网页三路依次走，没有并行化。
6. **仍是单模型**：没有多 agent；是否拆、拆哪层尚未拍板（结论：只读并行值得，写入必须收敛到唯一执行器）。
7. **GUI 无单元测试**：界面改动靠 `logs/` 下的离屏脚本和 `scripts/smoke_gui.py` 验证。
8. **`logs/` 未入库**：真机验证脚本在 `.gitignore` 里，换机器要按本文命令重建。

---

## 5. 待办（按建议顺序，含验收标准）

| 优先级 | 事项 | 验收标准 |
|---|---|---|
| P0 | 只读检索并行化（记忆 / 知识 / 网页） | 同一问题首字延迟有前后对比数据；结果与串行一致；任一路失败能降级不阻塞 |
| P0 | 覆盖校验扩展到任务清单类问题（“学习上还有什么没做完”） | 漏项能被补齐；新增单测；不误判“只要最要紧的” |
| P1 | 产出安装包 `Andy-Setup-1.0.0.exe` | 装完能启动；卸载干净；数据目录可指定 |
| P1 | 代码签名 | `signtool verify` 通过；SmartScreen 不再拦 |
| P1 | 干净机验收 | 无 Python 的全新 Windows 上安装、建任务、设提醒、重启后提醒仍生效 |
| P2 | 关机/退出仍能提醒 | 明确方案（开机自启或系统计划任务）并验证 |
| P2 | 包体瘦身（192.9 MB） | Vosk 模型改首次使用下载；目标 ≤120 MB 且离线输入仍可用 |
| P2 | 评审代理（可选） | 默认关闭；只读、只出意见；不参与写入 |

未决决策（需要用户拍板，不要自行开工）：

- 多 agent：整体改造 vs 只做只读并行 + 可选评审。
- 图标是否还要进界面内部（顶部 logo / 启动页 / 空状态）。
- 安装包与签名是否现在补做（需要装工具与证书）。

---

## 6. 关键文件与行号（2026-11-30 核对）

| 关注点 | 位置 |
|---|---|
| 主对话循环 / 四道兜底 | `core/brain.py::ask_baymax`；4.1 假报喜 `:699`，4.2 假不会 `:741`，4.3 删提醒 `:749`，4.4 覆盖校验 `:760` 起 |
| 日程判定与渲染 | `core/agenda.py:79 is_agenda_question`、`:116 collect`、`:205 render`、`:236 unable_claim` |
| 覆盖校验 | `core/agenda.py:273 mentions`、`:309 missing_items`、`:323 cover` |
| 意图锁定 | `core/brain.py:282 force_tool_for`、`:321 reminder_delete_needs_target` |
| 提醒数据 | `core/tools.py` 的 `_tool_reminder_list` / `_tool_reminder_delete`；`core/scheduler.py` |
| 气泡显示 | `desktop/main_window.py:922 MessageBubble`、`:1000 set_text`、`:1031 ChatView`、`:1158 set_current_text`、`:2416 _finish_turn` |
| 启动顺序 | `desktop/main_window.py:1890 self.sched.start()`（必须在 UI 之后） |
| 打包 | `packaging/andy.spec`、`packaging/build.ps1`、`scripts/smoke_package.py` |
| 规格与验收 | `docs/SPEC.md`（FR-07 日程、FR-08 删提醒）、`docs/USER_GUIDE.md`（2.2、3.5、4.2）、`docs/RELEASE_CHECK.md`（第 0 节修复表） |

---

## 7. 新窗口开场提示词（复制即用）

```text
项目：Andy 桌面个人助手，路径 D:\my_project\PythonProject\Baymax_pro。
先读 docs\HANDOVER.md，再读 docs\SPEC.md 的相关 FR，然后再动手；不要凭记忆改代码，行号当场 Grep。

当前基线：pytest 223 passed；工具 18 个；最新提交 da8c181；dist\Andy\Andy.exe 192.9 MB，冒烟 10/10。
运行：D:\prgramf\Anaconda3\envs\baymax\python.exe main.py

这次要做：<在这里写具体任务，例如“P0 只读检索并行化”>。
要求：按 HANDOVER 第 5 节的顺序做，不擅自跳步；改完跑全量 pytest + 相关离屏脚本；同步更新 docs\RELEASE_CHECK.md；最后重新打包并跑冒烟。
注意：build.ps1 -Clean 会先删 dist，构建中断要重跑完整构建；界面改动必须补离屏验证。
```

---

## 8. 交接检查清单（交给下一个人/下一个窗口前）

- [x] 工作区干净，最新提交已推送 `origin/main`
- [x] 223 项测试通过，`--selftest` 17 模块 OK
- [x] 打包产物已重建，冒烟 10/10
- [x] 文档口径与代码一致（工具 18、表 13、体积 192.9 MB）
- [ ] 安装包 / 签名 / 干净机验收（未完成，见第 4、5 节）
