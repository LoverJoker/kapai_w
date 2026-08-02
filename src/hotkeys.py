from __future__ import annotations

from typing import Callable

from pynput import keyboard

from .config import HotkeyConfig

ActionMap = dict[str, Callable[[], None]]


def _normalize(key_name: str) -> str:
    return key_name.strip().lower().replace(" ", "")


class HotkeyService:
    def __init__(self, hotkeys: HotkeyConfig, actions: ActionMap) -> None:
        self._hotkeys = hotkeys
        self._actions = actions
        self._listener: keyboard.GlobalHotKeys | None = None

    def start(self) -> None:
        mapping = {
            self._combo(self._hotkeys.toggle): self._actions["toggle"],
            self._combo(self._hotkeys.yellow): self._actions["yellow"],
            self._combo(self._hotkeys.red): self._actions["red"],
            self._combo(self._hotkeys.blue): self._actions["blue"],
            self._combo(self._hotkeys.select_region): self._actions["select_region"],
            self._combo(self._hotkeys.toggle_mode): self._actions["toggle_mode"],
            self._combo(self._hotkeys.cancel): self._actions["cancel"],
            self._combo(self._hotkeys.test_key): self._actions["test_key"],
        }
        if "voice_ptt" in self._actions and getattr(self._hotkeys, "voice_ptt", None):
            mapping[self._combo(self._hotkeys.voice_ptt)] = self._actions["voice_ptt"]
        self._listener = keyboard.GlobalHotKeys(mapping)
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None

    @staticmethod
    def _combo(name: str) -> str:
        """把 f2 / ctrl+shift+y 转成 pynput GlobalHotKeys 格式。"""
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
