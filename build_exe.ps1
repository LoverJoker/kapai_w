# 打包为 Windows exe（单目录，启动更快）
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m pip install -r requirements.txt
python -m PyInstaller `
  --noconfirm `
  --clean `
  --windowed `
  --name "TFCardPicker" `
  --add-data "config.json;." `
  --hidden-import "pynput.keyboard._win32" `
  --hidden-import "pynput.mouse._win32" `
  main.py

Write-Host ""
Write-Host "打包完成: dist\TFCardPicker\TFCardPicker.exe"
Write-Host "请把 config.json 与 exe 放在同目录，或直接使用 dist 目录中的文件。"
