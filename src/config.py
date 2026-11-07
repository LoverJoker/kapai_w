from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
CONFIG_PATH = ROOT / "config.json"

CardName = str  # "yellow" | "red" | "blue"


@dataclass
class OverlayConfig:
    x: int = 40
    y: int = 120
    opacity: float = 0.88


@dataclass
class HotkeyConfig:
    """热键均可在 config.json 自定义；默认全空，不注册。
    示例：yellow=f1 / red=f2 / blue=f3；支持 ctrl+alt+1 这类组合。
    """

    toggle: str = ""
    yellow: str = ""
    red: str = ""
    blue: str = ""
    select_region: str = ""
    toggle_mode: str = ""
    cancel: str = ""
    test_key: str = ""
    voice_ptt: str = ""
    toggle_ui: str = ""


@dataclass
class Region:
    left: int
    top: int
    width: int
    height: int

    def to_mss(self) -> dict[str, int]:
        return {
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
        }


@dataclass
class ProbePoint:
    """屏幕采样像素坐标（绝对坐标）。"""

    x: int
    y: int


@dataclass
class VoiceBind:
    """语音指令绑定。
    - action: yellow/red/blue → 走选牌流程
    - key: 任意按键（如 1 / d / f）→ 直接按下
    二者可只填一个；若都填，优先 action。
    """

    words: list[str]
    key: str | None = None
    action: str | None = None

    def label(self) -> str:
        w = "/".join(self.words[:2])
        if self.action in ("yellow", "red", "blue"):
            return f"{w} → 选{self.action}"
        return f"{w} → {self.key or '?'}"


def default_voice_binds() -> list[VoiceBind]:
    # 更长短语优先匹配；单字用于快速口令（黄/红/蓝/金/闪）
    return [
        VoiceBind(words=["黄牌", "金牌", "金卡", "黄色", "黄"], action="yellow"),
        VoiceBind(words=["红牌", "红卡", "红色", "红"], action="red"),
        VoiceBind(words=["蓝牌", "蓝卡", "蓝色", "蓝"], action="blue"),
        VoiceBind(words=["金身", "金"], key="1"),
        VoiceBind(words=["闪现", "闪"], key="f"),
        VoiceBind(words=["点燃", "虚弱", "治疗", "净化", "惩戒"], key="d"),
    ]


@dataclass
class AppConfig:
    enabled: bool = True
    mode: str = "auto"  # auto | assist
    region: Region | None = None  # 旧字段，保留兼容，不再用于检测
    probe_points: list[ProbePoint] = field(default_factory=list)  # 1～2 个采样点
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    skill_key: str = "w"
    detect_fps: int = 30
    color_threshold: float = 0.32  # 像素采样置信度阈值
    min_lock_hold_ms: int = 50
    # 上次锁定的牌：下次 W 从此牌起跳（蓝→红→黄）
    last_locked_card: CardName | None = None
    card_cycle_ms: int = 1000  # 每张牌停留约 1s（时序锁牌）
    shuffle_start_delay_ms: int = 120  # 开洗后到首张牌
    lock_lead_ms: int = 20  # 时序微调
    voice_enabled: bool = False  # 默认关语音，优先快捷键
    voice_engine: str = "vosk"  # vosk=离线 | google=在线
    voice_mode: str = "toggle"  # toggle=热键开关听音 | ptt=按一次录一段 | continuous=启动即听
    voice_record_seconds: float = 1.8
    voice_model_path: str = ""  # 空则用 models/vosk-model-small-cn-0.22
    # interception: 驱动代按（已验证可用于 LoL）
    # prompt / serial_hid: 备选
    key_backend: str = "interception"
    serial_port: str = ""  # 例 COM3；仅 serial_hid 时需要
    serial_baud: int = 115200
    clear_chat_before_skill: bool = False
    voice_binds: list[VoiceBind] = field(default_factory=default_voice_binds)
    # 已改为按进程名严格匹配游戏端；此字段仅保留兼容，不再用于找客户端
    game_window_keywords: list[str] = field(
        default_factory=lambda: ["League of Legends (TM) Client"]
    )
    overlay: OverlayConfig = field(default_factory=OverlayConfig)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        region_data = data.get("region")
        region = Region(**region_data) if region_data else None
        raw_points = data.get("probe_points") or []
        probe_points = [
            ProbePoint(x=int(p["x"]), y=int(p["y"]))
            for p in raw_points
            if isinstance(p, dict) and "x" in p and "y" in p
        ]
        # 必须明确点选满 2 个；不再用旧 region 自动顶替
        if len(probe_points) < 2:
            probe_points = []
        hk_raw = data.get("hotkeys") or {}
        hk_names = {f.name for f in fields(HotkeyConfig)}
        hotkeys = HotkeyConfig(
            **{
                k: ("" if v is None else str(v).strip())
                for k, v in hk_raw.items()
                if k in hk_names
            }
        )
        overlay = OverlayConfig(**data.get("overlay", {}))

        raw_binds = data.get("voice_binds")
        if raw_binds is None:
            binds = default_voice_binds()
        else:
            binds = [
                VoiceBind(
                    words=list(item.get("words", [])),
                    key=item.get("key"),
                    action=item.get("action"),
                )
                for item in raw_binds
                if item.get("words")
            ]

        return cls(
            enabled=bool(data.get("enabled", True)),
            mode=str(data.get("mode", "auto")),
            region=region,
            probe_points=probe_points,
            hotkeys=hotkeys,
            skill_key=str(data.get("skill_key", "w")),
            detect_fps=int(data.get("detect_fps", 30)),
            color_threshold=float(data.get("color_threshold", 0.32)),
            min_lock_hold_ms=int(data.get("min_lock_hold_ms", 80)),
            last_locked_card=(
                str(data["last_locked_card"])
                if data.get("last_locked_card") in ("yellow", "red", "blue")
                else None
            ),
            card_cycle_ms=int(data.get("card_cycle_ms", 1000)),
            shuffle_start_delay_ms=int(data.get("shuffle_start_delay_ms", 120)),
            lock_lead_ms=int(data.get("lock_lead_ms", 20)),
            voice_enabled=bool(data.get("voice_enabled", False)),
            voice_engine=str(data.get("voice_engine", "vosk")),
            voice_mode=str(data.get("voice_mode", "toggle")),
            voice_record_seconds=float(data.get("voice_record_seconds", 1.8)),
            voice_model_path=str(data.get("voice_model_path", "")),
            key_backend=str(data.get("key_backend", "interception")),
            serial_port=str(data.get("serial_port", "")),
            serial_baud=int(data.get("serial_baud", 115200)),
            clear_chat_before_skill=bool(data.get("clear_chat_before_skill", False)),
            voice_binds=binds,
            game_window_keywords=list(
                data.get("game_window_keywords", ["League of Legends (TM) Client"])
            ),
            overlay=overlay,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    if not path.exists():
        cfg = AppConfig()
        save_config(cfg, path)
        return cfg
    with path.open("r", encoding="utf-8") as f:
        return AppConfig.from_dict(json.load(f))


def save_config(cfg: AppConfig, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(cfg.to_dict(), f, ensure_ascii=False, indent=2)
