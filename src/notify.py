from __future__ import annotations

import threading


def beep(times: int = 1, freq: int = 1400, dur_ms: int = 90) -> None:
    """非阻塞提示音。"""

    def _run() -> None:
        try:
            import winsound

            for i in range(max(times, 1)):
                winsound.Beep(freq, dur_ms)
                if i + 1 < times:
                    import time

                    time.sleep(0.05)
        except Exception:
            # 无声卡/权限时静默
            pass

    threading.Thread(target=_run, name="beep", daemon=True).start()
