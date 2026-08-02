# Interception 驱动无法在此脚本内静默安装（需手动下载官方包）。
# 本脚本只打开下载页与说明。

$ErrorActionPreference = "Stop"
Start-Process "https://github.com/oblitum/Interception/releases"
Write-Host ""
Write-Host "1) 下载并解压 Interception"
Write-Host "2) 管理员 CMD 执行: install-interception.exe /install"
Write-Host "3) 重启电脑"
Write-Host "4) 本项目 config.json 设置 key_backend = interception"
Write-Host "5) 运行 python main.py ，按 F10 测 W"
Write-Host ""
Write-Host "若游戏因此无法启动，管理员执行: install-interception.exe /uninstall 后重启"
Write-Host "详细说明见 docs\HARDWARE_INPUT.md"
