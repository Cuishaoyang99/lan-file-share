#Requires -Version 5.0
$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$app = Join-Path $root "app.py"
if (-not (Test-Path -LiteralPath $app)) {
    throw "未找到 app.py: $app"
}

$pythonw = $null
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if ($py) {
    $dir = Split-Path -Parent $py
    $candidate = Join-Path $dir "pythonw.exe"
    if (Test-Path -LiteralPath $candidate) { $pythonw = $candidate }
}
if (-not $pythonw) {
    $w = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
    if ($w) { $pythonw = $w }
}
if (-not $pythonw) {
    throw "未找到 pythonw.exe。请安装 Python 并勾选「Add python.exe to PATH」。"
}

$startup = [Environment]::GetFolderPath("Startup")
$lnkPath = Join-Path $startup "文件分享服务.lnk"

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$app`""
$shortcut.WorkingDirectory = $root
$shortcut.WindowStyle = 7
$shortcut.Description = "局域网文件分享（无窗口，不打开浏览器）"
$shortcut.Save()

Write-Host "已写入启动项: $lnkPath" -ForegroundColor Green
Write-Host "使用 pythonw 后台运行；重启后自动启动。日志: $(Join-Path $root 'share_server.log')"
Write-Host "卸载请运行: 开机自启动-卸载.ps1"
