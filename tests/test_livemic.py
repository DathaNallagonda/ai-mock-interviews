import io
import wave

import numpy as np

from mockint.livemic import LiveMic, decode_to_pcm

RATE = 48000
FRAME = 960


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def tone(seconds, amp=4000):
    n = int(RATE * seconds)
    return (amp * np.sin(np.arange(n) * 2 * np.pi * 220 / RATE)).astype(np.int16)


def quiet(seconds, amp=30):
    rng = np.random.default_rng(0)
    return rng.integers(-amp, amp, int(RATE * seconds)).astype(np.int16)


def run(mic, clock, signal):
    out = []
    for start in range(0, len(signal), FRAME):
        chunk = signal[start : start + FRAME]
        clock.t += len(chunk) / RATE
        mic.feed(chunk, RATE)
        out.append(mic.output(len(chunk)))
    return np.concatenate(out)


def test_captures_one_utterance_with_pre_roll():
    clock = Clock()
    mic = LiveMic(clock=clock)
    run(mic, clock, np.concatenate([quiet(1.0), tone(1.5), quiet(1.5)]))
    polled = mic.poll()
    assert len(polled["utterances"]) == 1
    utt = polled["utterances"][0]
    assert 1.2 <= utt["seconds"] <= 1.8 and utt["cut"] is None
    with wave.open(io.BytesIO(utt["wav"])) as w:
        assert w.getframerate() == RATE and w.getnframes() / RATE >= 1.5
    assert polled["quiet_for"] > 0.5 and not polled["speaking"]


def test_short_noise_is_ignored():
    clock = Clock()
    mic = LiveMic(clock=clock)
    run(mic, clock, np.concatenate([quiet(0.5), tone(0.1), quiet(1.5)]))
    assert mic.poll()["utterances"] == []


def test_speaking_over_playback_cuts_it_off():
    clock = Clock()
    mic = LiveMic(clock=clock)
    mic.play(np.full(RATE * 5, 1000, np.int16), play_id=7)
    out = run(mic, clock, np.concatenate([quiet(1.0), tone(1.2), quiet(1.2), quiet(1.0)]))
    polled = mic.poll()
    cut = polled["utterances"][0]["cut"]
    assert cut["play_id"] == 7 and 0.15 < cut["fraction"] < 0.35
    assert not polled["playing"]
    assert np.all(out[-RATE // 2 :] == 0)


def test_a_cough_pauses_then_resumes_playback():
    clock = Clock()
    mic = LiveMic(clock=clock)
    mic.play(np.full(RATE * 4, 1000, np.int16), play_id=3)
    run(mic, clock, np.concatenate([quiet(0.5), tone(0.35), quiet(1.2)]))
    polled = mic.poll()
    assert polled["utterances"] == [] and polled["playing"]
    rest = run(mic, clock, quiet(0.5))
    assert np.all(rest == 1000)


def test_decode_mp3_like_audio_to_48k_mono():
    import av

    buffer = io.BytesIO()
    with av.open(buffer, "w", format="wav") as container:
        stream = container.add_stream("pcm_s16le", rate=24000, layout="mono")
        frame = av.AudioFrame.from_ndarray(tone(0.5).reshape(1, -1)[:, :12000], format="s16", layout="mono")
        frame.sample_rate = 24000
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    pcm = decode_to_pcm(buffer.getvalue())
    assert pcm.dtype == np.int16 and abs(len(pcm) - RATE // 2) < 2000


def test_frame_callback_returns_matching_stereo_frame():
    import av

    mic = LiveMic()
    mic.play(np.full(RATE, 1234, np.int16), play_id=1)
    data = np.zeros((1, FRAME * 2), np.int16)
    frame = av.AudioFrame.from_ndarray(data, format="s16", layout="stereo")
    frame.sample_rate = RATE
    frame.pts = 0
    out = mic(frame)
    assert out.samples == FRAME and out.layout.name == "stereo" and out.sample_rate == RATE
    assert np.all(out.to_ndarray() == 1234)
