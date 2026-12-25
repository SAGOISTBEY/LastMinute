"""Global hotkeys. KDE: kglobalaccel, X11: key grabs, others: XDG portal.
Where none of them works, bind `lastminute --toggle` to a key.

While the bar is open, KDE and X11 also hand us the arrow keys, Enter and Escape.
That way the bar never needs the keyboard focus: many games minimize themselves
as soon as they lose it."""
import ctypes
import ctypes.util
import os
import subprocess
import sys
import threading

from gi.repository import Gio, GLib
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QKeySequence

from . import APP_ID, APP_NAME
from .portal import SHORTCUTS, Shortcuts, available

BAR, SAVE = "toggle-bar", "save-clip"
NAV = {"bar-left": Qt.Key_Left, "bar-right": Qt.Key_Right, "bar-up": Qt.Key_Up, "bar-down": Qt.Key_Down,
       "bar-save": Qt.Key_Return, "bar-save2": Qt.Key_Enter, "bar-close": Qt.Key_Escape}
SHIFT, CTRL, ALT, META, KEYPAD = 0x02000000, 0x04000000, 0x08000000, 0x10000000, 0x20000000
KEY = 0x01FFFFFF
MODIFIER_KEYS = {int(k) for k in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr,
                                  Qt.Key_Super_L, Qt.Key_Super_R, Qt.Key_CapsLock, Qt.Key_NumLock, 0)}
ALONE = {int(k) for k in (Qt.Key_Print, Qt.Key_Pause, Qt.Key_ScrollLock, Qt.Key_Insert)}


def desktop():
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")


def name(key):
    return QKeySequence(key).toString() if key else ""


def number(text):
    seq = QKeySequence(text)
    return seq[0].toCombined() if text and seq.count() else 0


def combine(key, modifiers):
    """One number for a pressed combination; None: only a modifier so far,
    0: would block normal typing."""
    if key in MODIFIER_KEYS:
        return None
    if key == int(Qt.Key_Backtab):
        key = int(Qt.Key_Tab)
    if 0x20 < key < 0x100 and not (0x41 <= key <= 0x5A or 0x30 <= key <= 0x39 or 0xC0 <= key):
        modifiers &= ~SHIFT               # Shift is already part of characters like ! and ?
    strong = modifiers & (CTRL | ALT | META)
    if not strong and not (int(Qt.Key_F1) <= key <= int(Qt.Key_F35) or key in ALONE):
        return 0
    return key | (modifiers & (SHIFT | CTRL | ALT | META))


class Hotkey(QObject):
    pressed = Signal(str)        # action
    bound = Signal(str, str)     # action, readable key ("" = none)

    def __init__(self, texts, x11, keys):
        """texts: {action: description}, keys: {action: "Alt+Z"} (KDE remembers its own)"""
        super().__init__()
        self.texts, self.x11, self.keys, self.impl = texts, x11, keys, None

    def start(self):
        if "KDE" in desktop():
            self.impl = KdeKeys(self.texts, self.pressed.emit, self.bound.emit)
        elif self.x11:
            self.impl = X11Keys(self.pressed.emit)
        if not self.x11 and not (self.impl and self.impl.ok) and available(SHORTCUTS):
            self.impl = Shortcuts([(a, t, self.keys[a]) for a, t in self.texts.items()],
                                  self.pressed.emit, self.bound.emit)
            return
        if "KDE" in desktop() and not self.impl.ok and self.x11:
            self.impl = X11Keys(self.pressed.emit)
        if self.impl is None or not self.impl.ok:
            self.impl = None
            for a in self.texts:
                self.bound.emit(a, "")
            return
        for a, key in self.keys.items():
            self.bound.emit(a, name(self.impl.first(a, number(key))))

    @property
    def editable(self):
        """Can the app choose the keys itself (and take some while the bar is open)?"""
        return isinstance(self.impl, (KdeKeys, X11Keys))

    def set(self, action, key):
        """key as a number, 0 = none. False: another program has it, the old key stays."""
        old = self.impl.key(action)
        if self.impl.set(action, key):
            self.bound.emit(action, name(key))
            return True
        self.impl.set(action, old)
        return False

    def suspend(self, on):
        """Lets our own keys through, so that they can be typed into the app."""
        for a in self.texts:
            self.impl.pause(a, on)

    def navigate(self, on):
        if self.editable:
            self.impl.navigate(on)

    def release(self):
        if self.impl:
            self.impl.close()
            self.impl = None


