# Andy 打包说明（P3-4 / P3-6）

## 前置

- Windows 10/11、Python 3.10（当前验证环境为 conda `baymax`，`D:\prgramf\Anaconda3\envs\baymax\python.exe`）
- `python -m pip install pyinstaller`（纯发布依赖，日常开发不必装）
- `python -m pip install -r requirements.txt`

## 构建

```powershell
pwsh packaging/build.ps1              # 复用 build/ 缓存
pwsh packaging/build.ps1 -Clean       # 先清 build/、dist/
$env:ANDY_PYTHON = "D:\...\python.exe"; pwsh packaging/build.ps1
```

产物：`dist/Andy/Andy.exe` + `dist/Andy/_internal/`，整个目录一起分发；脚本会顺便写 `dist/Andy/运行说明.txt`。

## 冒烟

```powershell
python scripts/smoke_package.py
```

它在临时目录设 `ANDY_HOME`，启动 `Andy.exe --selftest`，检查：进程 0 退出、`data/baymax.db`、`logs/baymax.log`、`logs/selftest_window.png`、`capabilities/recipes/morning_brief.yaml` 都在临时目录，且没有写回 exe 目录；日志里 17 个模块健康检查全 OK。

本次结果：**10/10 PASS**，产物 189.6 MB，8.3 秒完成自检退出。

## spec 里为什么手动收 DLL

conda 环境把运行时 DLL 放在 `Library\bin`（不在 `sys.path`），PyInstaller 默认不收：

- 缺 `sqlite3.dll` → `ImportError: DLL load failed while importing _sqlite3`
- 缺 `libssl-3-x64.dll` / `libcrypto-3-x64.dll` → 导入 openai/httpx 时卡在 Windows“缺少 DLL”对话框，表现为**启动一直无响应、没有日志**

`packaging/andy.spec` 因此把 `sys.base_prefix\Library\bin\*.dll` 全部作为 binaries 收进 `_internal`。如果换 conda 环境后启动无响应，先看这两个文件在不在。

## 路径与升级

- 打包后 `APP_DIR` = exe 所在目录，`USER_DATA_DIR` = `%LOCALAPPDATA%\Andy`（可用 `ANDY_HOME` 覆盖）。
- 数据库/日志/能力目录都在 `USER_DATA_DIR`；升级只替换程序目录。
- 首次启动会弹设置向导；`--selftest` 不弹，方便自动化冒烟。

## 没有第二台电脑时怎么验

“干净机器”要验的其实只有三件事：缺不缺 DLL、会不会偷偷用系统 Python、目标机策略拦不拦。前两件在本机就能严格验：

```powershell
# 1) 静态依赖：产物导入的 DLL 是否都能由 _internal / 系统目录 / 系统 API Set 满足
python scripts/check_package_deps.py

# 2) 砍掉 PATH，只留系统目录，用临时数据目录跑自检
$tmp = Join-Path $env:TEMP "andy_clean"
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
$env:ANDY_HOME = $tmp
Start-Process .\dist\Andy\Andy.exe -ArgumentList '--selftest' -Wait
```

2026-11-29 实测：解析 245 个二进制（包内 227 个），仅 6 个 `api-ms-win-*` API Set，全部可解析，**PASS**；砍 PATH 后 exit 0、10.8 秒、17 次 `: OK`、无 FAIL。包内已带 `vcruntime140*.dll`、`msvcp140*.dll` 与 15 个 `api-ms-win-crt-*.dll`。

第三件必须真机，可选：

| 方式 | 成本 | 能额外发现 |
|---|---|---|
| 借一台电脑（U 盘拷 `dist\Andy`） | 5 分钟 | SmartScreen、杀软误报、首次向导、真实对话 |
| VirtualBox/VMware + 微软 Win10/11 评估版 ISO | 一次性下载约 5GB，之后可复用 | 缺系统组件、无 Python 环境、纯净首次启动 |
| 云 Windows 实例按小时计费 | 约几元/小时 | 同上，但省下载；注意选带桌面体验的镜像 |
| GitHub Actions `windows-latest` | 免费 | 只能验 CI 重建的包，验不了本地这个包 |

本机是 Windows 10 **家庭中文版**，没有 Windows 沙盒组件（家庭版不提供），Hyper-V 也不可用，所以沙盒路线走不通。

## 已知限制

- 未签名，SmartScreen 会提示“未知发布者”。
- Vosk 语音模型（约 42 MB）不随包分发，需要放到 `USER_DATA_DIR\models\vosk-model-small-cn-0.22`。
- `desktop_click` 需要额外安装 `uiautomation`。
- 启动冒烟（`smoke_package.py` 10/10）与静态依赖核查都只在当前这台机器完成；**仍没在“从未装过 Python 的干净 Windows”上真机跑过**，见上一节的三条替代路线。

