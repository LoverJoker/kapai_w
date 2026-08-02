# 下载中文离线语音模型（约 42MB）
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$modelDir = Join-Path $root "models"
$name = "vosk-model-small-cn-0.22"
$dest = Join-Path $modelDir $name
$zip = Join-Path $modelDir "$name.zip"
$url = "https://alphacephei.com/vosk/models/$name.zip"

New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
if (Test-Path (Join-Path $dest "am")) {
    Write-Host "模型已存在: $dest"
    exit 0
}

Write-Host "下载 $url ..."
Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
Expand-Archive -Path $zip -DestinationPath $modelDir -Force
Write-Host "完成: $dest"