class KdeKeys:
    BUS, PATH, IFACE = "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel"
    PRESENT, OVERWRITE, DEFAULT = 2, 4, 8

    def __init__(self, texts, pressed, bound):
        self.texts, self.keys, self.ok, self.guard = texts, {}, False, None
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._forget_navigation()             # left over from a crash
            for a in texts:
                self._call("doRegister", self._id(a))
            path = self._call("getComponent", GLib.Variant("(s)", (APP_ID,))).unpack()[0]
            self.bus.signal_subscribe(self.BUS, "org.kde.kglobalaccel.Component", "globalShortcutPressed",
                                      path, None, Gio.DBusSignalFlags.NONE,
                                      lambda *a: pressed(a[5].unpack()[1]))

            def changed(*a):                      # in the system settings
                ids, keys = a[5].unpack()
                if ids[0] == APP_ID and ids[1] in texts:
                    self.keys[ids[1]] = next((k for k in keys if k), 0)
                    bound(ids[1], name(self.keys[ids[1]]))
            self.bus.signal_subscribe(self.BUS, self.IFACE, "yourShortcutGotChanged", self.PATH, None,
                                      Gio.DBusSignalFlags.NONE, changed)
            self.ok = True
        except GLib.Error as e:
            print("hotkey:", e.message, file=sys.stderr)

    def _id(self, action):
        text = self.texts.get(action, action)
        return GLib.Variant.new_tuple(GLib.Variant("as", [APP_ID, action, APP_NAME, text]))

    def _call(self, method, args):
        return self.bus.call_sync(self.BUS, self.PATH, self.IFACE, method, args, None,
                                  Gio.DBusCallFlags.NONE, 3000, None)

    def _put(self, action, key, flags):
        keys = self._call("setShortcut", GLib.Variant.new_tuple(
            self._id(action).get_child_value(0), GLib.Variant("ai", [key] if key else []),
            GLib.Variant("u", flags))).unpack()[0]
        return next((k for k in keys if k), 0)

    def first(self, action, default):
        """Takes the key that KDE remembers, otherwise the default."""
        if default and not self._free(default):
            default = 0
        self._put(action, default, self.DEFAULT)
        self.keys[action] = self._put(action, default, self.PRESENT)
        return self.keys[action]

    def key(self, action):
        return self.keys.get(action, 0)

    def _free(self, key):
        """KDE itself would accept a key twice, even Alt+F4."""
        owner = self._call("action", GLib.Variant("(i)", (key,))).unpack()[0]
        return owner[:1] == [APP_ID] or self._call(
            "isGlobalShortcutAvailable", GLib.Variant("(is)", (key, APP_ID))).unpack()[0]

    def set(self, action, key):
        try:
            if key and not self._free(key):
                return False
            got = self._put(action, key, self.PRESENT | self.OVERWRITE)
        except GLib.Error:
            return False
        if got == key:
            self.keys[action] = key
        return got == key

    def pause(self, action, on):
        try:
            if on:
                self._call("setInactive", self._id(action))
            else:
                self._put(action, self.key(action), self.PRESENT | self.OVERWRITE)
        except GLib.Error:
            pass

    def navigate(self, on):
        freed = False
        try:
            if on:
                self._guard()
                for a, key in NAV.items():
                    self._call("doRegister", self._id(a))
                    self._put(a, int(key) | (KEYPAD if key == Qt.Key_Enter else 0), self.PRESENT | self.OVERWRITE)
            else:
                self._forget_navigation()
                freed = True
        except GLib.Error as e:
            print("hotkey:", e.message, file=sys.stderr)
        if not on and self.guard:
            try:
                if freed:                 # otherwise the guard has to do it
                    self.guard.stdin.write(b"ok\n")
                    self.guard.stdin.flush()
            except OSError:
                pass
            try:
                self.guard.stdin.close()
            except OSError:
                pass
            try:
                self.guard.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass                      # it goes on without us
            self.guard = None

    def _forget_navigation(self):
        for a in NAV:
            self._call("unregister", GLib.Variant("(ss)", (APP_ID, a)))

    def _guard(self):
        """KDE keeps keys of programs that crashed. Enter and Escape must never get
        lost that way, so a small process waits for our end and gives them back."""
        if self.guard:
            return
        calls = "; ".join(f"gdbus call --session --dest {self.BUS} --object-path {self.PATH} "
                          f"--method {self.IFACE}.unregister {APP_ID} {a}" for a in NAV)
        self.guard = subprocess.Popen(
            ["sh", "-c", f'trap "" INT TERM HUP; read x && [ "$x" = ok ] && exit 0; {calls}'],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)

    def close(self):
        self.navigate(False)
        for a in self.texts:
            self.pause(a, True)


class XKeyEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("root", ctypes.c_ulong),
                ("subwindow", ctypes.c_ulong), ("time", ctypes.c_ulong), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("x_root", ctypes.c_int), ("y_root", ctypes.c_int), ("state", ctypes.c_uint),
                ("keycode", ctypes.c_uint), ("same_screen", ctypes.c_int), ("pad", ctypes.c_long * 24)]


class X11Keys:
    """XGrabKey on an own connection, read by a thread."""
    LOCK, NUM, KEY_PRESS, MAPPING_NOTIFY = 2, 16, 2, 34
    # where these keys are on a US keyboard, for layouts without Latin letters
    ROWS = ((10, "1234567890"), (24, "qwertyuiop"), (38, "asdfghjkl"), (52, "zxcvbnm"))
    MODS = {SHIFT: 1, CTRL: 4, ALT: 8, META: 64}
    SYMS = {Qt.Key_Escape: 0xFF1B, Qt.Key_Tab: 0xFF09, Qt.Key_Backspace: 0xFF08, Qt.Key_Return: 0xFF0D,
            Qt.Key_Enter: 0xFF8D, Qt.Key_Insert: 0xFF63, Qt.Key_Delete: 0xFFFF, Qt.Key_Pause: 0xFF13,
            Qt.Key_Print: 0xFF61, Qt.Key_Home: 0xFF50, Qt.Key_End: 0xFF57, Qt.Key_Left: 0xFF51,
            Qt.Key_Up: 0xFF52, Qt.Key_Right: 0xFF53, Qt.Key_Down: 0xFF54, Qt.Key_PageUp: 0xFF55,
            Qt.Key_PageDown: 0xFF56, Qt.Key_ScrollLock: 0xFF14, Qt.Key_Menu: 0xFF67}

    def __init__(self, pressed):
        self.ok, self.keys, self.grabs = False, {}, {}     # grabs: (code, mods) -> action
        found = ctypes.util.find_library("X11")
        if not found:
            return
        x = self.x = ctypes.CDLL(found)
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        for f in ("XDefaultRootWindow", "XPending", "XCloseDisplay"):
            getattr(x, f).argtypes = [ctypes.c_void_p]
        x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XkbKeycodeToKeysym.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int]
        x.XkbKeycodeToKeysym.restype = ctypes.c_ulong
        x.XRefreshKeyboardMapping.argtypes = [ctypes.c_void_p]
        x.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong,
                               ctypes.c_int, ctypes.c_int, ctypes.c_int]
        x.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong]
        x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = [ctypes.c_void_p], ctypes.c_void_p
        self.display = x.XOpenDisplay(None)
        if not self.display:
            return
        self.root = x.XDefaultRootWindow(self.display)
        self.lock = threading.RLock()
        self.ok, self.pressed, self.stop = True, pressed, threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _code(self, key):
        """(keycode, modifiers) or None"""
        mods = sum(m for bit, m in self.MODS.items() if key & bit)
        key &= KEY
        if int(Qt.Key_F1) <= key <= int(Qt.Key_F35):
            sym = 0xFFBE + key - int(Qt.Key_F1)
        elif 0x41 <= key <= 0x5A or 0xC0 <= key <= 0xDE and key != 0xD7:
            sym = key + 0x20
        elif key < 0x100:
            sym = key
        else:
            sym = {int(k): v for k, v in self.SYMS.items()}.get(key, 0)
        code = sym and self.x.XKeysymToKeycode(self.display, sym)
        if not code:
            places = {ord(c): first + i for first, row in self.ROWS for i, c in enumerate(row)}
            return (places[sym], mods) if sym in places else None
        # the layout with this character need not be the first or the active one
        if sym not in [self.x.XkbKeycodeToKeysym(self.display, code, group, 0) for group in range(4)]:
            mods |= 1                              # this character needs Shift
        return code, mods

    def _grab(self, action, key):
        with self.lock:
            target = self._code(key)
            if target is None or target in self.grabs:
                return False
            # another program may own the key: X reports that through the error handler
            errors = []
            catch = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(
                lambda d, e: errors.append(1) or 0)
            self.x.XSync(self.display, 0)
            old = self.x.XSetErrorHandler(ctypes.cast(catch, ctypes.c_void_p))
            for extra in (0, self.LOCK, self.NUM, self.LOCK | self.NUM):
                self.x.XGrabKey(self.display, target[0], target[1] | extra, self.root, 0, 1, 1)
            self.x.XSync(self.display, 0)
            self.x.XSetErrorHandler(old)
            self.grabs[target] = action
        if errors:
            self._ungrab(action)
        return not errors

    def _ungrab(self, action):
        with self.lock:
            for code, mods in [t for t, a in self.grabs.items() if a == action]:
                for extra in (0, self.LOCK, self.NUM, self.LOCK | self.NUM):
                    self.x.XUngrabKey(self.display, code, mods | extra, self.root)
                del self.grabs[code, mods]
            self.x.XSync(self.display, 0)

    def _new_layout(self):
        """The characters have moved to other keys."""
        with self.lock:
            # X also says so when another keyboard is used. Keys that stay where they are
            # must not be let go, a press at that moment would be lost.
            taken = {a: self.key(a) or int(NAV.get(a, 0)) for a in self.grabs.values()}
            taken = {a: key for a, key in taken.items() if self.grabs.get(self._code(key)) != a}
            for a in taken:
                self._ungrab(a)
            for a, key in taken.items():
                if not self._grab(a, key):
                    print(f"hotkey: {name(key)} does not work with this keyboard layout", file=sys.stderr)

    def first(self, action, key):
        if not self.set(action, key):
            print(f"hotkey: {name(key)} is used by another program", file=sys.stderr)
        return self.key(action)

    def key(self, action):
        return self.keys.get(action, 0)

    def set(self, action, key):
        self._ungrab(action)
        self.keys[action] = 0
        if key and not self._grab(action, key):
            return False
        self.keys[action] = key
        return True

    def pause(self, action, on):
        self._ungrab(action)
        if not on and self.key(action):
            self._grab(action, self.key(action))

    def navigate(self, on):
        for a, key in NAV.items():
            self._ungrab(a)
            if on:
                self._grab(a, int(key))

    def _loop(self):
        event = XKeyEvent()
        while not self.stop.wait(0.03):
            actions, moved = [], False
            with self.lock:
                while self.x.XPending(self.display):
                    self.x.XNextEvent(self.display, ctypes.byref(event))
                    if event.type == self.KEY_PRESS:
                        actions.append(self.grabs.get((event.keycode, event.state & (1 | 4 | 8 | 64))))
                    elif event.type == self.MAPPING_NOTIFY:
                        self.x.XRefreshKeyboardMapping(ctypes.byref(event))
                        moved = True
                if moved:
                    self._new_layout()
            for a in filter(None, actions):
                self.pressed(a)
        self.x.XCloseDisplay(self.display)

    def close(self):
        self.stop.set()
        self.thread.join(1)
