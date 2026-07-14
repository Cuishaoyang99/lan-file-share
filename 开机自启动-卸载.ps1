#Requires -Version 5.0
$startup = [Environment]::GetFolderPath("Startup")
$lnkPath = Join-Path $startup "文件分享服务.lnk"
if (Test-Path -LiteralPath $lnkPath) {
    Remove-Item -LiteralPath $lnkPath -Force
    Write-Host "已移除启动项: $lnkPath" -ForegroundColor Green
} else {
    Write-Host "未找到快捷方式，可能已卸载。" -ForegroundColor Yellow
}
