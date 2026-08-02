from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import CardName

# 单像素 / 小邻域 HSV 判定（比区域占比更快）
_HUE: dict[CardName, list[tuple[int, int]]] = {
    "yellow": [(16, 42)],
    "red": [(0, 12), (165, 180)],
    "blue": [(90, 135)],
}

CARD_LABELS: dict[CardName, str] = {
    "yellow": "黄牌",
    "red": "红牌",
    "blue": "蓝牌",
}


@dataclass(frozen=True)
class DetectResult:
    card: CardName | None
    ratios: dict[CardName, float]
    confidence: float


def _classify_hsv(h: float, s: float, v: float, *, min_s: float = 55, min_v: float = 55) -> tuple[CardName | None, float]:
    if s < min_s or v < min_v:
        return None, 0.0
    conf = min(1.0, (s / 255.0) * 0.65 + (v / 255.0) * 0.35)
    for name, bands in _HUE.items():
        for lo, hi in bands:
            if lo <= h <= hi:
                return name, conf
    return None, 0.0


def classify_bgr_samples(pixels_bgr: list[np.ndarray], threshold: float = 0.35) -> DetectResult:
    """根据 1～N 个 BGR 采样点判定牌色。"""
    empty = {"yellow": 0.0, "red": 0.0, "blue": 0.0}
    if not pixels_bgr:
        return DetectResult(None, empty, 0.0)

    votes: dict[CardName, list[float]] = {"yellow": [], "red": [], "blue": []}
    for pix in pixels_bgr:
        arr = np.asarray(pix, dtype=np.uint8).reshape(1, 1, 3)
        hsv = cv2.cvtColor(arr, cv2.COLOR_BGR2HSV)[0, 0]
        h, s, v = float(hsv[0]), float(hsv[1]), float(hsv[2])
        name, conf = _classify_hsv(h, s, v)
        if name:
            votes[name].append(conf)

    scores = {k: (sum(v) / len(v) if v else 0.0) for k, v in votes.items()}
    # 两票一致加权
    for k, v in votes.items():
        if len(v) >= 2:
            scores[k] = min(1.0, scores[k] + 0.15)

    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    confidence = scores[best]
    card: CardName | None = best if confidence >= threshold and votes[best] else None
    return DetectResult(card=card, ratios=scores, confidence=confidence)


def detect_card(bgr: np.ndarray, threshold: float = 0.18) -> DetectResult:
    """兼容旧区域入口：取中心像素分类。"""
    if bgr is None or bgr.size == 0:
        return DetectResult(None, {"yellow": 0.0, "red": 0.0, "blue": 0.0}, 0.0)
    h, w = bgr.shape[:2]
    return classify_bgr_samples([bgr[h // 2, w // 2]], threshold=max(threshold, 0.28))
