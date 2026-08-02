from __future__ import annotations

import numpy as np

from src.config import VoiceBind, default_voice_binds
from src.detector import detect_card
from src.input_control import resolve_vk
from src.voice import match_voice_bind


def _solid_bgr(b: int, g: int, r: int, size: int = 64) -> np.ndarray:
    img = np.zeros((size, size, 3), dtype=np.uint8)
    img[:, :] = (b, g, r)
    return img


def test_detect_colors() -> None:
    assert detect_card(_solid_bgr(40, 200, 240), threshold=0.1).card == "yellow"
    assert detect_card(_solid_bgr(40, 40, 220), threshold=0.1).card == "red"
    assert detect_card(_solid_bgr(220, 120, 40), threshold=0.1).card == "blue"


def test_voice_binds() -> None:
    binds = default_voice_binds()
    assert match_voice_bind("给我黄牌", binds).value == "yellow"
    assert match_voice_bind("金身", binds).kind == "key"
    assert match_voice_bind("金身", binds).value == "1"
    assert match_voice_bind("闪现", binds).value == "f"
    # 「金牌」应优先匹配选黄牌，而不是被「金」类短词带走
    hit = match_voice_bind("金牌", binds)
    assert hit is not None and hit.kind == "card" and hit.value == "yellow"


def test_custom_bind_priority() -> None:
    binds = [
        VoiceBind(words=["金身"], key="1"),
        VoiceBind(words=["金"], key="2"),
    ]
    assert match_voice_bind("开金身", binds).value == "1"


def test_resolve_keys() -> None:
    assert resolve_vk("w") == ord("W")
    assert resolve_vk("1") == 0x31
    assert resolve_vk("f") == ord("F")
