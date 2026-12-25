"""Advanced unit and integration tests for lastminute/mp4.py: python3 tests/test_mp4.py"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import mp4  # noqa: E402


def _box(kind, body):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def _make_moov_with_elst(elst_entries=2, wide=False, mvhd_scale=1000, mdhd_scale=90000, handler=b"vide"):
    mvhd = struct.pack(">BBBBIII", 0, 0, 0, 0, 0, 0, mvhd_scale) + struct.pack(">I", 5000)
    tkhd = struct.pack(">BBBBIIIIII", 0, 0, 0, 0, 0, 0, 1, 0, 5000, 0)
    mdhd = struct.pack(">BBBBIII", 0, 0, 0, 0, 0, 0, mdhd_scale) + struct.pack(">I", 5000)
    hdlr = struct.pack(">BBBB4s4s", 0, 0, 0, 0, b"\x00\x00\x00\x00", handler) + b"\x00" * 12
    entry_fmt = ">QqI" if wide else ">IiI"
    entries = b"".join(struct.pack(entry_fmt, 1000 * (i + 1), 500 * i, 0x10000) for i in range(elst_entries))
    elst_body = struct.pack(">BBBBI", 1 if wide else 0, 0, 0, 0, elst_entries) + entries
    edts = _box(b"edts", _box(b"elst", elst_body))
    mdia = _box(b"mdia", _box(b"mdhd", mdhd) + _box(b"hdlr", hdlr))
    trak = _box(b"trak", _box(b"tkhd", tkhd) + edts + mdia)
    return _box(b"moov", _box(b"mvhd", mvhd) + trak)


class Mp4ParserTests(unittest.TestCase):
    def test_boxes_standard_extended_eof_and_damaged(self):
        b1 = _box(b"ftyp", b"isom")
        ext_body = b"hello-64"
        b2 = struct.pack(">I4sQ", 1, b"uuid", 16 + len(ext_body)) + ext_body
        b3 = struct.pack(">I4s", 0, b"mdat") + b"\x01\x02\x03"
        data = b1 + b2 + b3
        parsed = list(mp4._boxes(data, 0, len(data)))
        self.assertEqual([x[0] for x in parsed], [b"ftyp", b"uuid", b"mdat"])
        self.assertEqual(data[parsed[1][2]:parsed[1][3]], ext_body)
        self.assertEqual(data[parsed[2][2]:parsed[2][3]], b"\x01\x02\x03")

        # Damaged box where size < header length
        bad = struct.pack(">I4s", 4, b"free")
        with self.assertRaisesRegex(ValueError, "damaged MP4 file"):
            list(mp4._boxes(bad, 0, len(bad)))

        # Extended 64-bit box header truncated before 16 bytes
        trunc_ext = struct.pack(">I4s", 1, b"uuid") + b"\x00\x00"
        with self.assertRaisesRegex(ValueError, "damaged MP4 file"):
            list(mp4._boxes(trunc_ext, 0, len(trunc_ext)))

        # Box size overflowing buffer end
        overflow = struct.pack(">I4s", 64, b"free") + b"\x00" * 8
        with self.assertRaisesRegex(ValueError, "damaged MP4 file"):
            list(mp4._boxes(overflow, 0, len(overflow)))

    def test_find_nested_box(self):
        moov = _make_moov_with_elst(elst_entries=1)
        top = next(mp4._boxes(moov, 0, len(moov)))
        elst = mp4._find(moov, top, b"trak", b"edts", b"elst")
        self.assertIsNotNone(elst)
        self.assertEqual(elst[0], b"elst")
        self.assertIsNone(mp4._find(moov, top, b"trak", b"nope"))


class Mp4TrimTests(unittest.TestCase):
    def test_trim_error_paths(self):
        with tempfile.TemporaryDirectory() as d:
            no_moov = os.path.join(d, "nomoov.mp4")
            with open(no_moov, "wb") as f:
                f.write(_box(b"ftyp", b"isom") + _box(b"mdat", b"abcd"))
            with self.assertRaisesRegex(ValueError, "MP4 file without index"):
                mp4.trim(no_moov, {b"vide": 0.5}, 1.0)

            damaged = os.path.join(d, "damaged.mp4")
            with open(damaged, "wb") as f:
                f.write(struct.pack(">I4s", 4, b"ftyp") + b"12345678")
            with self.assertRaisesRegex(ValueError, "damaged MP4 file"):
                mp4.trim(damaged, {b"vide": 0.5}, 1.0)

            # moov without elst
            mvhd = struct.pack(">BBBBIII", 0, 0, 0, 0, 0, 0, 1000) + struct.pack(">I", 3000)
            tkhd = struct.pack(">BBBBIIIIII", 0, 0, 0, 0, 0, 0, 1, 0, 3000, 0)
            mdhd = struct.pack(">BBBBIII", 0, 0, 0, 0, 0, 0, 90000) + struct.pack(">I", 3000)
            hdlr = struct.pack(">BBBB4s4s", 0, 0, 0, 0, b"\x00\x00\x00\x00", b"vide") + b"\x00" * 12
            moov_no_elst = _box(b"moov", _box(b"mvhd", mvhd) + _box(
                b"trak", _box(b"tkhd", tkhd) + _box(b"mdia", _box(b"mdhd", mdhd) + _box(b"hdlr", hdlr))))
            no_elst = os.path.join(d, "noelst.mp4")
            with open(no_elst, "wb") as f:
                f.write(moov_no_elst)
            with self.assertRaisesRegex(ValueError, "MP4 file without edit list"):
                mp4.trim(no_elst, {b"vide": 0.5}, 1.0)

    def test_trim_shrinks_multi_entry_elst_with_free_box(self):
        data = bytearray(_make_moov_with_elst(elst_entries=2, wide=False))
        mp4._trim(data, {b"vide": 0.75}, 1.5)
        top = next(mp4._boxes(data, 0, len(data)))
        edts = mp4._find(data, top, b"trak", b"edts")
        children = list(mp4._boxes(data, edts[2], edts[3]))
        self.assertEqual([c[0] for c in children], [b"elst", b"free"])
        elst = children[0]
        count = struct.unpack_from(">I", data, elst[2] + 4)[0]
        self.assertEqual(count, 1)
        seg_dur, media_time, rate = struct.unpack_from(">IiI", data, elst[2] + 8)
        self.assertEqual(seg_dur, 1500)
        self.assertEqual(media_time, round(0.75 * 90000))
        self.assertEqual(rate, 0x10000)

    def test_trim_real_gstreamer_mp4(self):
        if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg/ffprobe not installed")
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
        except Exception:
            self.skipTest("PyGObject/GStreamer not available")
        from lastminute.engine import pick_audio, pick_encoder
        try:
            _, enc, raw, conv = pick_encoder()
        except Exception:
            self.skipTest("no working H.264 encoder")
        audio = pick_audio()
        if not audio:
            self.skipTest("no audio encoder")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "clip.mp4")
            pipe_text = (
                "videotestsrc num-buffers=90 ! video/x-raw,format=NV12,width=320,height=240,framerate=30/1 "
                f"! {conv} ! {raw} ! {enc} ! h264parse ! queue ! mux. "
                "audiotestsrc num-buffers=150 ! audioconvert ! audio/x-raw,rate=48000,channels=2 "
                f"! {audio[0]} ! {audio[1]} ! queue ! mux. "
                f"mp4mux name=mux faststart=true ! filesink location=\"{out}\""
            )
            pipe = Gst.parse_launch(pipe_text)
            try:
                pipe.set_state(Gst.State.PLAYING)
                msg = pipe.get_bus().timed_pop_filtered(15 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
                self.assertIsNotNone(msg)
                self.assertEqual(msg.type, Gst.MessageType.EOS)
            finally:
                pipe.set_state(Gst.State.NULL)
            mp4.trim(out, {b"vide": 0.7, b"soun": 0.7}, 1.5)
            probe = json.loads(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", out],
                capture_output=True, text=True, check=True).stdout)["streams"]
            self.assertEqual(len(probe), 2)
            for s in probe:
                self.assertAlmostEqual(float(s["duration"]), 1.5, delta=0.05)
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", out, "-f", "null", "-"], check=True)

    def test_trim_preserves_late_audio_empty_edit(self):
        if not shutil.which("ffprobe"):
            self.skipTest("ffprobe not installed")
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
        except Exception:
            self.skipTest("PyGObject/GStreamer not available")
        from lastminute.engine import pick_audio, pick_encoder
        try:
            _, enc, raw, conv = pick_encoder()
        except Exception:
            self.skipTest("no working H.264 encoder")
        audio = pick_audio()
        if not audio:
            self.skipTest("no audio encoder")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "late_audio.mp4")
            pipe_text = (
                "videotestsrc num-buffers=90 ! video/x-raw,format=NV12,width=320,height=240,framerate=30/1 "
                f"! {conv} ! {raw} ! {enc} ! h264parse ! queue ! mux. "
                "audiotestsrc num-buffers=100 ! audioconvert ! audio/x-raw,rate=48000,channels=2 "
                f"! {audio[0]} ! {audio[1]} ! identity name=delay ! queue ! mux. "
                f"mp4mux name=mux faststart=true ! filesink location=\"{out}\""
            )
            pipe = Gst.parse_launch(pipe_text)
            delay_el = pipe.get_by_name("delay")
            offset = 500_000_000

            def shift(_pad, info):
                buf = info.get_buffer()
                if buf.pts != Gst.CLOCK_TIME_NONE:
                    buf.pts += offset
                return Gst.PadProbeReturn.OK

            delay_el.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, shift)
            try:
                pipe.set_state(Gst.State.PLAYING)
                msg = pipe.get_bus().timed_pop_filtered(15 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
                self.assertIsNotNone(msg)
                self.assertEqual(msg.type, Gst.MessageType.EOS)
            finally:
                pipe.set_state(Gst.State.NULL)
            mp4.trim(out, {b"vide": 0.0, b"soun": -0.5}, 2.0)
            probe = json.loads(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,start_time,duration", "-of", "json", out],
                capture_output=True, text=True, check=True).stdout)["streams"]
            audio_stream = next(s for s in probe if s["codec_type"] == "audio")
            start = float(audio_stream["start_time"])
            self.assertGreaterEqual(start, 0.45)
            self.assertLessEqual(start, 0.55)


if __name__ == "__main__":
    unittest.main(verbosity=2)
