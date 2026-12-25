"""Screen access through the XDG desktop portal (works on every Wayland desktop).
The user picks the screen once; the restore token avoids asking again."""
import os
import re
import sys

from gi.repository import Gio, GLib

from . import APP_ID

BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
SHORTCUTS = "org.freedesktop.portal.GlobalShortcuts"

_MODS = {
    "ctrl": "CTRL", "control": "CTRL",
    "alt": "ALT",
    "shift": "SHIFT",
    "meta": "LOGO", "super": "LOGO", "logo": "LOGO",
}
_KEYSYMS = {
    "return": "Return", "enter": "KP_Enter",      # Qt calls the one of the keypad Enter
    "esc": "Escape", "escape": "Escape",
    "tab": "Tab",
    "backspace": "BackSpace",
    "ins": "Insert", "insert": "Insert",
    "del": "Delete", "delete": "Delete",
    "home": "Home", "end": "End",
    "pgup": "Page_Up", "pageup": "Page_Up", "page_up": "Page_Up",
    "pgdown": "Page_Down", "pagedown": "Page_Down", "page_down": "Page_Down",
    "left": "Left", "right": "Right", "up": "Up", "down": "Down",
    "print": "Print", "pause": "Pause", "scrolllock": "Scroll_Lock",
    "menu": "Menu", "space": "space", "plus": "plus", "minus": "minus",
    "+": "plus", "-": "minus", ",": "comma", ".": "period", ";": "semicolon", ":": "colon",
    "/": "slash", "\\": "backslash", "'": "apostrophe", '"': "quotedbl", "`": "grave", "^": "asciicircum",
    "~": "asciitilde", "#": "numbersign", "*": "asterisk", "=": "equal", "<": "less", ">": "greater",
    "(": "parenleft", ")": "parenright", "[": "bracketleft", "]": "bracketright", "{": "braceleft",
    "}": "braceright", "!": "exclam", "?": "question", "@": "at", "$": "dollar", "%": "percent",
    "&": "ampersand", "|": "bar", "_": "underscore",
}


def _trigger(key):
    """"Meta+PgUp" -> "LOGO+Page_Up": modifiers and key names of the shortcuts specification"""
    if key == "+":
        mods, last = [], "+"
    elif key.endswith("++"):
        mods, last = [m for m in key[:-2].split("+") if m], "+"
    else:
        *mods, last = key.split("+")
    mapped_mods = [_MODS.get(m.lower(), m.upper()) for m in mods]
    low = last.lower()
    if low in _KEYSYMS:
        sym = _KEYSYMS[low]
    elif re.fullmatch(r"f([1-9]|[12][0-9]|3[0-5])", low):
        sym = low.upper()
    elif len(last) == 1 and not last.isascii():
        sym = f"U{ord(low):04X}"           # e.g. ü; xkb has no key with that name
    elif len(last) == 1:
        sym = low
    else:
        sym = last
    return "+".join(mapped_mods + [sym])


def available(interface):
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(BUS, PATH, "org.freedesktop.DBus.Properties", "Get",
                      GLib.Variant("(ss)", (interface, "version")), None, Gio.DBusCallFlags.NONE, 5000, None)
        return True
    except GLib.Error:
        return False


class Portal:
    """One portal session. Answers that arrive after close() are ignored."""
    interface = ""
    count = 0

    def __init__(self, on_failed):
        self.on_failed = on_failed
        self.bus, self.sender = None, ""
        self.session, self.subs, self.turn = None, [], 0

    def _connect(self):
        if self.bus is None:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self.sender = self.bus.get_unique_name()[1:].replace(".", "_")
        return self.bus

    def _call(self, method, build, done):
        """Calls a portal method; done(results) gets the answer of its Request."""
        bus = self._connect()
        Portal.count += 1
        token, turn = f"lastminute{os.getpid()}_{Portal.count}", self.turn
        sub = 0

        def drop_sub():
            if sub in self.subs:           # otherwise close() has done it
                self.subs.remove(sub)
                bus.signal_unsubscribe(sub)

        def response(_c, _s, _p, _i, _n, params):
            drop_sub()
            code, results = params.unpack()
            if turn != self.turn:
                return
            if code:
                self.close()
                self.on_failed(code == 1)
            else:
                done(results)

        sub = bus.signal_subscribe(BUS, "org.freedesktop.portal.Request", "Response",
                                   f"{PATH}/request/{self.sender}/{token}", None,
                                   Gio.DBusSignalFlags.NONE, response)
        self.subs.append(sub)

        def called(c, res):
            try:
                c.call_finish(res)
            except GLib.Error as e:
                drop_sub()
                print("portal:", e.message, file=sys.stderr)
                if turn == self.turn:
                    self.close()
                    self.on_failed(False)

        bus.call(BUS, PATH, self.interface, method, build(GLib.Variant("s", token)), None,
                 Gio.DBusCallFlags.NONE, -1, None, called)

    def _create(self, done):
        self._call("CreateSession", lambda t: GLib.Variant("(a{sv})", ({
            "handle_token": t, "session_handle_token": t},)), done)

    def _listen(self, interface, name, path, callback):
        bus = self._connect()
        self.subs.append(bus.signal_subscribe(BUS, interface, name, path, None,
                                              Gio.DBusSignalFlags.NONE, callback))

    def close(self):
        self.turn += 1
        if self.bus is not None:
            for sub in self.subs:
                self.bus.signal_unsubscribe(sub)
            if self.session:
                self.bus.call(BUS, self.session, "org.freedesktop.portal.Session", "Close", None, None,
                              Gio.DBusCallFlags.NONE, -1, None, None)
        self.subs = []
        self.session = None


