"""Unit tests for universal desktop detection, pointer backends, and hotkey fallback.
Run: python3 tests/test_desktops.py
"""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import desktop as D  # noqa: E402


class DesktopDetectionTests(unittest.TestCase):
    def test_kde_wayland_and_x11(self):
        w = D.detect({"XDG_CURRENT_DESKTOP": "KDE", "WAYLAND_DISPLAY": "wayland-0"})
        self.assertEqual((w.id, w.session, w.support_tier, w.layer_shell, w.hotkey_backend, w.pointer_backend),
                         ("kde", "wayland", "tested", True, "kglobalaccel", "kwin"))
        x = D.detect({"XDG_CURRENT_DESKTOP": "KDE", "DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"})
        self.assertEqual((x.id, x.session, x.support_tier, x.layer_shell, x.pointer_backend),
                         ("kde", "x11", "tested", False, "x11"))

    def test_gnome_wayland_and_x11(self):
        w = D.detect({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "WAYLAND_DISPLAY": "wayland-0"})
        self.assertEqual((w.id, w.support_tier, w.layer_shell, w.hotkey_backend),
                         ("gnome", "experimental", False, "portal"))
        x = D.detect({"XDG_CURRENT_DESKTOP": "GNOME", "DISPLAY": ":0"})
        self.assertEqual((x.id, x.support_tier, x.hotkey_backend, x.pointer_backend),
                         ("gnome", "tested", "x11", "x11"))

    def test_hyprland_sway_cosmic_wlroots(self):
        h = D.detect({"XDG_CURRENT_DESKTOP": "Hyprland", "WAYLAND_DISPLAY": "wayland-1"})
        self.assertEqual((h.id, h.support_tier, h.layer_shell, h.pointer_backend),
                         ("hyprland", "experimental", True, "hyprland"))
        h2 = D.detect({"HYPRLAND_INSTANCE_SIGNATURE": "abc"})
        self.assertEqual(h2.id, "hyprland")

        s = D.detect({"XDG_CURRENT_DESKTOP": "sway", "WAYLAND_DISPLAY": "wayland-1"})
        self.assertEqual((s.id, s.support_tier, s.layer_shell, s.hotkey_backend, s.pointer_backend),
                         ("sway", "experimental", True, "manual-bind", "sway"))

        c = D.detect({"XDG_CURRENT_DESKTOP": "COSMIC", "WAYLAND_DISPLAY": "wayland-1"})
        self.assertEqual((c.id, c.support_tier, c.layer_shell, c.pointer_backend),
                         ("cosmic", "experimental", True, "compositor"))

        n = D.detect({"XDG_CURRENT_DESKTOP": "niri", "WAYLAND_DISPLAY": "wayland-1"})
        self.assertEqual((n.id, n.name, n.layer_shell), ("wlroots", "Niri", True))

    def test_x11_desktops_and_unknowns(self):
        for de in ("XFCE", "X-Cinnamon", "MATE", "i3"):
            info = D.detect({"XDG_CURRENT_DESKTOP": de, "DISPLAY": ":0"})
            self.assertEqual((info.session, info.support_tier, info.hotkey_backend), ("x11", "tested", "x11"))

        uw = D.detect({"WAYLAND_DISPLAY": "wayland-0"})
        self.assertEqual((uw.id, uw.session, uw.support_tier), ("unknown", "wayland", "unknown"))

        ux = D.detect({"DISPLAY": ":0"})
        self.assertEqual((ux.id, ux.session, ux.support_tier), ("unknown", "x11", "tested"))

    def test_format_report_and_cli(self):
        info = D.detect({"XDG_CURRENT_DESKTOP": "Hyprland", "WAYLAND_DISPLAY": "wayland-1"})
        report = D.format_report(info)
        self.assertIn("Desktop environment: Hyprland (wayland)", report)
        self.assertIn("Support status:      experimental", report)
        env = dict(os.environ, XDG_CURRENT_DESKTOP="Hyprland", WAYLAND_DISPLAY="wayland-1")
        out = subprocess.run([sys.executable, "-m", "lastminute.desktop"],
                             capture_output=True, text=True, check=True, env=env).stdout
        self.assertIn("Hyprland", out)
        self.assertIn("Support status:", out)


class PointerAndHotkeyTests(unittest.TestCase):
    def test_hyprland_pointer_cursor_and_fallback(self):
        from lastminute import pointer as P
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

    def test_sway_pointer_focused_output(self):
        from lastminute import pointer as P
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

    def test_hotkey_universal_portal_fallbacks(self):
        from PySide6.QtCore import QCoreApplication
        from lastminute import hotkey as H
        _app = QCoreApplication.instance() or QCoreApplication([])

        # KDE Wayland where KdeKeys fails -> falls back to GlobalShortcuts portal
        fake_kde = mock.Mock(ok=False)
        fake_shortcuts = mock.Mock()
        hk = H.Hotkey({"toggle-bar": "Open"}, x11=False, keys={"toggle-bar": "Alt+Z"})
        with mock.patch.object(H, "desktop", return_value=["KDE"]), \
                mock.patch.object(H, "KdeKeys", return_value=fake_kde), \
                mock.patch.object(H, "available", return_value=True), \
                mock.patch.object(H, "Shortcuts", return_value=fake_shortcuts) as mock_sc:
            hk.start()
        mock_sc.assert_called_once()
        self.assertIs(hk.impl, fake_shortcuts)

        # GNOME / Hyprland / COSMIC Wayland -> GlobalShortcuts portal
        hk2 = H.Hotkey({"toggle-bar": "Open"}, x11=False, keys={"toggle-bar": "Alt+Z"})
        with mock.patch.object(H, "desktop", return_value=["HYPRLAND"]), \
                mock.patch.object(H, "available", return_value=True), \
                mock.patch.object(H, "Shortcuts", return_value=fake_shortcuts) as mock_sc2:
            hk2.start()
        mock_sc2.assert_called_once()
        self.assertIs(hk2.impl, fake_shortcuts)

        # Wayland without portal -> binds empty string cleanly
        bound = []
        hk3 = H.Hotkey({"toggle-bar": "Open"}, x11=False, keys={"toggle-bar": "Alt+Z"})
        hk3.bound.connect(lambda a, k: bound.append((a, k)))
        with mock.patch.object(H, "desktop", return_value=["SWAY"]), \
                mock.patch.object(H, "available", return_value=False):
            hk3.start()
        self.assertIsNone(hk3.impl)
        self.assertEqual(bound, [("toggle-bar", "")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
