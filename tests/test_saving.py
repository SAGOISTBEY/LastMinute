"""Slow encoders, clean cuts and lost microphones: python3 tests/test_saving.py"""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import engine as E  # noqa: E402

SRC = "videotestsrc is-live=true pattern=ball ! video/x-raw,format=NV12,width=640,height=360,framerate=60/1"


def recorder(delay=0, seconds=4, warm=6, **sound):
    """delay: how long the encoder takes for one picture, in microseconds"""
    enc = list(E.pick_encoder())
    if delay:
        enc[1] = f"identity sleep-time={delay} ! {enc[1]}"
    E._picked["test"] = tuple(enc)
    errors = []
    r = E.Recorder(seconds, lambda text, source: errors.append(source))
    r.start(SRC, 60, sound.get("system", False), sound.get("mic", False), "test")
    time.sleep(warm)
    return r, errors


def frames(path, raw=False):
    out = subprocess.run(["ffprobe", "-v", "error", *(["-ignore_editlist", "1"] if raw else []), "-select_streams", "v",
                          "-show_entries", "frame=pts_time", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    return len(json.loads(out)["frames"])


def fast(d):
    r, errors = recorder()
    try:
        assert not r.slow(), "a fast encoder is called slow"
        t = time.monotonic()
        m = r.freeze(2.5)
        assert time.monotonic() - t < 0.05, "freeze() must not wait"
        snap = r.complete(m)
        assert snap[5] == m.end and snap[5] - snap[4] == 2.5e9, "the clip was cut"
        assert not r.moments
        plain, clean, small = (os.path.join(d, n) for n in ("plain.mp4", "clean.mp4", "small.mp4"))
        r.write(snap, plain), r.write(snap, clean, strict=True), r.write(snap, small, 180, strict=True)
        counts = [(frames(p), frames(p, True)) for p in (plain, clean, small)]
        print("shown, really in the file:", counts)
        assert counts[0][1] > counts[0][0], "this clip should have hidden pictures"
        for shown, real in counts[1:]:
            assert shown == real and abs(shown - counts[0][0]) <= 1, "hidden pictures are left"
        # the recording is stopped (quit) right after the key press
        m = r.freeze(2)
        r.stop()
        assert r.complete(m)[0]
    finally:
        r.stop()
    assert not errors, errors


def slow(d):
    r, _ = recorder(200000, warm=8)
    try:
        assert r.slow(), "the slow encoder was not noticed"
        m = r.freeze(3)
        behind = (m.end - m.items[0][-1][0]) / 1e9
        snap = r.complete(m)
        left = (snap[5] - snap[0][-1][0]) / 1e9
        print("slow encoder: %.2f s behind at the press, %.2f s after waiting" % (behind, left))
        assert behind > 0.3 and left < behind and left <= 0.45, "the end is missing"
        assert snap[5] == m.end
        # it never arrives: the clip must end where the pictures end
        m = r.freeze(3)
        r.stop()
        snap = r.complete(m)
        assert snap[5] < m.end and snap[5] - snap[0][-1][0] < 20e6, "promises missing pictures"
        path = r.write(snap, os.path.join(d, "slow.mp4"))
        length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                      capture_output=True, text=True, check=True).stdout)
        assert abs(length - (snap[5] - snap[4]) / 1e9) < 0.03
    finally:
        r.stop()


def pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True).stdout.strip()


def microphone():
    """An unplugged microphone is not replaced, and the picture goes on."""
    try:
        if not E._on_pipewire():
            return print("skipped: the microphone test needs PipeWire")
    except OSError:
        return
    module = pactl("load-module", "module-null-sink", "media.class=Audio/Source/Virtual", "sink_name=lmtest")
    r = None
    try:
        time.sleep(0.5)
        r, errors = recorder(warm=3, mic="lmtest", system=True)
        assert r.has_sound and not errors, errors
        pactl("unload-module", module)
        module = None
        time.sleep(1.5)
        assert errors == [E.MIC], errors
        ours = [x for x in json.loads(pactl("-f", "json", "list", "source-outputs"))
                if x["properties"].get("application.name") == "LastMinute"
                and x["properties"].get("application.process.id") == str(os.getpid())]
        assert len(ours) == 1, "the microphone was replaced"       # only the speakers
        assert r.buffered() >= 3.9, "the buffer was lost"
        video, audio, *_, end = r.snapshot(1)
        assert end - video[-1][0] < 0.1e9 and end - audio[-1][0] < 0.1e9, "picture or sound stopped"
        print("microphone unplugged: the recording goes on")
    finally:
        if module:
            pactl("unload-module", module)
        if r:
            r.stop()


def early_sound():
    """Sound that is already waiting when the clock starts must not be stamped years ahead:
    the mixer would leave out the speakers (game, voice chat) and nobody would notice."""
    Gst = E.Gst
    text = E.Recorder()._audio_text(True, False)
    if not text:
        return print("skipped: no sound here")
    pipe, clock, off = Gst.parse_launch(text), Gst.SystemClock.obtain(), []

    def probe(_pad, info):
        off.append(abs(clock.get_time() - pipe.get_base_time() - info.get_buffer().pts) / 1e9)
        return Gst.PadProbeReturn.OK
    pipe.get_by_name(f"snd{E.SPEAKER}").get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, probe)
    pipe.use_clock(clock)
    pipe.set_start_time(Gst.CLOCK_TIME_NONE)
    pipe.set_base_time(clock.get_time() + 300 * Gst.MSECOND)
    try:
        pipe.set_state(Gst.State.PLAYING)
        time.sleep(2)
    finally:
        pipe.set_state(Gst.State.NULL)
    assert off, "no sound arrived"
    assert max(off) < 1, f"sound is stamped {max(off):.0f} s away from the clock"
    print("early sound: stays in the clip")


with tempfile.TemporaryDirectory() as folder:
    fast(folder)
    slow(folder)
microphone()
early_sound()
print("OK")
