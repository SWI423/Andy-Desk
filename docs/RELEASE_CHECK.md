# v1.0 发布验收记录

日期：2026-11-30  
环境：Windows 10.0.26200、Python 3.10.21（conda `baymax`）、PyInstaller 6.22.3

## 0. 本轮体验修复（2026-11-30）

| 反馈 | 落地 |
|---|---|
| 三线看板统计卡不能点 | 三张卡改为 `ClickableFrame`：今日到期/进行中弹任务清单，双击或“打开”跳到对应页并选中；待提醒直接切提醒页 |
| 编辑任务时间改不了 | 截止拆成 `QDateEdit + QTimeEdit`，始终可编辑，加浅色日历、列表头与“今天/明天/明早”快捷按钮 |
| 权限声明有边框、显眼 | 聊天中的等待确认改为居中浅灰 11.5px 无边框 `metaText`，不再用黄色边框气泡 |
| 提醒不能编辑/没铃声 | 提醒页加“编辑”“铃声”；双击行或点提醒气泡进入编辑；铃声支持导入本地 wav/mp3/ogg、试听、恢复默认、关闭 |
| 找不到模型密钥入口 | 顶部新增“设置”，复用三步向导；保存写用户目录 `.env`，模型/Key 改动后重启完全生效 |
| Andy 输出排版 | 流式阶段纯文本；结束后把 Markdown 段落、粗体、行内代码、代码块、标题、列表转富文本，HTML 先转义 |
| 说“删光提醒”却还剩一条 | 新增 `reminder_delete` 工具（按 id/内容/全部），`reminder_list` 默认含停用并返回 `enabled`；英文完成声明也纳入拦截 |
| 问“今天有什么安排”答不出来 | 新增 `core/agenda.py`：`overview_today` 支持 today/tomorrow/week 并返回提醒内容；明细直接注入【今日状态】；日程意图首轮锁定工具；“我无法提供/你自己去看任务列表”这类假不会用本地汇总替换 |
| 气泡脚注总写 function calling | 脚注默认只显示时间；真调了工具才补“调用了 overview_today”。截图里那一轮 `tools_called` 为空，脚注却写 function calling，等于替模型圆谎 |
| “删除提醒的内容”答成英文、还念参数名 | 删除意图缺目标时本地先列候选问一句（`brain.reminder_delete_needs_target`），不调模型；模型把 `reminder_id/content` 念给用户的问题用提示词和兜底清单双重拦；`force_tool_for` 支持省略“提醒”二字的说法（“删掉交电费”） |
| 应用没有自定义图标 | 新增 `resources/andy_icon.png`（1024）与 `resources/andy_icon.ico`（16–256 七档）；`main._apply_app_icon` 设窗口/任务栏图标，`andy.spec` 用 ico 作 exe 资源 |
| 日程回答只说了几条、漏掉其余 | 新增回复覆盖校验 `agenda.missing_items/cover`：本地条目逐条核对回复，缺哪条在末尾补“另外还有：…”；原文不动、不调模型；问“最要紧的”只核对逾期与到期 |
| 补齐后界面仍显示模型原文 | 流式结束后若最终回复与流式内容不一致（本地兜底或补漏项），气泡整段替换（`MessageBubble.set_text` / `ChatView.set_current_text`），不再保留漏项版本 |
| 启动补发提醒时窗口报 `AttributeError: settings` | 调度器 `start()` 从 `__init__` 前段移到界面、设置、气泡就绪之后；到期提醒补发不再打到半成品窗口 |

## 1. 自动化回归

```powershell
python -m pytest tests -q
```

结果：**223 passed**（19.77 秒）。新增 `tests/test_reminder_edit.py` 7 项：提醒编辑保留停用状态、空内容拒绝、默认铃声生成、清单含停用、全删、同名拒绝猜、删除/查看意图锁定、英文完成声明拦截。新增 `tests/test_agenda.py` 8 项：范围与意图识别、任务与提醒合并、空范围明说“没有”、工具返回提醒内容、上下文注入明细、日程意图锁定工具、假不会识别、假不会回复被本地汇总替换。新增 `tests/test_reminder_delete_intent.py` 4 项：缺目标识别、缺目标不调模型且列候选、指定目标但模型拒调时回退候选、省略“提醒”二字的删除意图仍锁定工具。新增 `tests/test_agenda_coverage.py` 6 项：缩写容忍与两字标题只认原文、只补缺失条目且原文不改、完整回复不动、focus 模式跳过进行中与提醒、英文补齐文案、模型只报一条时由本地补出另一条。

专项：

- `tests/test_mcp.py`：stdio、远程 HTTP、工具级 `deny`。
- `tests/test_permissions.py`：级别策略、工具级 `allow/deny` 覆盖。
- `tests/test_browser.py`：静态抓取、无头 DOM 回退、无浏览器降级。

## 2. 打包产物

```powershell
pwsh packaging/build.ps1 -Clean
python scripts/smoke_package.py
python scripts/check_package_deps.py
```

