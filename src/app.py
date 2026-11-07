from __future__ import annotations

from .capture import select_probe_points
from .config import AppConfig, save_config
from .controller import CardController, RuntimeState
from .hotkeys import HotkeyService
from .overlay import OverlayApp
from .voice import VoiceHit, VoiceListener


class Application:
    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg
        self._closing = False
        self.controller = CardController(cfg, on_status=self._on_status)
        self.overlay: OverlayApp | None = None
        self.hotkeys: HotkeyService | None = None
        self.voice: VoiceListener | None = None

    def run(self) -> None:
        callbacks = {
            "toggle": self.controller.toggle_enabled,
            "toggle_mode": self._toggle_mode,
            "set_mode": self._set_mode,
            "select_region": self._select_points,
            "yellow": lambda: self.controller.request_card("yellow"),
            "red": lambda: self.controller.request_card("red"),
            "blue": lambda: self.controller.request_card("blue"),
            "cancel": self.controller.cancel,
            "test_key": self._test_key_delayed,
            "voice_ptt": self._voice_ptt,
            "toggle_ui": self._toggle_ui,
            "voice_binds_changed": self._on_voice_binds_changed,
            "quit": self.shutdown,
        }
        self.overlay = OverlayApp(self.cfg, callbacks)

        if len(self.cfg.probe_points) >= 2:
            self.controller.state.message = "已加载 2 个采样点，可直接选牌"
        else:
            self.controller.state.message = "请点选 2 个采样像素"

        if self.cfg.key_backend == "interception":
            try:
                from .hardware_input import probe_hardware

                st = probe_hardware()
                base = self.controller.state.message
                if st.interception:
                    self.controller.state.message = f"{base} · 代按就绪"
                else:
                    self.controller.state.message = (
                        f"Interception未就绪: {st.interception_detail}"
                    )
            except Exception as exc:  # noqa: BLE001
                self.controller.state.message = f"Interception预热失败: {exc}"

        self.controller.start()

        self.hotkeys = HotkeyService(
            self.cfg.hotkeys,
            {
                "toggle": self.controller.toggle_enabled,
                "yellow": lambda: self.controller.request_card("yellow"),
                "red": lambda: self.controller.request_card("red"),
                "blue": lambda: self.controller.request_card("blue"),
                "select_region": self._select_points_from_hotkey,
                "toggle_mode": self._toggle_mode,
                "cancel": self.controller.cancel,
                "test_key": self._test_key_delayed,
                "voice_ptt": self._voice_ptt,
                "toggle_ui": self._toggle_ui,
            },
        )
        self.hotkeys.start()
        if self.hotkeys.bound:
            cards = "/".join(
                f"{k[0].upper()}={self.hotkeys.bound[k]}"
                for k in ("yellow", "red", "blue")
                if k in self.hotkeys.bound
            )
            if cards:
                self.controller.state.message = (
                    f"{self.controller.state.message} · 热键 {cards}"
                )

        if self.cfg.voice_enabled:
            self.voice = VoiceListener(
                on_hit=self._on_voice_hit,
                binds=self.cfg.voice_binds,
                enabled=True,
                mode=self.cfg.voice_mode,
                engine=self.cfg.voice_engine,
                record_seconds=self.cfg.voice_record_seconds,
                model_path=self.cfg.voice_model_path,
                on_status=self._on_voice_status,
            )
            self.voice.start()
        else:
            self.voice = None

        # 未点满 2 个采样点时，启动后自动进入点选
        if len(self.cfg.probe_points) < 2:
            self.overlay.after(300, self._select_points)

        self.overlay.mainloop()

    def _on_status(self, state: RuntimeState) -> None:
        if self.overlay and not self._closing:
            self.overlay.update_state(state)

    def _on_voice_status(self, msg: str) -> None:
        if self.overlay and not self._closing:
            self.overlay.set_voice_status(msg)

    def _on_voice_hit(self, hit: VoiceHit) -> None:
        if hit.kind == "card":
            self.controller.request_card(hit.value)
            return
        if hit.kind == "key":
            self.controller.press_hotkey(hit.value, label=f"{hit.phrase}→{hit.value}")

    def _on_voice_binds_changed(self) -> None:
        if self.voice:
            self.voice.update_binds(self.cfg.voice_binds)

    def _voice_ptt(self) -> None:
        if self.voice:
            self.voice.toggle_listening()

    def _toggle_ui(self) -> None:
        if self.overlay and not self._closing:
            self.overlay.after(0, self.overlay.toggle_ui)

    def _test_key_delayed(self) -> None:
        if self.overlay is None:
            return
        self.controller.notify("1秒后发W：请立刻点游戏画面", "点游戏!")
        self.overlay.after(1000, self.controller.test_skill_key)

    def _set_mode(self, mode: str) -> None:
        self.controller.set_mode(mode)
        save_config(self.cfg)

    def _toggle_mode(self) -> None:
        self.controller.toggle_mode()
        save_config(self.cfg)
        if self.overlay and not self._closing:
            self.overlay.sync_mode_seg(self.cfg.mode)

    def _select_points_from_hotkey(self) -> None:
        if self.overlay and not self._closing:
            self.controller.notify("点选 2 个采样像素", "点选中")
            self.overlay.after(0, self._select_points)

    def _select_points(self) -> None:
        if self.overlay is None:
            return
        self.controller.set_picking(True)
        try:
            points = select_probe_points(parent=self.overlay, count=2)
        finally:
            self.controller.set_picking(False)

        if not points:
            msg = (
                f"取消点选，仍用 {len(self.cfg.probe_points)} 点"
                if self.cfg.probe_points
                else "未点选，Ctrl+Alt+R 重试"
            )
            self.controller.notify(msg)
            self.overlay.refresh_region_label()
            return

        self.cfg.probe_points = points
        # 清掉旧区域，避免混淆
        self.cfg.region = None
        save_config(self.cfg)
        self.overlay.refresh_region_label()
        coords = " · ".join(f"({p.x},{p.y})" for p in points)
        self.controller.notify(f"采样点×{len(points)} {coords}")

    def shutdown(self) -> None:
        if self._closing:
            return
        self._closing = True
        save_config(self.cfg)
        if self.hotkeys:
            self.hotkeys.stop()
        if self.voice:
            self.voice.stop()
        self.controller.stop()
        if self.overlay:
            try:
                self.overlay.destroy()
            except Exception:
                pass
