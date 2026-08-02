from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MAPVK_VK_TO_VSC = 0
SW_RESTORE = 9
SW_SHOW = 5
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

ULONG_PTR = ctypes.c_size_t

# 真正的游戏进程（对局内渲染/接收按键的那个）
# 窗口标题通常是：League of Legends (TM) Client
# 注意：这不是客户端！客户端是 LeagueClientUx.exe，标题多为 League of Legends
_GAME_PROCESS = "league of legends.exe"
_GAME_TITLE_MARKERS = ("(tm) client",)

# 客户端 / 启动器 —— 绝对不能聚焦
_CLIENT_PROCESSES = {
    "leagueclient.exe",
    "leagueclientux.exe",
    "leagueclientuxrender.exe",
    "riotclientservices.exe",
    "riotclientux.exe",
    "riot client.exe",
    "wegame.exe",
}

_VK: dict[str, int] = {
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"},
    **{str(i): 0x30 + i for i in range(10)},
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "space": 0x20,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "enter": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "alt": 0x12,
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    _anonymous_ = ("i",)
    _fields_ = [("type", wintypes.DWORD), ("i", _I)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


@dataclass
class PressResult:
    ok: bool
    detail: str
    hwnd: int | None = None
    focused: bool = False
    method: str = ""


def resolve_vk(key: str) -> int:
    name = key.strip().lower()
    if name in _VK:
        return _VK[name]
    if len(name) == 1:
        return ord(name.upper())
    raise ValueError(f"不支持的按键: {key}")


def _window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _process_name(hwnd: int) -> str:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(260)
        buf = ctypes.create_unicode_buffer(260)
        # QueryFullProcessImageNameW
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            path = buf.value.replace("/", "\\")
            return path.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def list_game_windows() -> list[tuple[int, str, str, int]]:
    """只枚举游戏端窗口。

    游戏端：进程 League of Legends.exe + 标题含 (TM) Client
    客户端：LeagueClientUx.exe / 标题 League of Legends —— 一律忽略
    """
    found: list[tuple[int, str, str, int]] = []

    @EnumWindowsProc
    def _cb(hwnd: int, _: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        proc = _process_name(hwnd)
        if proc in _CLIENT_PROCESSES:
            return True
        if proc != _GAME_PROCESS:
            return True

        title = _window_title(hwnd)
        low_title = title.lower()
        # 完美匹配：进程正确 + 标题带 (TM) Client
        if any(m in low_title for m in _GAME_TITLE_MARKERS):
            found.append((int(hwnd), title, proc, 200))
            return True
        # 兜底：进程已是游戏 exe（极少数标题异常），分更低
        if title:
            found.append((int(hwnd), title, proc, 50))
        return True

    user32.EnumWindows(_cb, 0)
    found.sort(key=lambda x: x[3], reverse=True)
    return found


def list_candidate_windows(keywords: list[str] | None = None) -> list[tuple[int, str, str, int]]:
    """兼容旧调用；keywords 已不再用于模糊匹配客户端。"""
    del keywords  # 刻意忽略，避免再命中客户端标题 "League of Legends"
    return list_game_windows()


def find_game_hwnd(keywords: list[str] | None = None) -> tuple[int | None, str]:
    del keywords
    cands = list_game_windows()
    if not cands:
        return (
            None,
            "未找到游戏端 League of Legends.exe（请先进入对局；"
            "客户端 LeagueClientUx / 标题 League of Legends 会被忽略）",
        )
    hwnd, title, proc, score = cands[0]
    return (
        hwnd,
        f"游戏端 | 进程={proc} | 标题={title}",
    )


def force_focus(hwnd: int) -> bool:
    """用 AttachThreadInput 强行抢前台，绕过 Windows 前台限制。"""
    if not hwnd:
        return False

    fg = user32.GetForegroundWindow()
    target_tid = user32.GetWindowThreadProcessId(hwnd, None)
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    cur_tid = kernel32.GetCurrentThreadId()

    attached_fg = False
    attached_tg = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid:
            attached_tg = bool(user32.AttachThreadInput(cur_tid, target_tid, True))

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)

        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetActiveWindow(hwnd)
        user32.SetFocus(hwnd)
    finally:
        if attached_tg:
            user32.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            user32.AttachThreadInput(cur_tid, fg_tid, False)

    time.sleep(0.08)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def _send_input_pair(vk: int, hold_ms: int, use_scancode: bool) -> bool:
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) & 0xFF
    if use_scancode:
        down_flags, up_flags = KEYEVENTF_SCANCODE, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP
        down_vk = up_vk = 0
    else:
        down_flags, up_flags = 0, KEYEVENTF_KEYUP
        down_vk = up_vk = vk

    arr = (INPUT * 2)()
    arr[0] = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(down_vk, scan, down_flags, 0, 0))
    # 先按下
    n1 = user32.SendInput(1, ctypes.byref(arr[0]), ctypes.sizeof(INPUT))
    time.sleep(max(hold_ms, 1) / 1000.0)
    arr[1] = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(up_vk, scan, up_flags, 0, 0))
    n2 = user32.SendInput(1, ctypes.byref(arr[1]), ctypes.sizeof(INPUT))
    return n1 == 1 and n2 == 1


