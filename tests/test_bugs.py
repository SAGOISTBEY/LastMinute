"""Regression tests for core bug fixes: python3 tests/test_bugs.py"""
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gi  # noqa: E402
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from lastminute import config as C  # noqa: E402
from lastminute import engine as E  # noqa: E402


class ConfigBugTests(unittest.TestCase):
    def test_sanitizes_invalid_ranges(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_file = os.path.join(d, "config.json")
            with open(cfg_file, "w") as f:
                f.write('{"fps": 0, "seconds": -5, "height": -10, "speaker_volume": 500, "mic_volume": -5, "dim": 0, "theme": 7}')
            with mock.patch.object(C, "DIR", d), mock.patch.object(C, "FILE", cfg_file):
                cfg = C.Config()
            self.assertEqual(cfg["fps"], 60)
            self.assertEqual(cfg["seconds"], 60)
            self.assertEqual(cfg["height"], 0)
            self.assertEqual(cfg["speaker_volume"], 200)
            self.assertEqual(cfg["mic_volume"], 0)
            self.assertEqual(cfg["dim"], 20)
            self.assertEqual(cfg["theme"], "red")

            with open(cfg_file, "w") as f:
                f.write('{"fps": -5, "seconds": 0, "folder": "   "}')
            with mock.patch.object(C, "DIR", d), mock.patch.object(C, "FILE", cfg_file):
                cfg2 = C.Config()
            self.assertEqual(cfg2["fps"], 60)
            self.assertEqual(cfg2["seconds"], 60)
            self.assertTrue(cfg2["folder"].strip())

    def test_save_creates_temp_file_with_0600_under_umask_022(self):
        old_umask = os.umask(0o022)
        try:
            with tempfile.TemporaryDirectory() as d:
                cfg_file = os.path.join(d, "config.json")
                seen_modes = []
                orig_chmod = os.chmod
                orig_replace = os.replace

                def spy_chmod(path, mode):
                    seen_modes.append(stat.S_IMODE(os.stat(path).st_mode))
                    return orig_chmod(path, mode)

                def spy_replace(src, dst):
                    seen_modes.append(stat.S_IMODE(os.stat(src).st_mode))
                    return orig_replace(src, dst)

                with mock.patch.object(C, "DIR", d), mock.patch.object(C, "FILE", cfg_file), \
                        mock.patch("os.chmod", side_effect=spy_chmod), \
                        mock.patch("os.replace", side_effect=spy_replace):
                    cfg = C.Config()
                    cfg["token"] = "secret-token"
                    cfg.save()
                self.assertTrue(seen_modes)
                self.assertEqual(set(seen_modes), {0o600})
                self.assertEqual(stat.S_IMODE(os.stat(cfg_file).st_mode), 0o600)
        finally:
            os.umask(old_umask)


class EngineBugTests(unittest.TestCase):
    def test_start_rejects_invalid_fps_and_stop_is_safe(self):
        rec = E.Recorder(seconds=5)
        with self.assertRaises(E.EngineError):
            rec.start("fakesrc", fps=0, system_audio=False)
        rec.stop()  # must not crash

        with self.assertRaises(E.EngineError):
            rec.start("fakesrc", fps=False, system_audio=False)
        with self.assertRaises(E.EngineError):
            rec._limit_rate(None, 0)

        # Simulate partial failure where pipeline is set but probe is still None.
        fake_pipe = mock.Mock()
        rec.pipeline = fake_pipe
        rec.probe = None
        rec.stop()
        fake_pipe.set_state.assert_called_once_with(Gst.State.NULL)
        self.assertIsNone(rec.pipeline)

    def test_audio_device_names_do_not_inject_into_pipeline(self):
        if not E.pick_audio() or not E.has("pulsesrc"):
            self.skipTest("audio encoder or pulsesrc not available")
        rec = E.Recorder(seconds=5)
        bad_spk = 'x" ! identity name=pwn ! fakesink'
        bad_mic = 'mic"bad'
        text = rec._audio_text(bad_spk, bad_mic)
        self.assertNotIn("pwn", text)
        self.assertNotIn(bad_mic, text)
        pipe = Gst.parse_launch(text)
        try:
            self.assertIsNone(pipe.get_by_name("pwn"))
            for kind, dev in rec._pending_devices.items():
                src = pipe.get_by_name(f"snd{kind}")
                self.assertIsNotNone(src)
                src.set_property("device", dev)
            self.assertEqual(pipe.get_by_name("snd0").get_property("device"), f"{bad_spk}.monitor")
            self.assertEqual(pipe.get_by_name("snd1").get_property("device"), bad_mic)
        finally:
            pipe.set_state(Gst.State.NULL)


class AppAndHotkeyBugTests(unittest.TestCase):
    def test_pick_screen_saves_and_only_starts_when_running(self):
        from lastminute import app as A

        class FakeCfg(dict):
            def __init__(self):
                super().__init__(screen="HDMI-1", token="old")
                self.saves = 0

            def save(self):
                self.saves += 1

        class FakeBackend:
            x11 = True
            state = "stopped"

            def __init__(self):
                self.cfg = FakeCfg()
                self.started = 0

            def start(self):
                self.started += 1

        b = FakeBackend()
        fake_screen = mock.Mock()
        fake_screen.name.return_value = "DP-1"
        with mock.patch.object(A.QGuiApplication, "screens", return_value=[fake_screen]), \
                mock.patch.object(A.QInputDialog, "getItem", return_value=("DP-1", True)):
            A.Backend.pickScreen(b)
            self.assertEqual(b.cfg["screen"], "DP-1")
            self.assertEqual(b.cfg["token"], "")
            self.assertEqual(b.cfg.saves, 1)
            self.assertEqual(b.started, 0)

            b.state = "recording"
            A.Backend.pickScreen(b)
            self.assertEqual(b.cfg.saves, 2)
            self.assertEqual(b.started, 1)

        # Wayland: the desktop's own dialog only appears when recording starts
        b = FakeBackend()
        b.x11 = False
        A.Backend.pickScreen(b)
        self.assertEqual((b.cfg["token"], b.cfg.saves, b.started), ("", 1, 1))

    def test_kde_guard_real_methods(self):
        from lastminute.hotkey import KdeKeys, NAV

        with tempfile.TemporaryDirectory() as d:
            stub = os.path.join(d, "gdbus")
            log_file = os.path.join(d, "gdbus.log")
            with open(stub, "w") as f:
                f.write('#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$GDBUS_LOG"\n')
            os.chmod(stub, 0o755)

            env_patch = {"PATH": f"{d}:{os.environ.get('PATH', '')}", "GDBUS_LOG": log_file}
            with mock.patch.dict(os.environ, env_patch):
                k = KdeKeys.__new__(KdeKeys)
                k.guard = None
                k._forget_navigation = lambda: None

                # Normal close: navigate(False) sends ok\n and skips gdbus cleanup.
                k._guard()
                self.assertIsNotNone(k.guard)
                k.navigate(False)
                self.assertIsNone(k.guard)
                self.assertFalse(os.path.exists(log_file))

                # Giving the keys back failed: the guard must do it.
                def fail():
                    raise GLib.Error("no answer")
                k._forget_navigation = fail
                k._guard()
                k.navigate(False)
                with open(log_file) as f:
                    self.assertEqual(f.read().count("unregister"), len(NAV))
                os.unlink(log_file)

                # Simulated crash: EOF without ok\n runs all NAV unregister calls.
                k._guard()
                proc = k.guard
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=2), 0)
                k.guard = None

            self.assertTrue(os.path.exists(log_file))
            with open(log_file) as f:
                lines = [ln for ln in f.read().splitlines() if "unregister" in ln]
            self.assertEqual(len(lines), len(NAV))
            for action in NAV:
                self.assertTrue(any(action in ln for ln in lines), f"missing unregister for {action}")

    def test_backend_set_rejects_invalid_numbers(self):
        from lastminute import app as A

        class FakeCfg(dict):
            def __init__(self):
                super().__init__(seconds=60, fps=60, height=0, strict=False)
                self.saves = 0

            def save(self):
                self.saves += 1

        b = mock.Mock()
        b.cfg = FakeCfg()
        b.state = "stopped"
        for key, bad in (("fps", 0), ("fps", -30), ("fps", True), ("fps", "abc"),
                         ("seconds", 0), ("seconds", -10), ("height", -1)):
            A.Backend.set(b, key, bad)
        self.assertEqual(b.cfg.saves, 0)
        self.assertEqual((b.cfg["fps"], b.cfg["seconds"], b.cfg["height"]), (60, 60, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
