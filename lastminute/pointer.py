"""Finds the screen with the mouse pointer. Wayland hides the pointer from
applications, so KDE's window manager is asked with a tiny script."""
import os
import tempfile

from gi.repository import Gio, GLib
from PySide6.QtGui import QCursor, QGuiApplication

XML = """<node><interface name="lastminute.Pointer"><method name="Screen">
<arg type="s" direction="in"/></method></interface></node>"""
SCRIPT = """const s = workspace.screenAt(workspace.cursorPos) || workspace.activeScreen;
callDBus("%s", "/lastminute/pointer", "lastminute.Pointer", "Screen", s.name);"""
KWIN, SCRIPTING = "org.kde.KWin", "org.kde.kwin.Scripting"


class Pointer:
    def __init__(self, kde):
        self.callback, self.timeout, self.file = None, 0, None
        if not kde:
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
        if self.file is None:
            wayland = QGuiApplication.platformName() == "wayland"
            return callback(None if wayland else QGuiApplication.screenAt(QCursor.pos()))
        if self.callback:
            return
        self.callback = callback
        self.timeout = GLib.timeout_add(400, self._done, "")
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

    def _done(self, name):
        if self.callback:
            if name:
                GLib.source_remove(self.timeout)
            self._kwin("/Scripting", SCRIPTING, "unloadScript", GLib.Variant("(s)", (self.name,)))
            callback, self.callback = self.callback, None
            callback(next((s for s in QGuiApplication.screens() if s.name() == name), None))
        return False
