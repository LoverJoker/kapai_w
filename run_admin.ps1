# 以管理员权限启动（部分机器上 keyboard 注入需要）
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Start-Process -FilePath "python" -ArgumentList "main.py" -Verb RunAs
