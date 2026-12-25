"""Global hotkey Alt+Z. KDE: kglobalaccel, X11: key grab, others: XDG portal.
Where none of them works, bind `lastminute --toggle` to a key."""
import ctypes
import ctypes.util
import os
import sys
import threading

from gi.repository import Gio, GLib
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QKeySequence

from . import APP_ID, APP_NAME
from .portal import SHORTCUTS, Shortcuts, available

ACTION = "toggle-bar"


def desktop():
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")


class Hotkey(QObject):
    pressed = Signal()
    bound = Signal(str)          # readable key, "" = none

    def __init__(self, text, x11):
        super().__init__()
        self.text, self.x11, self.impl = text, x11, None

    def start(self):
        self.impl = self._pick()
        if self.impl is None:
            self.bound.emit("")

    def _pick(self):
        if "KDE" in desktop():
            kde = KdeKey(self.text, self.pressed.emit)
            if kde.name:
                self.bound.emit(kde.name)
                return kde
        if self.x11:
            x = X11Key(self.pressed.emit)
            if x.ok:
                self.bound.emit("Alt+Z")
                return x
        elif "KDE" not in desktop() and available(SHORTCUTS):
            return Shortcuts(ACTION, self.text, self.pressed.emit, self.bound.emit)

    def release(self):
        if self.impl:
            self.impl.close()
            self.impl = None


class KdeKey:
    BUS, PATH, IFACE = "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel"
    ALT_Z = 0x08000000 | 0x5A          # Qt::ALT | Qt::Key_Z
    SET_PRESENT, IS_DEFAULT = 2, 8

    def __init__(self, text, pressed):
        self.action, self.name = [APP_ID, ACTION, APP_NAME, text], ""
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            act = GLib.Variant("as", self.action)
            self._call("doRegister", GLib.Variant.new_tuple(act))
            for flags in (self.IS_DEFAULT, self.SET_PRESENT):
                res = self._call("setShortcut", GLib.Variant.new_tuple(
                    act, GLib.Variant("ai", [self.ALT_Z]), GLib.Variant("u", flags)))
            path = self._call("getComponent", GLib.Variant("(s)", (APP_ID,))).unpack()[0]
            self.bus.signal_subscribe(self.BUS, "org.kde.kglobalaccel.Component", "globalShortcutPressed",
                                      path, None, Gio.DBusSignalFlags.NONE,
                                      lambda *a: a[5].unpack()[1] == ACTION and pressed())
            keys = [k for k in res.unpack()[0] if k]
            self.name = QKeySequence(keys[0]).toString() if keys else ""
        except GLib.Error as e:
            print("hotkey:", e.message, file=sys.stderr)

    def _call(self, method, args):
        return self.bus.call_sync(self.BUS, self.PATH, self.IFACE, method, args, None,
                                  Gio.DBusCallFlags.NONE, 3000, None)

    def close(self):
        try:
            self._call("setInactive", GLib.Variant.new_tuple(GLib.Variant("as", self.action)))
        except GLib.Error:
            pass


class X11Key:
    """XGrabKey on an own connection, read by a thread."""
    ALT, LOCK, NUM = 8, 2, 16
    KEY_PRESS = 2

    def __init__(self, pressed):
        self.ok = False
        name = ctypes.util.find_library("X11")
        if not name:
            return
        x = self.x = ctypes.CDLL(name)
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        for f in ("XDefaultRootWindow", "XPending", "XCloseDisplay"):
            getattr(x, f).argtypes = [ctypes.c_void_p]
        x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong,
                               ctypes.c_int, ctypes.c_int, ctypes.c_int]
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = [ctypes.c_void_p], ctypes.c_void_p
        self.display = x.XOpenDisplay(None)
        if not self.display:
            return
        # another program may own the key: X reports that through the error handler
        errors = []
        catch = handler(lambda d, e: errors.append(1) or 0)
        old = x.XSetErrorHandler(ctypes.cast(catch, ctypes.c_void_p))
        code, root = x.XKeysymToKeycode(self.display, 0x7A), x.XDefaultRootWindow(self.display)
        for extra in (0, self.LOCK, self.NUM, self.LOCK | self.NUM):
            x.XGrabKey(self.display, code, self.ALT | extra, root, 0, 1, 1)
        x.XSync(self.display, 0)
        x.XSetErrorHandler(old)
        if errors:
            print("hotkey: Alt+Z is used by another program", file=sys.stderr)
            x.XCloseDisplay(self.display)
            return
        self.ok, self.pressed, self.stop = True, pressed, threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        event = (ctypes.c_long * 24)()
        while not self.stop.wait(0.03):
            while self.x.XPending(self.display):
                self.x.XNextEvent(self.display, event)
                if ctypes.cast(event, ctypes.POINTER(ctypes.c_int))[0] == self.KEY_PRESS:
                    self.pressed()
        self.x.XCloseDisplay(self.display)

    def close(self):
        self.stop.set()
        self.thread.join(1)
