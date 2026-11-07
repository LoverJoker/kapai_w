from __future__ import annotations

from typing import Callable

from pynput import keyboard

from .config import HotkeyConfig

ActionMap = dict[str, Callable[[], None]]

# 热键字段 → actions 名（与 Application 注册保持一致）
_HOTKEY_ACTIONS: tuple[tuple[str, str], ...] = (
    ("toggle", "toggle"),
    ("yellow", "yellow"),
    ("red", "red"),
    ("blue", "blue"),
    ("select_region", "select_region"),
    ("toggle_mode", "toggle_mode"),
    ("cancel", "cancel"),
    ("test_key", "test_key"),
    ("voice_ptt", "voice_ptt"),
    ("toggle_ui", "toggle_ui"),
)


def _normalize(key_name: str) -> str:
    return key_name.strip().lower().replace(" ", "")


class HotkeyService:
    """只注册 config 里已填写的热键；空字符串跳过。"""

    def __init__(self, hotkeys: HotkeyConfig, actions: ActionMap) -> None:
        self._hotkeys = hotkeys
        self._actions = actions
        self._listener: keyboard.GlobalHotKeys | None = None
        self.bound: dict[str, str] = {}  # action -> combo 原文

    def start(self) -> None:
        mapping: dict[str, Callable[[], None]] = {}
        self.bound = {}
        for field_name, action in _HOTKEY_ACTIONS:
            raw = getattr(self._hotkeys, field_name, "") or ""
            raw = str(raw).strip()
            if not raw:
                continue
            if action not in self._actions:
                continue
            combo = self._combo(raw)
            if not combo or combo in mapping:
                continue
            mapping[combo] = self._actions[action]
            self.bound[action] = raw

        if not mapping:
            return
        self._listener = keyboard.GlobalHotKeys(mapping)
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None

    @staticmethod
    def _combo(name: str) -> str:
        """把 f1 / ctrl+shift+y 转成 pynput GlobalHotKeys 格式。"""
        parts = [_normalize(p) for p in name.split("+") if p.strip()]
        out: list[str] = []
        for p in parts:
            if p in {"ctrl", "control"}:
                out.append("<ctrl>")
            elif p in {"alt", "option"}:
                out.append("<alt>")
            elif p in {"shift"}:
                out.append("<shift>")
            elif p in {"win", "cmd", "super"}:
                out.append("<cmd>")
            elif p in {"`", "grave", "backtick", "tilde"}:
                out.append("`")
            elif len(p) == 1:
                out.append(p)
            else:
                out.append(f"<{p}>")
        return "+".join(out)
