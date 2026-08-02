from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import ROOT, VoiceBind

# Google / 杂音常见误识别 → 规范词
_ASR_FIXES: list[tuple[str, str]] = [
    ("皇牌", "黄牌"),
    ("黄排", "黄牌"),
    ("网牌", "黄牌"),
    ("王牌", "黄牌"),
    ("黄派", "黄牌"),
    ("洪牌", "红牌"),
    ("横牌", "红牌"),
    ("红排", "红牌"),
    ("红派", "红牌"),
    ("兰牌", "蓝牌"),
    ("男牌", "蓝牌"),
    ("蓝排", "蓝牌"),
    ("蓝派", "蓝牌"),
    ("南牌", "蓝牌"),
    ("今生", "金身"),
    ("金生", "金身"),
    ("精神", "金身"),
    ("今身", "金身"),
    ("展现", "闪现"),
    ("善现", "闪现"),
    ("闪线", "闪现"),
    ("前线", "闪现"),
]

DEFAULT_VOSK_MODEL = ROOT / "models" / "vosk-model-small-cn-0.22"


@dataclass(frozen=True)
class VoiceHit:
    kind: str  # "card" | "key"
    value: str
    phrase: str
    raw_text: str


VoiceCallback = Callable[[VoiceHit], None]
StatusCallback = Callable[[str], None]


def normalize_asr(text: str) -> str:
    raw = text.strip().replace(" ", "").replace("，", "").replace(",", "")
    for wrong, right in _ASR_FIXES:
        if wrong in raw:
            raw = raw.replace(wrong, right)
    return raw


def match_voice_bind(text: str, binds: list[VoiceBind]) -> VoiceHit | None:
    raw = normalize_asr(text)
    if not raw:
        return None

    hits: list[tuple[int, VoiceBind, str]] = []
    for bind in binds:
        for word in bind.words:
            w = word.strip().replace(" ", "")
            if not w:
                continue
            # 完整包含，或整段识别结果就是该口令（支持单字「黄」「金」）
            if w in raw or raw == w:
                hits.append((len(w), bind, w))
    if not hits:
        return None

    # 长短语优先，避免「金牌」被「金」抢走
    hits.sort(key=lambda x: x[0], reverse=True)
    _, bind, phrase = hits[0]
    if bind.action in ("yellow", "red", "blue"):
        return VoiceHit(kind="card", value=bind.action, phrase=phrase, raw_text=text)
    if bind.key:
        return VoiceHit(kind="key", value=bind.key, phrase=phrase, raw_text=text)
    return None


def _grammar_words(binds: list[VoiceBind]) -> list[str]:
    words: list[str] = []
    seen: set[str] = set()
    for bind in binds:
        for w in bind.words:
            t = w.strip()
            if t and t not in seen:
                seen.add(t)
                words.append(t)
    for extra in ("黄", "红", "蓝", "金", "闪"):
        if extra not in seen:
            words.append(extra)
    return words