def _send_keybd_event(vk: int, hold_ms: int) -> bool:
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) & 0xFF
    user32.keybd_event(vk, scan, 0, 0)
    time.sleep(max(hold_ms, 1) / 1000.0)
    user32.keybd_event(vk, scan, KEYEVENTF_KEYUP, 0)
    return True


def _send_pynput(key_name: str, hold_ms: int) -> bool:
    try:
        from pynput.keyboard import Controller, KeyCode
    except Exception:
        return False
    kb = Controller()
    code = KeyCode.from_vk(resolve_vk(key_name))
    kb.press(code)
    time.sleep(max(hold_ms, 1) / 1000.0)
    kb.release(code)
    return True


def _send_keyboard_lib(key_name: str, hold_ms: int) -> bool:
    """keyboard 库（部分环境下对游戏更有效，可能需要管理员权限）。"""
    try:
        import keyboard  # type: ignore
    except Exception:
        return False
    name = key_name.strip().lower()
    keyboard.press(name)
    time.sleep(max(hold_ms, 1) / 1000.0)
    keyboard.release(name)
    return True


def apply_noactivate_style(hwnd: int) -> None:
    """让窗口点击不抢前台焦点——游戏浮层关键。"""
    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_APPWINDOW = 0x00040000
    WS_EX_TOOLWINDOW = 0x00000080
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def press_key(
    key: str,
    hold_ms: int = 80,
    *,
    focus_keywords: list[str] | None = None,
    ensure_focus: bool = True,
    backend: str = "auto",
    clear_chat: bool = False,
    serial_port: str = "",
    serial_baud: int = 115200,
) -> PressResult:
    """模拟按键，返回详细诊断。"""
    vk = resolve_vk(key)
    hwnd, info = find_game_hwnd(focus_keywords)
    focused = False

    if ensure_focus:
        if hwnd is None:
            ok = _send_input_pair(vk, hold_ms, use_scancode=True)
            return PressResult(
                ok=ok,
                detail=f"{info}；已裸发 scancode，请用记事本验证系统能否收键",
                hwnd=None,
                focused=False,
                method="scancode-nofocus",
            )
        focused = force_focus(hwnd)
        time.sleep(0.10)

    if clear_chat and backend not in ("serial_hid", "interception", "hardware"):
        try:
            _send_input_pair(resolve_vk("esc"), 30, use_scancode=True)
            time.sleep(0.05)
        except Exception:
            pass

    from .hardware_input import send_interception, send_serial_hid

    def _try_serial() -> tuple[bool, str]:
        return send_serial_hid(key, hold_ms, port=serial_port, baud=serial_baud)

    def _try_interception() -> tuple[bool, str]:
        return send_interception(key, hold_ms)

    method_map: dict[str, tuple[str, Callable[[], bool]]] = {
        "keyboard": ("keyboard", lambda: _send_keyboard_lib(key, hold_ms)),
        "scancode": ("scancode", lambda: _send_input_pair(vk, hold_ms, use_scancode=True)),
        "vk": ("vk", lambda: _send_input_pair(vk, hold_ms, use_scancode=False)),
        "keybd_event": ("keybd_event", lambda: _send_keybd_event(vk, hold_ms)),
        "pynput": ("pynput", lambda: _send_pynput(key, hold_ms)),
    }

    # 硬件级：serial_hid（真 USB HID）> interception（驱动级，无注入标志）
    if backend in ("serial_hid", "interception", "auto", "hardware"):
        order: list[Callable[[], tuple[bool, str]]]
        if backend == "serial_hid":
            order = [_try_serial]
        elif backend == "interception":
            order = [_try_interception]
        else:
            order = [_try_serial, _try_interception] if serial_port.strip() else [_try_interception]

        last_hw = ""
        for fn in order:
            ok, detail = fn()
            last_hw = detail
            if ok:
                fg_now = int(user32.GetForegroundWindow())
                fg_ok = hwnd is not None and fg_now == int(hwnd)
                return PressResult(
                    ok=True,
                    detail=f"方法={detail} | 焦点={'OK' if (fg_ok or focused) else '失败'} | {info}",
                    hwnd=hwnd,
                    focused=focused or fg_ok,
                    method=detail.split(":")[0],
                )
        if backend in ("serial_hid", "interception"):
            return PressResult(
                ok=False,
                detail=f"硬件发键失败: {last_hw} | {info}",
                hwnd=hwnd,
                focused=focused,
                method="",
            )

    if backend not in ("auto", "hardware", "serial_hid", "interception") and backend in method_map:
        methods = [method_map[backend]]
    else:
        methods = [
            method_map["keyboard"],
            method_map["scancode"],
            method_map["vk"],
            method_map["keybd_event"],
            method_map["pynput"],
        ]

    last_err = ""
    for name, fn in methods:
        try:
            if fn():
                fg_now = int(user32.GetForegroundWindow())
                fg_ok = hwnd is not None and fg_now == int(hwnd)
                detail = (
                    f"方法={name} | 焦点={'OK' if (fg_ok or focused) else '失败'} | {info}"
                )
                if not (fg_ok or focused) and ensure_focus:
                    detail += " | 警告:游戏未在前台"
                return PressResult(
                    ok=True,
                    detail=detail,
                    hwnd=hwnd,
                    focused=focused or fg_ok,
                    method=name,
                )
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)

    return PressResult(
        ok=False,
        detail=f"所有按键方法失败 {last_err} | {info}",
        hwnd=hwnd,
        focused=focused,
        method="",
    )
