from __future__ import annotations

import tkinter as tk
from typing import Callable

import mss
import numpy as np

from .config import ProbePoint, Region


class ScreenCapture:
    def __init__(self) -> None:
        self._sct = mss.mss()

    def grab(self, region: Region) -> np.ndarray:
        shot = self._sct.grab(region.to_mss())
        frame = np.asarray(shot, dtype=np.uint8)
        return frame[:, :, :3].copy()

    def grab_points(self, points: list[ProbePoint], *, radius: int = 1) -> list[np.ndarray]:
        """抓取每个点周围 (2*radius+1)^2 的均值 BGR，抗轻微抖动。"""
        out: list[np.ndarray] = []
        r = max(0, radius)
        for p in points:
            left = max(0, p.x - r)
            top = max(0, p.y - r)
            size = 2 * r + 1
            shot = self._sct.grab({"left": left, "top": top, "width": size, "height": size})
            frame = np.asarray(shot, dtype=np.uint8)[:, :, :3]
            out.append(frame.reshape(-1, 3).mean(axis=0).astype(np.uint8))
        return out

    def close(self) -> None:
        self._sct.close()


def _ensure_dpi_aware() -> None:
    """让 Tk 坐标与 mss 物理像素尽量一致。"""
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def select_probe_points(
    parent: tk.Misc | None = None,
    count: int = 2,
    on_done: Callable[[list[ProbePoint] | None], None] | None = None,
) -> list[ProbePoint] | None:
    """全屏点选 1～2 个采样像素。点满 count 个自动结束；ESC 取消。"""
    _ensure_dpi_aware()
    count = max(1, min(2, count))
    result: dict[str, list[ProbePoint] | None] = {"points": None}
    owns_root = parent is None

    if owns_root:
        root: tk.Misc = tk.Tk()
    else:
        root = tk.Toplevel(parent)

    assert isinstance(root, (tk.Tk, tk.Toplevel))
    root.attributes("-fullscreen", True)
    root.attributes("-alpha", 0.28)
    root.attributes("-topmost", True)
    root.configure(bg="black")
    root.config(cursor="crosshair")
    if not owns_root:
        root.grab_set()

    canvas = tk.Canvas(root, bg="black", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill=tk.BOTH, expand=True)

    picked: list[ProbePoint] = []
    marks: list[int] = []

    tip = canvas.create_text(
        root.winfo_screenwidth() // 2,
        48,
        text=f"点击卡牌色块上的采样点（{len(picked)}/{count}）  |  ESC 取消",
        fill="white",
        font=("Microsoft YaHei UI", 16, "bold"),
    )
    hint = canvas.create_text(
        root.winfo_screenwidth() // 2,
        84,
        text="建议点在牌面高亮色中心，两点可稍分开提高稳定性",
        fill="#CFD8DC",
        font=("Microsoft YaHei UI", 12),
    )

    def _refresh_tip() -> None:
        canvas.itemconfigure(
            tip,
            text=f"点击卡牌色块上的采样点（{len(picked)}/{count}）  |  ESC 取消",
        )

    def _finish(points: list[ProbePoint] | None) -> None:
        result["points"] = points
        try:
            if not owns_root:
                root.grab_release()
        except Exception:
            pass
        root.destroy()
        if on_done:
            on_done(points)

    def on_click(event: tk.Event) -> None:
        # 用指针屏幕坐标，与 mss 抓取对齐
        sx, sy = int(root.winfo_pointerx()), int(root.winfo_pointery())
        pt = ProbePoint(x=sx, y=sy)
        picked.append(pt)
        marks.append(
            canvas.create_oval(
                event.x - 6,
                event.y - 6,
                event.x + 6,
                event.y + 6,
                outline="#FFD54F",
                width=2,
            )
        )
        canvas.create_text(
            event.x + 14,
            event.y - 10,
            text=str(len(picked)),
            fill="#FFD54F",
            font=("Microsoft YaHei UI", 11, "bold"),
        )
        _refresh_tip()
        if len(picked) >= count:
            root.after(120, lambda: _finish(list(picked)))

    def on_escape(_: tk.Event) -> None:
        _finish(None)

    canvas.bind("<ButtonPress-1>", on_click)
    root.bind("<Escape>", on_escape)
    canvas.tag_raise(tip)
    canvas.tag_raise(hint)

    if owns_root:
        root.mainloop()
        return result["points"]

    root.wait_window()
    return result["points"]


# 旧名兼容
def select_region(
    parent: tk.Misc | None = None,
    on_done: Callable[[Region | None], None] | None = None,
) -> Region | None:
    points = select_probe_points(parent=parent, count=2)
    if not points:
        if on_done:
            on_done(None)
        return None
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    region = Region(
        left=min(xs),
        top=min(ys),
        width=max(1, max(xs) - min(xs) + 1),
        height=max(1, max(ys) - min(ys) + 1),
    )
    if on_done:
        on_done(region)
    return region
