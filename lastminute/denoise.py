"""Takes keyboard, mouse and fans out of the microphone with RNNoise, a small neural
network (librnnoise, optional). While somebody talks it cleans the sound; while nobody
does, the microphone is turned down, because loud key strokes would get through."""
import ctypes
import ctypes.util
from array import array
from collections import deque

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

RATE, FRAME = 48000, 480              # RNNoise knows nothing else: 10 ms
STEP = FRAME * Gst.SECOND // RATE
DELAY = 2 * STEP                      # RNNoise returns the sound this much later
# Speech: VOICED of the next WINDOW frames sound like a voice. A key stroke is shorter.
WINDOW, VOICED, SURE = 10, 6, 0.7
HOLD = 30                             # frames that stay open after the last word
CLOSED = 0.03                         # -30 dB
LATENCY = (WINDOW + 5) * STEP         # what the mixer has to wait for


def _load():
    for name in ("librnnoise.so.0", ctypes.util.find_library("rnnoise")):
        try:
            lib = ctypes.CDLL(name) if name else None
            if lib is None:
                continue
            lib.rnnoise_create.argtypes, lib.rnnoise_create.restype = [ctypes.c_void_p], ctypes.c_void_p
            lib.rnnoise_destroy.argtypes, lib.rnnoise_destroy.restype = [ctypes.c_void_p], None
            lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p] * 3
            lib.rnnoise_process_frame.restype = ctypes.c_float
            return lib
        except (OSError, AttributeError):
            continue
    return None


_lib = _load()


def available():
    return _lib is not None


class Denoiser:
    """Mono samples (-1 to 1) in frames of 10 ms; the answer comes WINDOW - 1 frames later."""

    def __init__(self):
        self.state = _lib.rnnoise_create(None)
        if not self.state:
            raise MemoryError("RNNoise could not be started")
        self.buffer = (ctypes.c_float * FRAME)()
        self.waiting = deque()        # (stamp, samples, voiced)
        self.open, self.gain = 0, CLOSED

    def __del__(self):
        if getattr(self, "state", None):
            _lib.rnnoise_destroy(self.state)
            self.state = None

    def frame(self, stamp, samples):
        """Returns (stamp, samples) of an earlier frame or None"""
        self.buffer[:] = [x * 32768 for x in samples]
        voice = _lib.rnnoise_process_frame(self.state, self.buffer, self.buffer)
        self.waiting.append((stamp, self.buffer[:], voice >= SURE))
        if len(self.waiting) < WINDOW:
            return None
        if sum(w[2] for w in self.waiting) >= VOICED:
            self.open = WINDOW + HOLD
        want = 1.0 if self.open > 0 else CLOSED
        self.open -= 1
        stamp, sound, _ = self.waiting.popleft()
        # opens within a few ms, closes slowly: no clicks
        gain, speed, out = self.gain, 0.004 if want > self.gain else 0.0006, []
        for x in sound:
            gain += (want - gain) * speed
            out.append(x * gain / 32768)
        self.gain = gain
        return stamp, out


class Filter:
    """Sits on an identity element that carries F32LE stereo at 48 kHz."""
    CAPS = f"audio/x-raw,format=F32LE,layout=interleaved,rate={RATE},channels=2"

    def __init__(self, identity, on):
        self.on = on
        self.out = identity.get_static_pad("src")
        self.pad = identity.get_static_pad("sink")
        self._reset()
        self.probe = self.pad.add_probe(Gst.PadProbeType.BUFFER, self._buffer)

    def _reset(self):
        self.denoiser, self.rest, self.next = None, array("f"), None

    def remove(self):
        """After the pipeline has stopped"""
        self.pad.remove_probe(self.probe)
        self.pad = self.out = None
        self._reset()

    def _buffer(self, _pad, info):
        if not self.on:
            if self.denoiser:
                self._reset()
            return Gst.PadProbeReturn.OK
        buffer = info.get_buffer()
        if buffer.pts == Gst.CLOCK_TIME_NONE:
            return Gst.PadProbeReturn.OK
        if self.denoiser is None:
            self.denoiser = Denoiser()
        if self.next is not None and abs(buffer.pts - self.next) > 4 * STEP:
            self.rest = array("f")            # a gap: what is left belongs to before
        stereo = array("f")
        stereo.frombytes(buffer.extract_dup(0, buffer.get_size()))
        stamp = buffer.pts - len(self.rest) * Gst.SECOND // RATE
        self.next = buffer.pts + len(stereo) // 2 * Gst.SECOND // RATE
        mono = self.rest
        mono.extend((a + b) / 2 for a, b in zip(stereo[0::2], stereo[1::2]))
        done = len(mono) // FRAME * FRAME
        for i in range(0, done, FRAME):
            got = self.denoiser.frame(stamp + i * Gst.SECOND // RATE, mono[i:i + FRAME])
            if got and got[0] >= DELAY:
                self._push(got[0] - DELAY, got[1])
        self.rest = mono[done:]
        return Gst.PadProbeReturn.DROP        # the cleaned sound takes its place

    def _push(self, stamp, samples):
        both = array("f", bytes(FRAME * 8))
        both[0::2] = both[1::2] = array("f", samples)
        new = Gst.Buffer.new_wrapped(both.tobytes())
        new.pts, new.duration = stamp, STEP
        self.out.push(new)
