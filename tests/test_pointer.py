"""Finding the screen on Hyprland and Sway, choosing the hotkeys: python3 tests/test_pointer.py"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import pointer as P  # noqa: E402


class PointerTests(unittest.TestCase):
    def test_backend(self):
        for names, want in ((["KDE"], "kwin"), (["HYPRLAND"], "hyprland"), (["SWAY", "WLROOTS"], "sway"),
                            (["UBUNTU", "GNOME"], ""), ([""], "")):
            self.assertEqual(P.backend(names), want)

    def test_hyprland_pointer_cursor_and_fallback(self):
        s1, s2 = mock.Mock(), mock.Mock()
        s1.name.return_value = "DP-1"
        s2.name.return_value = "HDMI-A-1"
        monitors = [
            {"name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1, "focused": True},
            {"name": "HDMI-A-1", "x": 1920, "y": 0, "width": 2560, "height": 1440, "scale": 1, "focused": False},
        ]

        def fake_run_cursor(cmd, **_kw):
            payload = monitors if "monitors" in cmd else {"x": 2100, "y": 300}
            return mock.Mock(stdout=json.dumps(payload))

        with mock.patch.object(P.QGuiApplication, "screens", return_value=[s1, s2]), \
                mock.patch("subprocess.run", side_effect=fake_run_cursor):
            got = []
            P.Pointer("hyprland").find(got.append)
            self.assertIs(got[0], s2)

        def fake_run_no_cursor(cmd, **_kw):
            if "monitors" in cmd:
                return mock.Mock(stdout=json.dumps(monitors))
            raise FileNotFoundError("no cursorpos")

        with mock.patch.object(P.QGuiApplication, "screens", return_value=[s1, s2]), \
                mock.patch("subprocess.run", side_effect=fake_run_no_cursor):
            got = []
            P.Pointer("hyprland").find(got.append)
            self.assertIs(got[0], s1)

        with mock.patch("subprocess.run", side_effect=FileNotFoundError("hyprctl")):
            got = []
            P.Pointer("hyprland").find(got.append)
            self.assertIsNone(got[0])

    def test_hyprland_rotated_and_disabled_monitors(self):
        s_rot, s_dis, s_ok = mock.Mock(), mock.Mock(), mock.Mock()
        s_rot.name.return_value = "DP-1"
        s_dis.name.return_value = "DP-2"
        s_ok.name.return_value = "HDMI-A-1"
        monitors = [
            # Disabled monitor overlaps cursor and claims focus; must be skipped.
            {"name": "DP-2", "x": 0, "y": 0, "width": 3840, "height": 2160, "scale": 1,
             "transform": 0, "disabled": True, "focused": True},
            # Portrait-rotated 1920x1080 -> logical 1080x1920.
            {"name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1,
             "transform": 1, "disabled": False, "focused": False},
            {"name": "HDMI-A-1", "x": 1080, "y": 0, "width": 1920, "height": 1080, "scale": 1,
             "transform": 0, "disabled": False, "focused": False},
        ]

        def fake_rotated(cmd, **_kw):
            payload = monitors if "monitors" in cmd else {"x": 500, "y": 1500}
            return mock.Mock(stdout=json.dumps(payload))

        with mock.patch.object(P.QGuiApplication, "screens", return_value=[s_rot, s_dis, s_ok]), \
                mock.patch("subprocess.run", side_effect=fake_rotated):
            got = []
            P.Pointer("hyprland").find(got.append)
            self.assertIs(got[0], s_rot)

        def fake_no_cursor(cmd, **_kw):
            if "monitors" in cmd:
                return mock.Mock(stdout=json.dumps(monitors))
            raise FileNotFoundError("no cursorpos")

        with mock.patch.object(P.QGuiApplication, "screens", return_value=[s_rot, s_dis, s_ok]), \
                mock.patch("subprocess.run", side_effect=fake_no_cursor):
            got = []
            P.Pointer("hyprland").find(got.append)
            self.assertIsNone(got[0])

    def test_pointer_done_empty_name_clears_timeout(self):
        p = P.Pointer("")
        p.callback = mock.Mock()
        p.timeout = 123
        p.name = "test"
        p._kwin = mock.Mock()
        with mock.patch.object(P.GLib, "source_remove") as remove, \
                mock.patch.object(P.QGuiApplication, "screens", return_value=[]):
            p._done("")
        remove.assert_called_once_with(123)
        self.assertEqual(p.timeout, 0)

    def test_sway_pointer_focused_output(self):
        s1, s2 = mock.Mock(), mock.Mock()
        s1.name.return_value = "eDP-1"
        s2.name.return_value = "DP-2"
        outputs = [{"name": "eDP-1", "focused": False}, {"name": "DP-2", "focused": True}]
        with mock.patch.object(P.QGuiApplication, "screens", return_value=[s1, s2]), \
                mock.patch("subprocess.run", return_value=mock.Mock(stdout=json.dumps(outputs))):
            got = []
            P.Pointer("sway").find(got.append)
            self.assertIs(got[0], s2)

        with mock.patch("subprocess.run", side_effect=FileNotFoundError("swaymsg")):
            got = []
            P.Pointer("sway").find(got.append)
            self.assertIsNone(got[0])

    def test_hotkey_fallback(self):
        """Without KDE's own hotkeys the portal is asked; on X11 the keys are grabbed."""
        from lastminute import hotkey as H
        for x11, want in ((False, "Shortcuts"), (True, "X11Keys")):
            with mock.patch.object(H, "desktop", return_value=["KDE"]), \
                    mock.patch.object(H, "KdeKeys", return_value=mock.Mock(ok=False)), \
                    mock.patch.object(H, "available", return_value=True), \
                    mock.patch.object(H, "Shortcuts"), mock.patch.object(H, "X11Keys"):
                keys = H.Hotkey({"toggle-bar": "Open"}, x11, {"toggle-bar": ""})
                keys.bound.connect(lambda *_: None)
                getattr(H, want).return_value.first.return_value = 0
                keys.start()
                self.assertIs(keys.impl, getattr(H, want).return_value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
