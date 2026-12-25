"""Runs the engine with a test picture: python3 tests/test_engine.py"""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute.engine import Recorder, audio_devices, pick_encoder  # noqa: E402

# the processor alone may be too slow for 1440p; that case belongs to test_saving.py
SOFT = pick_encoder(os.environ.get("ENCODER"))[0] in ("x264enc", "openh264enc")
WIDTH, HEIGHT, MIDDLE, SMALL = (1280, 720, 540, 360) if SOFT else (2560, 1440, 1080, 720)
SRC = ("videotestsrc is-live=true pattern=ball "
       f"! video/x-raw,format=NV12,width={WIDTH},height={HEIGHT},framerate=75/1")


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_name,width,height,duration,nb_frames", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"]


def main():
    speakers, mics = audio_devices()
    print("speakers:", speakers, "microphones:", mics)
    assert speakers, "no speakers found"
    errors = []
    r = Recorder(seconds=5, on_error=lambda text, source: errors.append(text))
    try:
        run(r)
    finally:
        r.stop()      # a pipeline that is still running crashes Python on exit
    assert not errors, errors
    print("OK")


def pictures(path):
    """Checksums of what a player shows, and the picture times"""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-fps_mode", "passthrough", "-copyts",
                          "-enc_time_base", "1:90000", "-f", "framemd5", "-"],
                         capture_output=True, text=True, check=True).stdout
    rows = [x.split(",") for x in out.splitlines() if x and x[0] != "#"]
    return [x[5].strip() for x in rows], [int(x[2]) / 90000 for x in rows]


def exact(r, d):
    """Clips end when saving was asked for and are exactly as long as wanted."""
    for seconds in (1.3, 2, 3):
        time.sleep(0.37)             # somewhere between two keyframes
        clock = r.pipeline.get_clock()
        asked = clock.get_time() - r.pipeline.get_base_time()
        full, part = r.snapshot(5), r.snapshot(seconds)
        part = part[:4] + (full[5] - round(seconds * 1e9), full[5])
        part = (full[0], [x for x in full[1]], *part[2:])
        keys = [i for i, x in enumerate(full[0]) if x[1] and x[0] <= part[4]]
        audio = [i for i, x in enumerate(full[1]) if x[0] <= part[4]]
        part = (full[0][keys[-1]:], full[1][audio[-1]:], *part[2:])
        assert 0 <= full[5] - asked < 5e6, "does not end at the press"
        assert full[5] - full[0][-1][0] < 40e6, "the last pictures are missing"
        a, b, c = (os.path.join(d, n) for n in ("full.mp4", "part.mp4", "small.mp4"))
        r.write(full, a), r.write(part, b), r.write(part, c, SMALL)
        want = sum(1 for x in full[0] if x[0] >= part[4])
        (long, _), (short, times), (small, _) = pictures(a), pictures(b), pictures(c)
        lengths = [float(s["duration"]) for f in (b, c) for s in probe(f)]
        print(seconds, "s wanted ->", lengths, "pictures", want, len(short), len(small), "first at", times[0])
        assert all(abs(x - seconds) <= 0.025 for x in lengths), lengths
        assert short == long[-len(short):], "wrong pictures"
        assert 0 <= len(short) - want <= 1 and 0 <= len(small) - want <= 1, "wrong start"
        assert abs(times[0]) < 0.02


def run(r):
    r.start(SRC, fps=60, system_audio=True, encoder=os.environ.get("ENCODER"))
    time.sleep(9)
    print("buffered %.1f s, %.1f MB, %s" % (r.buffered(), r.memory() / 1e6, r.size()))
    assert 4.9 <= r.buffered() <= 5.0
    with tempfile.TemporaryDirectory() as d:
        for height, want in ((None, HEIGHT), (MIDDLE, MIDDLE), (SMALL, SMALL), (2160, HEIGHT)):
            t = time.time()
            streams = probe(r.save(os.path.join(d, f"{height}.mp4"), height))
            print(height, "-> %.1f s" % (time.time() - t), streams)
            v = streams[0]
            assert v["height"] == want
            assert abs(float(v["duration"]) - 5) <= 0.02, v["duration"]
            shown = len(pictures(os.path.join(d, f"{height}.mp4"))[0])
            assert 55 <= shown / float(v["duration"]) <= 61, f"wrong frame rate: {shown}"
            assert len(streams) == 2, "no sound"
            assert abs(float(v["duration"]) - float(streams[1]["duration"])) < 0.3
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", os.path.join(d, f"{height}.mp4"),
                            "-f", "null", "-"], check=True)
        exact(r, d)
        before = r.video.items[-1][0]
        time.sleep(0.5)
        assert r.video.items[-1][0] > before and r.buffered() >= 4.9, "recording stopped"
        assert not [f for f in os.listdir(d) if f.endswith(".part")]


main()
