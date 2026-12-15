import io
import threading
import time
import wave
from collections import deque
from typing import Any

import numpy as np

RATE = 48000


def decode_to_pcm(audio: bytes, rate: int = RATE) -> np.ndarray:
    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
    chunks = []
    with av.open(io.BytesIO(audio)) as container:
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.int16) if chunks else np.zeros(0, np.int16)


def to_wav(pcm: np.ndarray, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm.astype(np.int16).tobytes())
    return buffer.getvalue()


class LiveMic:
    def __init__(
        self,
        start_seconds: float = 0.25,
        end_silence: float = 0.9,
        min_speech: float = 0.6,
        max_seconds: float = 90.0,
        pre_roll: float = 0.3,
        floor_level: float = 350.0,
        ratio: float = 3.0,
        clock=time.monotonic,
    ):
        self.start_seconds = start_seconds
        self.end_silence = end_silence
        self.min_speech = min_speech
        self.max_seconds = max_seconds
        self.pre_roll = pre_roll
        self.floor_level = floor_level
        self.ratio = ratio
        self.clock = clock
        self.lock = threading.Lock()
        self.noise = floor_level / ratio
        self.rate = RATE
        self.pre: deque = deque()
        self.pre_len = 0
        self.speech: list[np.ndarray] = []
        self.speaking = False
        self.voiced_run = 0.0
        self.silent_run = 0.0
        self.utterances: list[dict[str, Any]] = []
        self.playback = np.zeros(0, np.int16)
        self.play_pos = 0
        self.play_id: Any = None
        self.cut: dict[str, Any] | None = None
        self.paused = False
        self.quiet_since = clock()
        self.frames = 0

    def play(self, pcm: np.ndarray, play_id: Any) -> None:
        with self.lock:
            self.playback = pcm.astype(np.int16)
            self.play_pos = 0
            self.play_id = play_id
            self.paused = False
            self.quiet_since = self.clock()

    def stop(self) -> None:
        with self.lock:
            self.playback = np.zeros(0, np.int16)
            self.play_pos = 0
            self.play_id = None
            self.paused = False
            self.quiet_since = self.clock()

    def playing(self) -> bool:
        return self.play_pos < len(self.playback)

    def _level(self, mono: np.ndarray) -> float:
        return float(np.sqrt(np.mean(mono.astype(np.float64) ** 2))) if len(mono) else 0.0

    def feed(self, mono: np.ndarray, rate: int) -> None:
        seconds = len(mono) / rate
        level = self._level(mono)
        with self.lock:
            self.rate = rate
            self.frames += 1
            threshold = max(self.floor_level, self.noise * self.ratio)
            voiced = level >= threshold
            if not self.speaking and not voiced:
                self.noise = 0.95 * self.noise + 0.05 * level
            if self.speaking:
                self.speech.append(mono.copy())
                self.silent_run = 0.0 if voiced else self.silent_run + seconds
                length = sum(len(c) for c in self.speech) / rate
                if self.silent_run >= self.end_silence or length >= self.max_seconds:
                    self._finish(length)
                return
            self.pre.append(mono.copy())
            self.pre_len += len(mono)
            while self.pre and self.pre_len - len(self.pre[0]) >= self.pre_roll * rate:
                self.pre_len -= len(self.pre.popleft())
            self.voiced_run = self.voiced_run + seconds if voiced else 0.0
            if self.voiced_run >= self.start_seconds:
                self.speaking = True
                self.silent_run = 0.0
                self.speech = list(self.pre)
                self.pre.clear()
                self.pre_len = 0
                if self.playing():
                    self.cut = {"play_id": self.play_id, "fraction": round(self.play_pos / max(1, len(self.playback)), 3)}
                    self.paused = True

    def _finish(self, length: float) -> None:
        pcm = np.concatenate(self.speech) if self.speech else np.zeros(0, np.int16)
        spoken = length - self.silent_run
        if spoken >= self.min_speech:
            self.utterances.append({"wav": to_wav(pcm, self.rate), "seconds": round(spoken, 2), "cut": self.cut})
            if self.cut:
                self.playback = np.zeros(0, np.int16)
                self.play_pos = 0
        self.paused = False
        self.cut = None
        self.speech = []
        self.speaking = False
        self.voiced_run = 0.0
        self.silent_run = 0.0
        self.quiet_since = self.clock()

    def output(self, samples: int) -> np.ndarray:
        with self.lock:
            out = np.zeros(samples, np.int16)
            if not self.paused and self.play_pos < len(self.playback):
                chunk = self.playback[self.play_pos : self.play_pos + samples]
                out[: len(chunk)] = chunk
                self.play_pos += len(chunk)
                if self.play_pos >= len(self.playback):
                    self.quiet_since = self.clock()
            return out

    def __call__(self, frame):
        import av

        channels = len(frame.layout.channels)
        data = frame.to_ndarray()
        if frame.format.is_planar:
            mono = data.mean(axis=0)
        else:
            mono = data.reshape(-1, channels).mean(axis=1)
        if frame.format.name.startswith("flt"):
            mono = mono * 32767
        mono = mono.astype(np.int16)
        self.feed(mono, frame.sample_rate)
        out = self.output(frame.samples)
        packed = np.repeat(out, channels).reshape(1, -1)
        result = av.AudioFrame.from_ndarray(packed, format="s16", layout=frame.layout.name)
        result.sample_rate = frame.sample_rate
        result.pts = frame.pts
        result.time_base = frame.time_base
        return result

    def poll(self) -> dict[str, Any]:
        with self.lock:
            utterances, self.utterances = self.utterances, []
            playing = self.playing()
            return {
                "utterances": utterances,
                "speaking": self.speaking,
                "playing": playing,
                "play_id": self.play_id if playing else None,
                "last_play_id": self.play_id,
                "quiet_for": 0.0 if (playing or self.speaking) else self.clock() - self.quiet_since,
                "active": self.frames > 0,
            }
