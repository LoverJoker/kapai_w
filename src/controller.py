from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable

from .capture import ScreenCapture
from .config import AppConfig, CardName
from .cycle import CARD_ORDER
from .detector import CARD_LABELS, classify_bgr_samples
from .input_control import press_key
from .notify import beep


class Phase(Enum):
    IDLE = auto()
    STARTING = auto()
    WAITING = auto()
    LOCKING = auto()
    COOLDOWN = auto()


@dataclass
class RuntimeState:
    enabled: bool = True
    mode: str = "auto"
    phase: Phase = Phase.IDLE
    target: CardName | None = None
    current: CardName | None = None
    confidence: float = 0.0
    ratios: dict[CardName, float] = field(
        default_factory=lambda: {"yellow": 0.0, "red": 0.0, "blue": 0.0}
    )
    message: str = "待命"
    last_error: str = ""
    alert: str = ""
    track: str = "idle"
    last_locked: CardName | None = None


StatusCallback = Callable[[RuntimeState], None]


class CardController:
    """像素采样识色：开洗后高速读 1～2 个点，确认目标色再锁 W。"""

    def __init__(self, cfg: AppConfig, on_status: StatusCallback | None = None) -> None:
        self.cfg = cfg
        self.on_status = on_status
        self.state = RuntimeState(enabled=cfg.enabled, mode=cfg.mode)
        self._cap = ScreenCapture()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._wait_after = 0.0
        self._hit_streak = 0
        self._picking = False  # 框选区域时暂停检测

    @property
    def _backend(self) -> str:
        return (self.cfg.key_backend or "interception").strip().lower()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="detect-loop", daemon=True)
        self._thread.start()
        self._emit()

    def stop(self) -> None:
        self._stop.set()
        self._cancel.set()
        if self._thread:
            self._thread.join(timeout=1.5)
        self._cap.close()

    def set_picking(self, picking: bool) -> None:
        self._picking = picking

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self.state.enabled = enabled
            self.cfg.enabled = enabled
            if not enabled:
                self._reset_job("已停用")
            else:
                self.state.message = "已启用"
                self.state.alert = ""
        self._emit()

    def toggle_enabled(self) -> None:
        self.set_enabled(not self.state.enabled)

    def set_mode(self, mode: str) -> None:
        if mode not in ("auto", "assist"):
            return
        with self._lock:
            self.cfg.mode = mode
            self.state.mode = mode
            self.state.message = f"模式: {'自动' if mode == 'auto' else '辅助'}"
        self._emit()

    def toggle_mode(self) -> None:
        self.set_mode("assist" if self.state.mode == "auto" else "auto")

    def request_card(self, card: CardName) -> None:
        if card not in CARD_ORDER:
            return
        with self._lock:
            if not self.state.enabled:
                self.state.message = "未启用"
                self._emit()
                return
            if len(self.cfg.probe_points) < 2:
                self.state.message = "请先点选 2 个采样像素 Ctrl+Alt+R"
                self.state.last_error = "no_probe"
                self._emit()
                return

            self._cancel.clear()
            self._hit_streak = 0
            self._wait_after = 0.0
            self.state.target = card
            label = CARD_LABELS[card]
            self.state.track = "color"
            if self.state.mode == "auto":
                self.state.phase = Phase.STARTING
                self.state.message = f"选{label}…"
                self.state.alert = f"选{label}"
            else:
                self.state.phase = Phase.WAITING
                self.state.message = f"辅助：手动W后等{label}"
                self.state.alert = f"等{label}"
        self._emit()

    def cancel(self) -> None:
        with self._lock:
            self._cancel.set()
            self._reset_job("已取消")
        self._emit()

    def notify(self, message: str, alert: str = "") -> None:
        with self._lock:
            self.state.message = message
            self.state.alert = alert
        self._emit()

    def forget_last_card(self) -> None:
        with self._lock:
            self.state.message = "当前为纯识色，无需清除记忆"
        self._emit()

    def press_hotkey(
        self,
        key: str,
        label: str | None = None,
        *,
        ensure_focus: bool = True,
    ) -> bool:
        if not self.state.enabled:
            with self._lock:
                self.state.message = "未启用"
            self._emit()
            return False

        backend = self._backend
        shown = label or key
        if backend in ("prompt", "hint"):
            with self._lock:
                self.state.alert = f"按 {key.upper()}"
                self.state.message = f"请手动按 {shown}"
            self._emit()
            beep(2, 1200, 70)
            return True

        result = self._press(key, ensure_focus=ensure_focus, backend=backend)
        with self._lock:
            self.state.message = (
                f"已按 {shown} | {result.detail}"
                if result.ok
                else f"按键失败 {shown} | {result.detail}"
            )
            self.state.alert = "已发键" if result.ok else "发键失败"
            self.state.last_error = "" if result.ok else result.detail
        self._emit()
        beep(1, 900, 60) if result.ok else beep(2, 600, 80)
        return result.ok

    def test_skill_key(self) -> bool:
        ok = self.press_hotkey(self.cfg.skill_key, label="测W")
        with self._lock:
            self.state.alert = "已发W" if ok else "发W失败"
        self._emit()
        return ok

    def _press(self, key: str, *, ensure_focus: bool, backend: str | None = None):
        b = backend or self._backend
        if b in ("auto", "hardware"):
            b = "interception"
        return press_key(
            key,
            hold_ms=self.cfg.min_lock_hold_ms,
            focus_keywords=self.cfg.game_window_keywords,
            ensure_focus=ensure_focus,
            backend=b,
            clear_chat=False,
            serial_port=self.cfg.serial_port,
            serial_baud=self.cfg.serial_baud,
        )

    def _press_skill(self) -> bool:
        if self._backend in ("prompt", "hint"):
            return False
        return self._press(self.cfg.skill_key, ensure_focus=True).ok

    def _reset_job(self, message: str) -> None:
        self.state.phase = Phase.IDLE
        self.state.target = None
        self.state.message = message
        self.state.alert = ""
        self.state.track = "idle"
        self._wait_after = 0.0
        self._hit_streak = 0

    def _emit(self, message: str | None = None) -> None:
        if message is not None:
            self.state.message = message
        if self.on_status:
            self.on_status(
                RuntimeState(
                    enabled=self.state.enabled,
                    mode=self.state.mode,
                    phase=self.state.phase,
                    target=self.state.target,
                    current=self.state.current,
                    confidence=self.state.confidence,
                    ratios=dict(self.state.ratios),
                    message=self.state.message,
                    last_error=self.state.last_error,
                    alert=self.state.alert,
                    track=self.state.track,
                    last_locked=self.state.last_locked,
                )
            )

    def _loop(self) -> None:
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self.state.last_error = str(exc)
                    self.state.message = f"检测异常: {exc}"
                self._emit()
            with self._lock:
                waiting = self.state.phase == Phase.WAITING
            # 选牌中尽量快扫；空闲降频
            sleep_for = 0.005 if waiting else 0.08
            elapsed = time.perf_counter() - t0
            time.sleep(max(0.0, sleep_for - elapsed))

    def _tick(self) -> None:
        if self._picking or not self.state.enabled:
            return

        with self._lock:
            phase = self.state.phase
            target = self.state.target
            mode = self.state.mode

        if phase == Phase.IDLE or target is None:
            return
        if self._cancel.is_set():
            return

        if phase == Phase.STARTING and mode == "auto":
            ok = self._press_skill()
            with self._lock:
                self.state.phase = Phase.WAITING
                self._wait_after = time.perf_counter() + 0.04
                self._hit_streak = 0
                self.state.track = "color"
                self.state.alert = ""
                self.state.message = (
                    f"采样中…{CARD_LABELS[target]}"
                    if ok
                    else f"请手动W后等{CARD_LABELS[target]}"
                )
                if not ok:
                    self.state.alert = "先按W"
            self._emit()
            beep(1, 900, 50) if ok else beep(2, 700, 70)
            return

        if phase != Phase.WAITING:
            return
        if time.perf_counter() < self._wait_after:
            return

        points = self.cfg.probe_points
        if len(points) < 2:
            with self._lock:
                self.state.message = "请 Ctrl+Alt+R 点选 2 个采样像素"
            self._emit()
            return

        samples = self._cap.grab_points(points, radius=1)
        result = classify_bgr_samples(samples, threshold=self.cfg.color_threshold)
        with self._lock:
            changed = (
                self.state.current != result.card
                or abs(self.state.confidence - result.confidence) > 0.08
            )
            self.state.current = result.card
            self.state.confidence = result.confidence
            self.state.ratios = result.ratios
            self.state.track = "color"

        if result.card == target:
            self._hit_streak += 1
            if self._hit_streak >= 1:
                self._do_lock(target)
            return

        self._hit_streak = 0
        if changed:
            with self._lock:
                seen = CARD_LABELS.get(result.card or "", "—")
                self.state.message = f"等{CARD_LABELS[target]}（{seen}）"
            self._emit()

    def _do_lock(self, target: CardName) -> None:
        label = CARD_LABELS[target]
        with self._lock:
            if self.state.phase != Phase.WAITING:
                return
            self.state.phase = Phase.LOCKING
            self.state.alert = f"锁{label}"
            self.state.message = f"确认{label}，锁定"
            self.state.last_locked = target
        self._emit()

        ok = self._press_skill()
        with self._lock:
            self.state.phase = Phase.COOLDOWN
            if ok:
                self.state.alert = f"已锁{label}"
                self.state.message = f"已锁定{label}"
            else:
                self.state.alert = "按W!"
                self.state.message = f"确认{label}但代按失败，请立刻按W"
        self._emit()
        beep(2, 1500, 60) if ok else beep(3, 1600, 70)
        time.sleep(0.25)
        with self._lock:
            self._reset_job("待命" if ok else f"请确认是否锁到{label}")
        self._emit()