class VoiceListener:
    """语音指令：默认离线 Vosk（限定词表），可回退 Google 在线。

    热键切换：按一次开始持续听，再按一次关闭。
    """

    def __init__(
        self,
        on_hit: VoiceCallback,
        binds: list[VoiceBind],
        *,
        enabled: bool = True,
        mode: str = "toggle",
        engine: str = "vosk",
        record_seconds: float = 1.8,
        model_path: str = "",
        on_status: StatusCallback | None = None,
    ) -> None:
        self.on_hit = on_hit
        self.binds = binds
        self.enabled = enabled
        # toggle=热键开关持续听 | ptt=按一次录一小段 | continuous=启动即听
        self.mode = mode if mode in ("toggle", "ptt", "continuous") else "toggle"
        self.engine = engine if engine in ("vosk", "google") else "vosk"
        self.record_seconds = max(0.8, min(record_seconds, 4.0))
        self.model_path = Path(model_path) if model_path else DEFAULT_VOSK_MODEL
        self.on_status = on_status
        self._stop = threading.Event()
        self._listen_stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._busy = threading.Lock()
        self.available = False
        self.listening = False
        self.last_error = ""
        self.last_text = ""
        self._active_engine = ""
        self._vosk = None  # (Model, sample_rate)
        self._sr = None

    def update_binds(self, binds: list[VoiceBind]) -> None:
        self.binds = binds

    def _status(self, msg: str) -> None:
        if self.on_status:
            self.on_status(msg)

    def start(self) -> None:
        """只初始化引擎；默认不立刻听，等热键打开。"""
        if not self.enabled:
            return
        self._stop.clear()
        if self.engine == "vosk" and self._init_vosk():
            self._active_engine = "vosk"
        elif self._init_google():
            self._active_engine = "google"
            if self.engine == "vosk":
                self._status("Vosk不可用，已回退 Google 在线识别")
        else:
            return

        self.available = True
        tag = "离线Vosk" if self._active_engine == "vosk" else "在线Google"
        if self.mode == "continuous":
            self.start_listening()
        else:
            self._status(f"{tag} 已关闭 · 按热键开启听音")

    def stop(self) -> None:
        self.stop_listening()
        self._stop.set()

    def toggle_listening(self) -> None:
        """热键：开/关持续语音识别。"""
        if not self.enabled or not self.available:
            self._status(self.last_error or "语音未就绪")
            return
        if self.listening:
            self.stop_listening()
        else:
            self.start_listening()

    def start_listening(self) -> None:
        if self.listening:
            return
        if self._thread and self._thread.is_alive():
            return
        self._listen_stop.clear()
        self.listening = True
        tag = "离线Vosk" if self._active_engine == "vosk" else "在线Google"
        self._thread = threading.Thread(
            target=self._run_continuous, name="voice-listen", daemon=True
        )
        self._thread.start()
        self._status(f"{tag} 听音中 · 再按热键关闭")

    def stop_listening(self) -> None:
        if not self.listening and not (self._thread and self._thread.is_alive()):
            if self.available:
                tag = "离线Vosk" if self._active_engine == "vosk" else "在线Google"
                self._status(f"{tag} 已关闭 · 按热键开启听音")
            return
        self._listen_stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.listening = False
        if self.available and not self._stop.is_set():
            tag = "离线Vosk" if self._active_engine == "vosk" else "在线Google"
            self._status(f"{tag} 已关闭 · 按热键开启听音")

    def trigger_ptt(self) -> None:
        """兼容旧接口：toggle 模式下等同开关；ptt 模式录一小段。"""
        if self.mode != "ptt":
            self.toggle_listening()
            return
        if not self.enabled or not self.available:
            self._status(self.last_error or "语音未就绪")
            return
        if not self._busy.acquire(blocking=False):
            self._status("正在听，稍等…")
            return
        threading.Thread(target=self._ptt_worker, name="voice-ptt", daemon=True).start()

    def _init_vosk(self) -> bool:
        try:
            from vosk import Model
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"未安装 vosk: {exc}"
            return False
        if not self.model_path.exists():
            self.last_error = f"缺少模型目录: {self.model_path}"
            return False
        try:
            model = Model(str(self.model_path))
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"加载Vosk模型失败: {exc}"
            return False
        self._vosk = (model, 16000)
        return True

    def _make_vosk_rec(self):
        from vosk import KaldiRecognizer

        model, rate = self._vosk
        words = _grammar_words(self.binds)
        grammar = json.dumps(words + ["[unk]"], ensure_ascii=False)
        return KaldiRecognizer(model, rate, grammar)

    def _init_google(self) -> bool:
        try:
            import speech_recognition as sr
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"语音库不可用: {exc}"
            self._status(self.last_error)
            return False

        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = 0.6
        recognizer.non_speaking_duration = 0.35
        try:
            mic = sr.Microphone()
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"未找到麦克风: {exc}"
            self._status(self.last_error)
            return False

        with mic as source:
            try:
                recognizer.adjust_for_ambient_noise(source, duration=0.5)
            except Exception:
                pass
            recognizer.energy_threshold = max(recognizer.energy_threshold, 300)

        self._sr = (sr, recognizer, mic)
        return True

    def _handle_text(self, text: str) -> None:
        self.last_text = text
        hit = match_voice_bind(text, self.binds)
        if hit:
            self._status(f"听到「{text}」→ {hit.phrase}")
            self.on_hit(hit)
        else:
            self._status(f"听到「{text}」但未匹配指令")

    def _record_pcm16(self) -> bytes | None:
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"录音依赖缺失: {exc}"
            return None
        rate = 16000
        frames = int(self.record_seconds * rate)
        audio = sd.rec(frames, samplerate=rate, channels=1, dtype="int16")
        sd.wait()
        return np.asarray(audio).tobytes()

    def _recognize_vosk(self, pcm: bytes) -> str | None:
        rec = self._make_vosk_rec()
        rec.AcceptWaveform(pcm)
        data = json.loads(rec.FinalResult())
        text = (data.get("text") or "").strip()
        return text or None

    def _recognize_google_audio(self, audio) -> str | None:
        sr, recognizer, _mic = self._sr
        try:
            return recognizer.recognize_google(audio, language="zh-CN")
        except sr.UnknownValueError:
            return None
        except sr.RequestError as exc:
            self.last_error = f"语音网络错误: {exc}"
            return None

    def _ptt_worker(self) -> None:
        try:
            self._status("正在听…请说黄牌/红牌/蓝牌")
            if self._active_engine == "vosk":
                pcm = self._record_pcm16()
                if not pcm:
                    self._status(self.last_error or "录音失败")
                    return
                text = self._recognize_vosk(pcm)
            else:
                _sr, recognizer, mic = self._sr
                with mic as source:
                    audio = recognizer.listen(
                        source,
                        timeout=self.record_seconds + 0.5,
                        phrase_time_limit=self.record_seconds,
                    )
                text = self._recognize_google_audio(audio)

            if not text:
                self._status(self.last_error or "没听清，再按热键说一次")
                return
            self._handle_text(text)
        except Exception as exc:  # noqa: BLE001
            if type(exc).__name__ == "WaitTimeoutError":
                self._status("超时未检测到说话")
            else:
                self.last_error = str(exc)
                self._status(f"语音异常: {exc}")
        finally:
            self._busy.release()

    def _run_continuous(self) -> None:
        if self._active_engine == "vosk":
            self._run_continuous_vosk()
        else:
            self._run_continuous_google()

    def _run_continuous_vosk(self) -> None:
        import queue
        import time

        import sounddevice as sd

        q: queue.Queue[bytes] = queue.Queue()
        rate = 16000
        rec = self._make_vosk_rec()
        cooldown_until = 0.0

        def _cb(indata, _frames, _time, status) -> None:  # noqa: ANN001
            q.put(bytes(indata))

        def _try_fire(text: str) -> bool:
            nonlocal rec, cooldown_until
            text = (text or "").strip()
            if not text:
                return False
            now = time.perf_counter()
            if now < cooldown_until:
                return False
            if not match_voice_bind(text, self.binds):
                return False
            self._handle_text(text)
            cooldown_until = now + 0.5
            rec = self._make_vosk_rec()
            return True

        try:
            with sd.RawInputStream(
                samplerate=rate,
                blocksize=2000,  # 更小块 → 更快出 partial
                dtype="int16",
                channels=1,
                callback=_cb,
            ):
                while not self._listen_stop.is_set() and not self._stop.is_set():
                    try:
                        data = q.get(timeout=0.12)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(data):
                        text = (json.loads(rec.Result()).get("text") or "").strip()
                        _try_fire(text)
                    else:
                        # 未说完就用 partial 匹配「黄/红/金」等短词
                        partial = (json.loads(rec.PartialResult()).get("partial") or "").strip()
                        if partial:
                            _try_fire(partial)
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            self._status(f"听音异常: {exc}")
        finally:
            self.listening = False

    def _run_continuous_google(self) -> None:
        _sr, recognizer, mic = self._sr
        try:
            while not self._listen_stop.is_set() and not self._stop.is_set():
                try:
                    with mic as source:
                        audio = recognizer.listen(source, timeout=1.5, phrase_time_limit=2.2)
                    text = self._recognize_google_audio(audio)
                    if text:
                        self._handle_text(text)
                except Exception as exc:  # noqa: BLE001
                    if type(exc).__name__ == "WaitTimeoutError":
                        continue
                    self.last_error = str(exc)
                    self._listen_stop.wait(0.3)
        finally:
            self.listening = False
