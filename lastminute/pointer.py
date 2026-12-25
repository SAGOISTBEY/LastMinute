"""Finds the screen with the mouse pointer. Wayland hides the pointer from
applications, so KDE (KWin), Hyprland (hyprctl), and Sway (swaymsg) are queried
when available; otherwise the compositor chooses the monitor."""
import json
import os
import subprocess
import tempfile

from gi.repository import Gio, GLib
from PySide6.QtGui import QCursor, QGuiApplication

XML = """<node><interface name="lastminute.Pointer"><method name="Screen">
<arg type="s" direction="in"/></method></interface></node>"""
SCRIPT = """const s = workspace.screenAt(workspace.cursorPos) || workspace.activeScreen;
callDBus("%s", "/lastminute/pointer", "lastminute.Pointer", "Screen", s.name);"""
KWIN, SCRIPTING = "org.kde.KWin", "org.kde.kwin.Scripting"


def _screen_by_name(name):
    if not name:
        return None
    return next((s for s in QGuiApplication.screens() if s.name() == name), None)


def _run_json(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=0.5, check=True).stdout
        return json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _hyprland_screen():
    monitors = _run_json(["hyprctl", "-j", "monitors"])
    if not isinstance(monitors, list) or not monitors:
        return None
    cursor = _run_json(["hyprctl", "-j", "cursorpos"])
    if isinstance(cursor, dict) and "x" in cursor and "y" in cursor:
        cx, cy = cursor["x"], cursor["y"]
        for m in monitors:
            if m.get("disabled"):
                continue
            x, y = m.get("x", 0), m.get("y", 0)
            scale = m.get("scale") or 1
            w = m.get("width", 0) / scale
            h = m.get("height", 0) / scale
            if m.get("transform", 0) % 2 == 1:
                w, h = h, w
            if x <= cx < x + w and y <= cy < y + h:
                found = _screen_by_name(m.get("name"))
                if found:
                    return found
    focused = next((m for m in monitors if m.get("focused") and not m.get("disabled")), None)
    return _screen_by_name(focused.get("name")) if focused else None


def _sway_screen():
    outputs = _run_json(["swaymsg", "-t", "get_outputs"])
    if not isinstance(outputs, list):
        return None
    focused = next((o for o in outputs if o.get("focused")), None)
    return _screen_by_name(focused.get("name")) if focused else None


def backend(names):
    """names: the parts of XDG_CURRENT_DESKTOP"""
    return next((b for d, b in (("KDE", "kwin"), ("HYPRLAND", "hyprland"), ("SWAY", "sway")) if d in names), "")


class Pointer:
    def __init__(self, backend):
        """backend: "kwin", "hyprland", "sway" or "" (the desktop decides)"""
        self.backend = backend
        self.callback, self.timeout, self.file = None, 0, None
        if self.backend != "kwin":
            return
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self.bus.register_object("/lastminute/pointer", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                                     self._answer, None, None)
            self.file = tempfile.NamedTemporaryFile("w", prefix="lastminute-", suffix=".js")
            self.file.write(SCRIPT % self.bus.get_unique_name())
            self.file.flush()
            self.name = f"lastminute-pointer-{os.getpid()}"
        except (GLib.Error, OSError):
            self.file = None

    def find(self, callback):
        """callback(QScreen or None); None = the desktop decides"""
        if self.backend == "hyprland":
            return callback(_hyprland_screen())
        if self.backend == "sway":
            return callback(_sway_screen())
        if self.file is None:
            wayland = QGuiApplication.platformName() == "wayland"
            return callback(None if wayland else QGuiApplication.screenAt(QCursor.pos()))
        if self.callback:
            return
        self.callback = callback
        self.timeout = GLib.timeout_add(400, self._done, "", True)
        self._kwin("/Scripting", SCRIPTING, "loadScript",
                   GLib.Variant("(ss)", (self.file.name, self.name)), self._loaded)

    def _kwin(self, path, interface, method, args, done=None):
        def finish(bus, res):
            try:
                result = bus.call_finish(res)
            except GLib.Error:
                return               # the timeout answers
            if done:
                done(result)
        self.bus.call(KWIN, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 1000, None, finish)

    def _loaded(self, result):
        self._kwin(f"/Scripting/Script{result.unpack()[0]}", "org.kde.kwin.Script", "run", None)

    def _answer(self, _bus, _sender, _path, _iface, _method, params, invocation):
        invocation.return_value(None)
        self._done(params.unpack()[0])

    def _done(self, name, timed_out=False):
        if self.callback:
            if self.timeout and not timed_out:
                GLib.source_remove(self.timeout)
            self.timeout = 0
            self._kwin("/Scripting", SCRIPTING, "unloadScript", GLib.Variant("(s)", (self.name,)))
            callback, self.callback = self.callback, None
            callback(next((s for s in QGuiApplication.screens() if s.name() == name), None))
        return False
