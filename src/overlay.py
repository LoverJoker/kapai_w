from __future__ import annotations

import ctypes
import time

import customtkinter as ctk
import tkinter as tk

from .config import AppConfig, OverlayConfig
from .controller import Phase, RuntimeState
from .detector import CARD_LABELS
from .input_control import apply_noactivate_style

_CARD_COLOR = {
    "yellow": "#F5C542",
    "red": "#E85D5D",
    "blue": "#4C9EFF",
    None: "#9AA0A6",
}


class OverlayApp(ctk.CTk):
    """精简置顶浮层：只显示状态，无按钮（热键操作）。"""

    def __init__(self, cfg: AppConfig, callbacks: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.callbacks = callbacks
        self._latest: RuntimeState | None = None
        self._drag: tuple[int, int] | None = None
        self._voice_status = "语音关"
        self._ui_hidden = False

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.overrideredirect(True)
        self.geometry(f"168x86+{cfg.overlay.x}+{cfg.overlay.y}")
        self.attributes("-topmost", True)
        self.attributes("-alpha", min(cfg.overlay.opacity, 0.9))
        self.configure(fg_color="#10141A")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build()
        self.after(50, self._apply_noactivate)
        self.after(80, self._flush_ui)

    def _apply_noactivate(self) -> None:
        try:
            hwnd = int(self.winfo_id())
            parent = ctypes.windll.user32.GetParent(hwnd)
            apply_noactivate_style(parent or hwnd)
            apply_noactivate_style(hwnd)
        except Exception:
            pass

    def _build(self) -> None:
        self.lbl_line1 = ctk.CTkLabel(
            self,
            text="TF · —",
            font=ctk.CTkFont(family="Microsoft YaHei UI", size=12, weight="bold"),
            anchor="w",
        )
        self.lbl_line1.pack(fill="x", padx=8, pady=(6, 0))

        self.lbl_line2 = ctk.CTkLabel(
            self,
            text="当前 —",
            font=ctk.CTkFont(size=11),
            anchor="w",
            text_color="#A8B0BA",
        )
        self.lbl_line2.pack(fill="x", padx=8, pady=(1, 0))

        self.lbl_line3 = ctk.CTkLabel(
            self,
            text="语音关",
            font=ctk.CTkFont(size=10),
            anchor="w",
            text_color="#7A8490",
        )
        self.lbl_line3.pack(fill="x", padx=8, pady=(1, 0))

        self.lbl_alert = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(family="Microsoft YaHei UI", size=14, weight="bold"),
            text_color="#FFD54F",
        )
        self.lbl_alert.pack(fill="x", padx=8, pady=(2, 6))

        for w in (self, self.lbl_line1, self.lbl_line2, self.lbl_line3, self.lbl_alert):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", self._stop_drag)
            w.bind("<Double-Button-1>", lambda _e: self._on_close())

    def _start_drag(self, event: tk.Event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _on_drag(self, event: tk.Event) -> None:
        if self._drag is None:
            return
        self.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _stop_drag(self, _: tk.Event) -> None:
        self._drag = None
        self.cfg.overlay = OverlayConfig(
            x=self.winfo_x(),
            y=self.winfo_y(),
            opacity=self.cfg.overlay.opacity,
        )

    def refresh_region_label(self) -> None:
        pass

    def refresh_voice_summary(self) -> None:
        pass

    def set_voice_status(self, msg: str) -> None:
        # 压缩显示
        short = msg.replace("离线Vosk ", "").replace("在线Google ", "")
        if "听音中" in short:
            self._voice_status = "语音开"
        elif "已关闭" in short or "就绪" in short:
            self._voice_status = "语音关"
        else:
            self._voice_status = short[:18]
        try:
            color = "#6FCF97" if self._voice_status == "语音开" else "#7A8490"
            if "→" in short or "听到" in short:
                color = "#C5D0DE"
            self.lbl_line3.configure(text=self._voice_status, text_color=color)
        except Exception:
            pass

    def sync_mode_seg(self, mode: str) -> None:
        pass

    def toggle_ui(self) -> None:
        """完全隐藏/显示浮层（后台热键与选牌继续工作）。"""
        self._ui_hidden = not self._ui_hidden
        if self._ui_hidden:
            self.withdraw()
        else:
            self.deiconify()
            self.attributes("-topmost", True)
            self.after(30, self._apply_noactivate)

    def update_state(self, state: RuntimeState) -> None:
        self._latest = state

    def _flush_ui(self) -> None:
        if self._ui_hidden:
            self.after(200, self._flush_ui)
            return
        state = self._latest
        if state is not None:
            mode = "自动" if state.mode == "auto" else "辅助"
            en = "开" if state.enabled else "关"
            target = CARD_LABELS.get(state.target or "", "—")
            self.lbl_line1.configure(
                text=f"TF · {en} · {mode} · {target}",
                text_color="#6FCF97" if state.enabled else "#EB5757",
            )

            cur = CARD_LABELS.get(state.current or "", "—")
            if state.track == "color":
                conf = int(state.confidence * 100)
                line2 = f"采样 {cur} {conf}%"
            else:
                n = len(self.cfg.probe_points)
                line2 = f"采样点×{n}" if n else "点选像素 Ctrl+Alt+R"
            self.lbl_line2.configure(
                text=line2,
                text_color=_CARD_COLOR.get(state.current),
            )

            alert = state.alert or ""
            if not alert and state.phase not in (Phase.IDLE,):
                alert = (state.message or "")[:10]
            self.lbl_alert.configure(text=alert)
            if state.alert:
                pulse = int(time.time() * 6) % 2 == 0
                self.lbl_alert.configure(text_color="#FFE082" if pulse else "#FF6F61")
            else:
                self.lbl_alert.configure(text_color="#8A93A0")

        self.after(80, self._flush_ui)

    def _on_close(self) -> None:
        try:
            self.cfg.overlay = OverlayConfig(
                x=self.winfo_x(),
                y=self.winfo_y(),
                opacity=self.cfg.overlay.opacity,
            )
        except Exception:
            pass
        self.callbacks["quit"]()
