# Andy 打包脚本（Windows / PowerShell 7）
# 用法：
#   pwsh packaging/build.ps1              # 直接构建，复用 build/ 缓存
#   pwsh packaging/build.ps1 -Clean       # 先清 build/ dist/ 再构建
#   $env:ANDY_PYTHON = "D:\...\python.exe"; pwsh packaging/build.ps1
# 产物：dist/Andy/Andy.exe（onedir，整个 Andy 目录一起分发）

param([switch]$Clean)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = if ($env:ANDY_PYTHON) { $env:ANDY_PYTHON } else { "python" }

Push-Location $root
try {
    if ($Clean) {
        foreach ($dir in @("build", "dist")) {
            $target = Join-Path $root $dir
            if (Test-Path -LiteralPath $target) {
                Remove-Item -LiteralPath $target -Recurse -Force
            }
        }
    }

    Write-Host "== 检查 PyInstaller =="
    & $python -m PyInstaller --version
    if ($LASTEXITCODE -ne 0) {
        throw "没有安装 PyInstaller：$python -m pip install pyinstaller"
    }

    Write-Host "== 构建 onedir =="
    & $python -m PyInstaller --noconfirm --clean "packaging\andy.spec"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败，退出码 $LASTEXITCODE" }

    $exe = Join-Path $root "dist\Andy\Andy.exe"
    if (-not (Test-Path -LiteralPath $exe)) { throw "没有找到产物 $exe" }

    $note = @"
Andy 便携版（onedir）
1. 双击 Andy.exe 启动；首次启动会弹设置向导（填 API Key / 选模型 / 测麦克风）。
2. 数据不放在程序目录：默认在 %LOCALAPPDATA%\Andy（数据库、日志、能力目录）。
   想改位置：启动前设置环境变量 ANDY_HOME。
3. 升级：替换整个 Andy 目录即可，用户数据不受影响。
4. 未签名，Windows SmartScreen 可能提示“未知发布者”，选择“仍要运行”。
5. 命令行自检：Andy.exe --selftest（3.5 秒后自动退出，截图存 logs\selftest_window.png）
"@
    Set-Content -LiteralPath (Join-Path $root "dist\Andy\运行说明.txt") -Value $note -Encoding utf8BOM

    $size = (Get-ChildItem -LiteralPath (Join-Path $root "dist\Andy") -Recurse -File |
             Measure-Object -Property Length -Sum).Sum / 1MB
    Write-Host ("== 完成：{0}（{1:N1} MB）==" -f $exe, $size)
} finally {
    Pop-Location
}
