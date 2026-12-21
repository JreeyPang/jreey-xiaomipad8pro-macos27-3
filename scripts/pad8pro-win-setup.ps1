#Requires -Version 5.1
<#
.SYNOPSIS
    小米平板 8 Pro (piano) Windows 11 编译宿主机环境一键初始化脚本（适用于 16 GB 内存宿主）。
.DESCRIPTION
    1. 写入优化后的 .wslconfig（开启嵌套虚拟化 KVM、10GB 内存 + 16GB D 盘 Swap）
    2. 安装 Android Platform-Tools (adb / fastboot)
    3. 安装 usbipd-win（可选）
    4. 安装 WSL2 Ubuntu 24.04 并尝试开启稀疏虚拟磁盘模式以支持空间回收
#>
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# Auto-elevate to Administrator if not already elevated
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host '正在请求管理员权限以安装 WSL2、Ubuntu 24.04 与 Platform-Tools...' -ForegroundColor Yellow
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $MyInvocation.MyCommand.Path))
    Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -Verb RunAs
    exit 0
}

Write-Host '======================================================' -ForegroundColor Cyan
Write-Host ' 小米平板 8 Pro (piano) Windows 侧编译环境一键安装脚本' -ForegroundColor Cyan
Write-Host '======================================================' -ForegroundColor Cyan

# 1. Ensure .wslconfig exists
$wslCfg = Join-Path $env:USERPROFILE '.wslconfig'
if (-not (Test-Path $wslCfg)) {
    Write-Host "`n[1/4] 写入 $wslCfg ..." -ForegroundColor Green
    $swapDrive = if (Test-Path 'D:\') { 'D:\\wsl-swap.vhdx' } else { 'C:\\wsl-swap.vhdx' }
    $cfgContent = @"
[wsl2]
nestedVirtualization=true
processors=12
memory=10GB
swap=16GB
swapFile=$swapDrive
"@
    Set-Content -Path $wslCfg -Value $cfgContent -Encoding ASCII
} else {
    Write-Host "`n[1/4] 检测到 $wslCfg 已存在，保留当前配置：" -ForegroundColor Green
    Get-Content $wslCfg
}

# 2. Check / Install Android Platform-Tools (adb & fastboot)
Write-Host "`n[2/4] 检查 Android Platform-Tools (adb / fastboot)..." -ForegroundColor Green
$hasAdb = Get-Command adb -ErrorAction SilentlyContinue
$hasFb  = Get-Command fastboot -ErrorAction SilentlyContinue
if (-not ($hasAdb -and $hasFb)) {
    winget install --exact --id Google.PlatformTools --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "已安装: $($hasAdb.Source)"
}

# 3. Check / Install usbipd-win (optional)
Write-Host "`n[3/4] 检查并安装 usbipd-win（可选，也推荐直接使用 Windows USB 桥接）..." -ForegroundColor Green
$hasUsbipd = Get-Command usbipd -ErrorAction SilentlyContinue
if (-not $hasUsbipd) {
    winget install --exact --id dorssel.usbipd-win --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "已安装: $($hasUsbipd.Source)"
}

# 4. Install WSL2 + Ubuntu 24.04
Write-Host "`n[4/4] 安装 WSL2 与 Ubuntu 24.04..." -ForegroundColor Green
$existing = ''
try {
    $existing = (wsl -l -q 2>$null | Out-String) -replace "`0", ''
} catch {
    $existing = ''
}

if ($existing -match 'Ubuntu-24\.04') {
    Write-Host '检测到 Ubuntu-24.04 已安装。' -ForegroundColor Yellow
} else {
    Write-Host '正在执行 wsl --install -d Ubuntu-24.04（如下载较慢请耐心等待）...'
    wsl --install -d Ubuntu-24.04
}

# Try enabling sparse VHD for automatic space reclamation
try {
    $checkAgain = (wsl -l -q 2>$null | Out-String) -replace "`0", ''
    if ($checkAgain -match 'Ubuntu-24\.04') {
        Write-Host "`n尝试开启 Ubuntu-24.04 稀疏模式以支持磁盘空间回收..." -ForegroundColor Green
        wsl --shutdown
        wsl --manage Ubuntu-24.04 --set-sparse true
    }
} catch {
    Write-Host '提示：首次初始化 Ubuntu-24.04 账户后，可手动执行：wsl --manage Ubuntu-24.04 --set-sparse true' -ForegroundColor Yellow
}

Write-Host "`n======================================================" -ForegroundColor Cyan
Write-Host ' Windows 侧安装步骤执行完毕！' -ForegroundColor Green
Write-Host ' 下一步：' -ForegroundColor White
Write-Host ' 1) 若上方提示需要重启电脑，请先重启 Windows。' -ForegroundColor White
Write-Host ' 2) 从开始菜单打开 "Ubuntu 24.04"，设置 Linux 用户名和密码。' -ForegroundColor White
Write-Host ' 3) 在 Ubuntu 终端中运行本仓库的 scripts/pad8pro-ubuntu-setup.sh。' -ForegroundColor Yellow
Write-Host '======================================================' -ForegroundColor Cyan
Read-Host '按回车键关闭窗口'
