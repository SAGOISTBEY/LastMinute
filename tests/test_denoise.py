"""Noise suppression of the microphone: python3 tests/test_denoise.py
Key strokes and an artificial voice go through the filter as in a recording."""
import math
import os
import random
import sys
from array import array

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import engine as E  # noqa: E402
from lastminute import denoise as D  # noqa: E402

Gst, R = E.Gst, D.RATE


def keys(seconds, loud=0.18):
    """Typing: the noise of a key going down and up"""
    out, t = [random.gauss(0, 0.0008) for _ in range(int(seconds * R))], 0.1
    while t < seconds - 0.2:
        for start, amp in ((t, loud), (t + 0.07, loud / 2)):
            f, i0 = random.uniform(1800, 3500), int(start * R)
            for i in range(2400):
                out[i0 + i] += amp * math.exp(-i / 350) * (random.gauss(0, 0.5) + 0.5 * math.sin(6.283 * f * i / R))
        t += random.uniform(0.11, 0.28)
    return out


def voice(seconds):
    """Vowels: a buzzing pitch through three resonances, in syllables"""
    n, out, phase = int(seconds * R), [], 0.0
    filters = [[f, w, 0.0, 0.0] for f, w in ((600, 80), (1200, 100), (2500, 160))]
    for i in range(n):
        phase += (125 + 20 * math.sin(6.283 * 0.8 * i / R)) / R
        pulse, x = 0.0, 0.0
        if phase >= 1:
            phase, pulse = phase - 1, 1.0
        for q in filters:
            r = math.exp(-3.1416 * q[1] / R)
            q[2], q[3] = pulse + 2 * r * math.cos(6.283 * q[0] / R) * q[2] - r * r * q[3], q[2]
            x += q[2]
        out.append(x * (0.55 + 0.45 * math.sin(6.283 * 3.5 * i / R)))
    top = max(map(abs, out))
    return [x / top * 0.4 for x in out]


def level(x):
    return 10 * math.log10(sum(s * s for s in x) / len(x) + 1e-12)


def through(samples, on=True, gap=None):
    """Sends the sound in pieces of 7 ms; returns {stamp: samples}. gap: index and pause"""
    pipe = Gst.parse_launch(f"appsrc name=i format=time caps=\"{D.Filter.CAPS}\" ! identity name=clean silent=true "
                            "! appsink name=o sync=false max-buffers=0")
    f = D.Filter(pipe.get_by_name("clean"), on)
    src, sink, out, size, late = pipe.get_by_name("i"), pipe.get_by_name("o"), {}, 336, 0
    pipe.set_state(Gst.State.PLAYING)
    for i in range(0, len(samples), size):
        part = array("f", (x for s in samples[i:i + size] for x in (s, s)))
        if gap and i >= gap[0] and not late:
            late = gap[1]
        b = Gst.Buffer.new_wrapped(part.tobytes())
        b.pts, b.duration = 10 * Gst.SECOND + late + i * Gst.SECOND // R, len(part) // 2 * Gst.SECOND // R
        src.emit("push-buffer", b)
    src.emit("end-of-stream")
    while (sample := sink.emit("pull-sample")) is not None:
        b = sample.get_buffer()
        a = array("f")
        a.frombytes(b.extract_dup(0, b.get_size()))
        assert a[0::2] == a[1::2]
        out[b.pts - 10 * Gst.SECOND] = a[0::2]
    pipe.set_state(Gst.State.NULL)
    f.remove()
    return out


def flat(parts):
    return [x for t in sorted(parts) for x in parts[t]]


if not D.available():
    assert "identity name=clean" not in E.Recorder()._audio_text(False, True)
    print("skipped: RNNoise is not installed")
    sys.exit()
text = E.Recorder()._audio_text(True, True)
if text:                                  # needs an encoder for sound
    pipe = Gst.parse_launch(text)
    assert pipe.get_by_name("clean") and pipe.get_by_name("mix").get_property("latency") == D.LATENCY
    assert "name=clean" not in E.Recorder()._audio_text(True, False), "the speakers must stay as they are"
random.seed(4)
typed = keys(4)
before, after = level(typed[R:]), level(flat(through(typed))[R:])
print("typing: %.0f dB -> %.0f dB" % (before, after))
assert after < before - 25, "key strokes are still there"

talk = [0.0] * R + voice(3) + [0.0] * R
parts = through(talk)
a, b = level(talk[int(1.2 * R):4 * R]), level(flat(parts)[int(1.2 * R):4 * R])
print("voice: %.0f dB -> %.0f dB" % (a, b))
assert abs(a - b) < 4, "the voice is damaged"
stamps = sorted(parts)
assert all(y - x == D.STEP or abs(y - x - D.STEP) < 50000 for x, y in zip(stamps, stamps[1:])), "gaps"
# in time: compare the first moment that is loud
loud = lambda t0, x: t0 + next(i for i, s in enumerate(x) if abs(s) > 0.03) * 1000 / R  # noqa: E731
off = loud(stamps[0] / 1e6, flat(parts)) - loud(0, talk)
print("shifted by %.0f ms" % off)
assert abs(off) < 25, "the voice is not in time"

assert abs(level(flat(through(typed, on=False))) - level(typed)) < 0.01, "switched off, it must change nothing"
parts = through(typed, gap=(2 * R, 5 * Gst.SECOND))
assert max(parts) > 8.5 * Gst.SECOND and not any(2.1 * Gst.SECOND < t < 6.9 * Gst.SECOND for t in parts), "pause is lost"
print("OK")
