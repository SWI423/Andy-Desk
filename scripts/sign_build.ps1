# 给 Andy.exe 与安装包做 Authenticode 签名（需要已购买的代码签名证书）
# 用法：
#   pwsh scripts/sign_build.ps1 -Path dist\Andy\Andy.exe
#   pwsh scripts/sign_build.ps1 -Path dist\installer\Andy-Setup-1.0.0.exe
# 证书：装在当前用户“个人”证书库，或通过 -Pfx 指定 .pfx 与密码
# 时间戳：默认 DigiCert（签名后长期有效）

param(
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$Thumbprint = $env:ANDY_CERT_THUMBPRINT,
    [string]$Pfx = "",
    [string]$PfxPassword = $env:ANDY_CERT_PASSWORD,
    [string]$TimestampUrl = "http://timestamp.digicert.com"
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath $Path)) { throw "找不到待签名文件：$Path" }

$signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    $kits = @(
        "C:\Program Files (x86)\Windows Kits\10\bin",
        "C:\Program Files\Windows Kits\10\bin"
    )
    foreach ($base in $kits) {
        if (-not (Test-Path -LiteralPath $base)) { continue }
        $signtool = Get-ChildItem -LiteralPath $base -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match "x64" } |
            Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
        if ($signtool) { break }
    }
}
if (-not $signtool) {
    throw "没有找到 signtool.exe；请安装 Windows SDK（Signing Tools）后重试"
}

if ($Pfx) {
    if (-not (Test-Path -LiteralPath $Pfx)) { throw "找不到证书文件：$Pfx" }
    & $signtool sign /fd SHA256 /f $Pfx /p $PfxPassword /tr $TimestampUrl /td SHA256 $Path
} elseif ($Thumbprint) {
    & $signtool sign /fd SHA256 /sha1 $Thumbprint /tr $TimestampUrl /td SHA256 $Path
} else {
    throw ("没有可用证书。请设置 ANDY_CERT_THUMBPRINT（证书指纹），" +
           "或用 -Pfx 指定 .pfx。未签名也能运行，但 SmartScreen 会提示未知发布者。")
}
if ($LASTEXITCODE -ne 0) { throw "签名失败，退出码 $LASTEXITCODE" }

& $signtool verify /pa /v $Path
if ($LASTEXITCODE -ne 0) { throw "签名校验失败，退出码 $LASTEXITCODE" }
Write-Host "已签名并通过校验：$Path"
