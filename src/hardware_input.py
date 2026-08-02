from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

_interception_inited = False
_serial: Any = None


@dataclass
class HardwareStatus:
    interception: bool
    interception_detail: str
    serial: bool
    serial_detail: str


def probe_hardware(serial_port: str = "", serial_baud: int = 115200) -> HardwareStatus:
    inter_ok, inter_detail = False, "未检测"
    try:
        import interception

        try:
            interception.auto_capture_devices(keyboard=True, mouse=False, verbose=False)
            inter_ok, inter_detail = True, "驱动已就绪"
        except Exception as exc:  # noqa: BLE001
            inter_ok, inter_detail = False, f"驱动未就绪: {exc}"
    except Exception as exc:  # noqa: BLE001
        inter_ok, inter_detail = False, f"库不可用: {exc}"

    ser_ok, ser_detail = False, "未配置端口"
    if serial_port.strip():
        try:
            import serial  # type: ignore

            with serial.Serial(serial_port.strip(), serial_baud, timeout=0.2) as ser:
                ser_ok = ser.is_open
                ser_detail = f"已连接 {serial_port}"
        except Exception as exc:  # noqa: BLE001
            ser_ok, ser_detail = False, f"{serial_port} 失败: {exc}"
    return HardwareStatus(inter_ok, inter_detail, ser_ok, ser_detail)


def _ensure_interception() -> None:
    global _interception_inited
    import interception

    # 每次发键前确保设备句柄有效（部分环境休眠后会丢）
    interception.auto_capture_devices(keyboard=True, mouse=False, verbose=False)
    _interception_inited = True


def send_interception(key: str, hold_ms: int = 100) -> tuple[bool, str]:
    """通过 Interception 驱动发键。"""
    try:
        import interception
    except Exception as exc:  # noqa: BLE001
        return False, f"未安装 interception-python: {exc}"

    name = key.strip().lower()
    try:
        _ensure_interception()
    except Exception as exc:  # noqa: BLE001
        return False, f"驱动未就绪: {exc}"

    try:
        # press 内部处理完整按下/抬起；再补一次 down/up 提高兼容性
        if hasattr(interception, "press"):
            try:
                interception.press(name)
                return True, "interception.press"
            except TypeError:
                # 旧版可能不接受额外参数
                interception.press(name)
                return True, "interception.press"

        interception.key_down(name)
        time.sleep(max(hold_ms, 1) / 1000.0)
        interception.key_up(name)
        return True, "interception.downup"
    except Exception as exc:  # noqa: BLE001
        try:
            interception.key_down(name)
            time.sleep(max(hold_ms, 1) / 1000.0)
            interception.key_up(name)
            return True, "interception.downup"
        except Exception as exc2:  # noqa: BLE001
            return False, f"Interception 发键失败: {exc} / {exc2}"


def send_serial_hid(
    key: str,
    hold_ms: int = 80,
    *,
    port: str,
    baud: int = 115200,
) -> tuple[bool, str]:
    """通过 Arduino Leonardo / Pro Micro 等 USB-HID 板发真实硬件按键。"""
    global _serial
    try:
        import serial  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return False, f"未安装 pyserial: {exc}"

    if not port.strip():
        return False, "未配置 serial_port（如 COM3）"

    try:
        if _serial is None or not getattr(_serial, "is_open", False):
            _serial = serial.Serial(port.strip(), baud, timeout=0.3)
            time.sleep(0.3)
        cmd = f"TAP:{key.strip().lower()}:{max(hold_ms, 1)}\n"
        _serial.write(cmd.encode("ascii", errors="ignore"))
        _serial.flush()
        return True, f"serial_hid:{port}"
    except Exception as exc:  # noqa: BLE001
        _serial = None
        return False, f"串口 HID 失败: {exc}"


def close_serial() -> None:
    global _serial
    if _serial is not None:
        try:
            _serial.close()
        except Exception:
            pass
        _serial = None