| 项目 | 结果 |
|---|---|
| 产物 | `dist\Andy\Andy.exe`，onedir，192.9 MB（含应用图标资源） |
| 冒烟 | 10/10 通过，自检约 8.7 秒退出 |
| 数据落盘 | 数据库、日志、截图、能力目录全部在 `ANDY_HOME`，未写回 exe 目录 |
| 静态依赖 | 250 个 PE、232 个包内二进制，全部 DLL 可由包内/系统目录/API Set 满足 |
| 桌面点击 | 打包后 `uiautomation` 根控件可访问，自检日志 `桌面控件点击: OK` |
| 资源 | `_internal\resources\chevron_down.png` 已随包，日期下拉箭头不会丢 |

打包注意：`uiautomation` 的 `bin\UIAutomationClient_VC140_*.dll` 必须随包收集（`andy.spec` 已用 `collect_data_files`），只加 `hiddenimports` 会在干净机器上缺 DLL。

## 3. 最小环境启动（干净机替代验收）

```powershell
$env:PATH = "C:\Windows\system32;C:\Windows"
$env:ANDY_HOME = "<全新空目录>"
.\dist\Andy\Andy.exe --selftest
```

结果：退出码 0；17 个模块健康检查全 OK；`桌面控件点击: OK`；截图生成；模型配置与语音模型按预期提示缺失。

**边界**：这是在同一台装过 Python 的机器上、用最小 `PATH` + 全新数据目录做的替代验收，**不等于**在真正没有 Python 的独立 Windows 上跑过。静态依赖检查已排除包外 DLL 依赖，但仍建议在一台干净机器或全新虚拟机做最终确认。

## 4. 远程 MCP 与工具级权限

已实现：

- stdio 与 Streamable HTTP 两种传输；HTTP 支持 `application/json`、`text/event-stream`、`Mcp-Session-Id`。
- `headers` 支持 `${ENV_VAR}` 展开。
- `tools: {"工具名": "read|confirm|deny"}` 工具级覆盖，`deny` 在执行前直接拒绝。
- `.env` 的 `TOOL_PERMISSIONS=工具:allow|confirm|deny` 可做全局工具级覆盖。

示例见 `mcp_servers.example.json` 的 `remote_example`。

## 5. 浏览器动态渲染

静态正文少于 200 字或 `dynamic=true` 时，调用本机 Edge/Chrome：

```text
--headless=new --dump-dom --virtual-time-budget=4000
```

使用临时 profile，结束后清理；没有浏览器时保留静态结果并说明，不报“整页失败”。

## 6. 安装器与代码签名（未产出二进制）

已交付脚本：

- `packaging/andy_installer.iss`：Inno Setup 6，装到 `%LOCALAPPDATA%\Programs\Andy`，不需要管理员，卸载不删用户数据。
- `scripts/sign_build.ps1`：`signtool` 签名 + `verify /pa`。
- `packaging/build.ps1 -Installer [-CertThumbprint <指纹>]`：构建后编译安装包，可选先签名。

**未完成**：本机没有 `iscc.exe`、`signtool.exe` 和代码签名证书，因此 `Andy-Setup-1.0.0.exe` **没有实际编译**，exe **没有签名**。

补做步骤：

1. 安装 Inno Setup 6（`winget install JRSoftware.InnoSetup`）。
2. 安装 Windows SDK 的 Signing Tools，或把 `signtool.exe` 加入 `PATH`。
3. 准备代码签名证书，记下指纹（`Cert:\CurrentUser\My`）。
4. 运行：

```powershell
pwsh packaging/build.ps1 -Clean -Installer -CertThumbprint <指纹>
```

没有证书时去掉 `-CertThumbprint`，只生成未签名安装包。

## 7. 界面截图

`logs/ui_shots_round2`：7 个页面、新建/编辑任务、编辑提醒、统计卡清单、设置向导、权限弹窗、日历弹层、默认窗口，共 18 张。  
`logs/ui_empty_test`：空状态与 Toast。  
行为核对：`python logs/_verify_round2.py`，输出 `ALL OK`（统计卡点击、日期/时间拼接、提醒编辑、气泡点击、Markdown 转义、设置入口、清单跳转）。  
真实模型验证：`python logs/_live_delete_test.py`，在临时库建 2 条提醒后说“把提醒都删了，一条不留”，工具调用为 `reminder_delete {"all": true}`，删后清单为空。  
真实模型验证（日程）：`python logs/_live_agenda_test.py "今天有什么安排"`，临时库无任务、只有 1 条 23:00 提醒时，工具调用为 `overview_today {"scope":"today"}`，回复“今天有一个提醒，是在晚上23点提醒你备考六级一小时。没有其他安排。”；换 `"明天有什么安排"` 得“明天没有到期的任务，也没有提醒。”；换 `"这周有什么安排"` 正确带上逾期项与本周提醒。`ANDY_TEST_LANG=en-HK` 时同一问题改用英文复述同一批条目，说明语种设置与数据供给互不影响。

离屏验证（覆盖校验 + 显示路径）：`python logs/_coverage_gui_check.py`，先在测试库插一条 5 分钟前到期的提醒再建窗口 —— 启动补发气泡正常出现（不再 `AttributeError`）；随后模拟“流式先说了 1 条、最终回复补了第 2 条”，气泡内容是补齐后的整段，旧原文不重复、不残留，输出 `COVERAGE GUI OK`。
