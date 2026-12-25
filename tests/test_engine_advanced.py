"""Advanced unit tests for Track and Recorder helpers: python3 tests/test_engine_advanced.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gi  # noqa: E402
gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

from lastminute import engine as E  # noqa: E402


def _make_sample(pts_ns, size, delta=False, caps_str="video/x-h264,width=1280,height=720"):
    buf = Gst.Buffer.new_allocate(None, size, None)
    buf.pts = pts_ns
    if delta:
        buf.set_flags(Gst.BufferFlags.DELTA_UNIT)
    seg = Gst.Segment.new()
    seg.init(Gst.Format.TIME)
    caps = Gst.Caps.from_string(caps_str)
    return Gst.Sample.new(buf, caps, seg, None)


class TrackTests(unittest.TestCase):
    def test_drops_initial_delta_frames_and_tracks_bytes(self):
        t = E.Track()
        t.add(_make_sample(0, 100, delta=True))
        self.assertEqual(len(t.items), 0)
        self.assertEqual(t.bytes, 0)

        t.add(_make_sample(1 * Gst.SECOND, 500, delta=False))
        t.add(_make_sample(2 * Gst.SECOND, 200, delta=True))
        self.assertEqual(len(t.items), 2)
        self.assertEqual(t.bytes, 700)

        t.pop()
        self.assertEqual(len(t.items), 1)
        self.assertEqual(t.bytes, 200)

    def test_caps_change_resets_buffer(self):
        t = E.Track()
        t.add(_make_sample(0, 400, delta=False, caps_str="video/x-h264,width=1280,height=720"))
        t.add(_make_sample(1 * Gst.SECOND, 100, delta=True, caps_str="video/x-h264,width=1280,height=720"))
        self.assertEqual(len(t.items), 2)

        # Resolution changes and first new packet is delta -> cleared and ignored
        t.add(_make_sample(2 * Gst.SECOND, 150, delta=True, caps_str="video/x-h264,width=1920,height=1080"))
        self.assertEqual(len(t.items), 0)
        self.assertEqual(t.bytes, 0)

        # Next keyframe starts the new buffer cleanly
        t.add(_make_sample(3 * Gst.SECOND, 600, delta=False, caps_str="video/x-h264,width=1920,height=1080"))
        self.assertEqual(len(t.items), 1)
        self.assertEqual(t.bytes, 600)


class RecorderHelperTests(unittest.TestCase):
    def test_trim_respects_time_window_and_syncs_audio(self):
        r = E.Recorder(seconds=2, max_bytes=10_000_000)
        # 5 GOPs, 1 second each
        for sec in range(5):
            r.video.add(_make_sample(sec * Gst.SECOND, 100, delta=False))
            r.video.add(_make_sample(sec * Gst.SECOND + 500_000_000, 50, delta=True))
            r.audio.add(_make_sample(sec * Gst.SECOND, 20, delta=False))
        r._trim()
        # limit = 4.5s - (2+1)s = 1.5s -> GOP at 0s dropped, GOP at 1s kept (next GOP at 2s > 1.5s)
        self.assertEqual(r.video.items[0][0], 1 * Gst.SECOND)
        self.assertGreaterEqual(r.audio.items[0][0], r.video.items[0][0])

    def test_trim_enforces_max_bytes_cap(self):
        r = E.Recorder(seconds=60, max_bytes=1000)
        for sec in range(5):
            r.video.add(_make_sample(sec * Gst.SECOND, 400, delta=False))
            r.audio.add(_make_sample(sec * Gst.SECOND, 10, delta=False))
        r._trim()
        self.assertLessEqual(r.video.bytes, 1000)
        self.assertGreaterEqual(len(r.video.items), 1)
        self.assertGreaterEqual(r.audio.items[0][0], r.video.items[0][0])

    def test_snapshot_when_empty_raises(self):
        r = E.Recorder(seconds=5)
        with self.assertRaisesRegex(E.EngineError, "Nothing recorded yet"):
            r.snapshot(2)

    def test_set_volume_updates_state(self):
        r = E.Recorder(seconds=5)
        r.set_volume(E.SPEAKER, 0.5)
        r.set_volume(E.MIC, 1.5)
        self.assertEqual(r.volumes, [0.5, 1.5])

    def test_element_filters_unknown_properties_and_missing_factory(self):
        self.assertEqual(E.element("definitely_missing_gst_element_xyz"), "")
        text = E.element("identity", silent="true", not_a_real_prop=123)
        self.assertIn("identity", text)
        self.assertIn("silent=true", text)
        self.assertNotIn("not-a-real-prop", text)

    def test_memory_limit_positive(self):
        limit = E.memory_limit()
        self.assertIsInstance(limit, int)
        self.assertGreater(limit, 0)

    def test_odd_source_dimensions_rounded_for_h264(self):
        import time
        r = E.Recorder(seconds=5)
        try:
            E.pick_encoder("x264enc")
        except E.EngineError:
            self.skipTest("x264enc not available")
        src = "videotestsrc is-live=true ! video/x-raw,format=BGRA,width=1707,height=960,framerate=30/1"
        r.start(src, fps=30, system_audio=False, microphone=False, encoder="x264enc")
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and len(r.video.items) < 5:
                time.sleep(0.05)
            self.assertGreaterEqual(len(r.video.items), 5)
            s = r.video.caps.get_structure(0)
            self.assertEqual(s.get_int("width")[1], 1706)
            self.assertEqual(s.get_int("height")[1], 960)
            if s.has_field("pixel-aspect-ratio"):
                self.assertEqual(s.get_fraction("pixel-aspect-ratio")[1:], (1, 1))
        finally:
            r.stop()

    def test_write_odd_height_rounds_to_even(self):
        import tempfile, time
        r = E.Recorder(seconds=5)
        try:
            E.pick_encoder("x264enc")
        except E.EngineError:
            self.skipTest("x264enc not available")
        src = "videotestsrc is-live=true ! video/x-raw,format=NV12,width=1280,height=720,framerate=30/1"
        r.start(src, fps=30, system_audio=False, microphone=False, encoder="x264enc")
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and r.buffered() < 1.5:
                time.sleep(0.05)
            snap = r.snapshot(1.0)
        finally:
            r.stop()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "odd.mp4")
            r.write(snap, out, height=541)
            self.assertTrue(os.path.exists(out))
            self.assertGreater(os.path.getsize(out), 0)

    def test_scaled_sizes(self):
        self.assertEqual(E.scaled(2560, 1600, 1080), (1728, 1080))
        self.assertEqual(E.scaled(1280, 720, 541), (960, 540))
        for keep in (None, 0, 720, 1080):
            self.assertEqual(E.scaled(1280, 720, keep), (1280, 720))

    def test_new_segment_does_not_stop_the_pictures(self):
        """The times may start again at 0; the running time goes on."""
        from gi.repository import Gst
        pipe = Gst.parse_launch("appsrc name=s format=time handle-segment-change=true caps=video/x-raw,format=GRAY8,"
                                "width=16,height=16,framerate=30/1 ! identity name=limit ! fakesink name=out sync=false")
        r = E.Recorder()
        r._limit_rate(pipe.get_by_name("limit").get_static_pad("src"), 30)
        src = pipe.get_by_name("s")
        pipe.set_state(Gst.State.PLAYING)
        try:
            for base in (0, 2):
                seg = Gst.Segment()
                seg.init(Gst.Format.TIME)
                seg.base = base * Gst.SECOND
                for i in range(60):
                    buf = Gst.Buffer.new_wrapped(bytes(256))
                    buf.pts = i * Gst.SECOND // 30
                    src.emit("push-sample", Gst.Sample.new(buf, src.get_property("caps"), seg, None))
            src.emit("end-of-stream")
            msg = pipe.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            self.assertEqual(msg.type, Gst.MessageType.EOS)
        finally:
            pipe.set_state(Gst.State.NULL)
        self.assertEqual(r.fed, 120)
        self.assertAlmostEqual(r.fed_pts / Gst.SECOND, 2 + 59 / 30, places=3)

    def test_pipewire_is_found_without_pactl(self):
        from unittest import mock
        def device(known):
            return mock.Mock(**{"get_properties.return_value.has_field.side_effect": lambda f: f in known})
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            for known, want in ((["node.name"], True), (["device.api"], False)):
                with mock.patch.object(E, "_devices", return_value=[device(known)]):
                    self.assertEqual(E._on_pipewire(), want)

    def test_scalers_deduplicated_and_no_double_vapostproc(self):
        try:
            ways = E.Recorder._scalers(1280, 720)
        except E.EngineError:
            self.skipTest("no H.264 decoder installed")
        self.assertEqual(len(ways), len(set(ways)))
        for w in ways:
            self.assertNotIn("vapostproc ! queue ! vapostproc", w)


if __name__ == "__main__":
    unittest.main(verbosity=2)