class ScreenCast(Portal):
    """on_ready(fd, node_id, token), on_failed(cancelled), on_closed()"""
    interface = CAST

    def __init__(self, on_ready, on_failed, on_closed):
        super().__init__(on_failed)
        self.on_ready, self.on_closed, self.fd = on_ready, on_closed, -1

    def open(self, restore_token=""):
        self.close()
        self._create(lambda r: self._select(r["session_handle"], restore_token))

    def _select(self, session, restore_token):
        self.session = session
        self._listen("org.freedesktop.portal.Session", "Closed", session, lambda *a: self._closed())

        def build(t):
            opts = {"handle_token": t,
                    "types": GLib.Variant("u", 1),          # whole monitors
                    "cursor_mode": GLib.Variant("u", 2),    # cursor in the picture
                    "persist_mode": GLib.Variant("u", 2)}   # until revoked
            if restore_token:
                opts["restore_token"] = GLib.Variant("s", restore_token)
            return GLib.Variant("(oa{sv})", (session, opts))
        self._call("SelectSources", build, lambda r: self._start(session))

    def _start(self, session):
        def done(results):
            streams = results.get("streams")
            if not streams:
                return self.on_failed(False)
            try:
                res, fds = self.bus.call_with_unix_fd_list_sync(
                    BUS, PATH, CAST, "OpenPipeWireRemote", GLib.Variant("(oa{sv})", (session, {})),
                    GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, 10000, None, None)
                self.fd = fds.get(res.unpack()[0])
            except GLib.Error as e:
                print("portal:", e.message, file=sys.stderr)
                self.close()
                return self.on_failed(False)
            self.on_ready(self.fd, streams[0][0], results.get("restore_token", ""))
        self._call("Start", lambda t: GLib.Variant("(osa{sv})", (session, "", {"handle_token": t})), done)

    def _closed(self):
        self.session = None
        self.close()
        self.on_closed()

    def close(self):
        super().close()
        if self.fd >= 0:         # GStreamer works with its own copy
            os.close(self.fd)
            self.fd = -1


class Shortcuts(Portal):
    """Global hotkey for desktops like GNOME (48+) and Hyprland."""
    interface = SHORTCUTS

    def __init__(self, actions, pressed, on_bound):
        """actions: [(id, description, wanted key such as "Alt+Z")]"""
        def failed(_cancelled):
            for action, _, _ in actions:
                on_bound(action, "")
        super().__init__(failed)
        try:                     # tells the portal who we are; missing in old versions
            self._connect().call_sync(BUS, PATH, "org.freedesktop.host.portal.Registry", "Register",
                                      GLib.Variant("(sa{sv})", (APP_ID, {})), None, Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error:
            pass

        def entry(action, text, key):
            d = {"description": GLib.Variant("s", text)}
            if key:
                d["preferred_trigger"] = GLib.Variant("s", _trigger(key))
            return action, d

        def bind(results):
            self.session = session = results["session_handle"]

            def activated(*a):
                where, action = a[5].unpack()[:2]
                if where == session and action in [x[0] for x in actions]:
                    pressed(action)
            self._listen(SHORTCUTS, "Activated", PATH, activated)
            self._call("BindShortcuts", lambda t: GLib.Variant("(oa(sa{sv})sa{sv})", (
                session, [entry(*x) for x in actions], "", {"handle_token": t})), bound)

        def bound(results):
            found = {i: p.get("trigger_description", "") for i, p in results.get("shortcuts", [])}
            for action, _, _ in actions:
                on_bound(action, found.get(action, ""))
        self._create(bind)
