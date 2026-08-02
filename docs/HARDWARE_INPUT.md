# 按键方案

当前默认：**Interception 驱动代按**（已在本机验证可对 LoL 发 W）。

## Interception（默认）

```json
"key_backend": "interception"
```

- 驱动需已安装并重启过（`install-interception.exe /install`）
- 测 W：`Ctrl+Alt+Q` 或浮层「测W」
- 选牌：黄/红/蓝按钮、`Ctrl+Alt+1/2/3`、或语音

### 自动 / 辅助

- **自动**：代按 W 开洗牌 → 检测到目标色 → 再代按 W 锁定  
- **辅助**：你先按 W，程序只负责锁色时代按  

若游戏因驱动起不来：管理员执行 `install-interception.exe /uninstall` 后重启，并把 `key_backend` 改为 `"prompt"`。

## 备选

| 值 | 说明 |
|--|--|
| `prompt` | 只蜂鸣提醒，不代按 |
| `serial_hid` | Arduino 真 USB 键盘（需板子 + `serial_port`） |
