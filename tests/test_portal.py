"""Checks portal.py against a small fake portal, as GNOME or Hyprland would answer.
dbus-run-session python3 tests/test_portal.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gi  # noqa: E402
gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib  # noqa: E402
from lastminute import portal  # noqa: E402

XML = """<node>
<interface name="org.freedesktop.portal.GlobalShortcuts">
 <method name="CreateSession"><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="BindShortcuts"><arg type="o" direction="in"/><arg type="a(sa{sv})" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <signal name="Activated"><arg type="o"/><arg type="s"/><arg type="t"/><arg type="a{sv}"/></signal>
 <property name="version" type="u" access="read"/></interface>
<interface name="org.freedesktop.portal.ScreenCast">
 <method name="CreateSession"><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="SelectSources"><arg type="o" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="Start"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="OpenPipeWireRemote"><arg type="o" direction="in"/><arg type="a{sv}" direction="in"/><arg type="h" direction="out"/></method>
 <property name="version" type="u" access="read"/></interface></node>"""
SESSION = "/org/freedesktop/portal/desktop/session/x/y"
seen, deny = {}, False
server = Gio.DBusConnection.new_for_address_sync(
    os.environ["DBUS_SESSION_BUS_ADDRESS"],
    Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)


def method(conn, sender, path, iface, name, params, inv):
    args = params.unpack()
    seen[name] = args
    if name == "OpenPipeWireRemote":
        fds = Gio.UnixFDList.new()
        fds.append(os.open("/dev/null", os.O_RDONLY))
        return inv.return_value_with_unix_fd_list(GLib.Variant("(h)", (0,)), fds)
    opts = args[-1]
    request = f"{portal.PATH}/request/{sender[1:].replace('.', '_')}/{opts['handle_token']}"
    inv.return_value(GLib.Variant("(o)", (request,)))
    result = {"CreateSession": {"session_handle": GLib.Variant("s", SESSION)},
              "SelectSources": {},
              "Start": {"streams": GLib.Variant("a(ua{sv})", [(42, {})]), "restore_token": GLib.Variant("s", "tok2")},
              "BindShortcuts": {"shortcuts": GLib.Variant("a(sa{sv})", [
                  ("toggle-bar", {"trigger_description": GLib.Variant("s", "Alt+Z")})])}}[name]
    code = 1 if deny and name == "Start" else 0
    conn.emit_signal(sender, request, "org.freedesktop.portal.Request", "Response",
                     GLib.Variant("(ua{sv})", (code, {} if code else result)))


loop, ctx = GLib.MainLoop(), GLib.MainContext.default()
for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
    server.register_object(portal.PATH, i, method, lambda *a: GLib.Variant("u", 5), None)
server.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                 GLib.Variant("(su)", (portal.BUS, 0)), None, 0, -1, None)


def wait(cond):
    end = GLib.get_monotonic_time() + 5_000_000
    GLib.timeout_add(50, lambda: True)
    while not cond():
        assert GLib.get_monotonic_time() < end, "no answer"
        ctx.iteration(True)


# Lazy D-Bus connection: ScreenCast can be constructed without a session bus.
saved_addr = os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
try:
    lazy = portal.ScreenCast(lambda *a: None, lambda *a: None, lambda: None)
    assert lazy.bus is None
finally:
    if saved_addr is not None:
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = saved_addr

# (the availability check blocks, so it needs the fake portal in another thread: skipped here)
log = []
cast = portal.ScreenCast(lambda *a: log.append(("ready",) + a), lambda c: log.append(("failed", c)),
                         lambda: log.append(("closed",)))
cast._connect()
real = cast.bus.call_with_unix_fd_list_sync


def fd_call(*a):                 # answer in this thread, see above
    fds = Gio.UnixFDList.new()
    fds.append(os.open("/dev/null", os.O_RDONLY))
    return GLib.Variant("(h)", (0,)), fds


class Bus:
    def __getattr__(self, n):
        return fd_call if n == "call_with_unix_fd_list_sync" else getattr(orig, n)


orig, cast.bus = cast.bus, Bus()
cast.open("tok1")
wait(lambda: log)
assert log[0][0] == "ready" and log[0][2:] == (42, "tok2"), log
assert seen["SelectSources"][1]["restore_token"] == "tok1" and seen["SelectSources"][1]["persist_mode"] == 2
fd = log[0][1]
server.emit_signal(None, SESSION, "org.freedesktop.portal.Session", "Closed", None)
wait(lambda: len(log) == 2)
assert log[1] == ("closed",)
try:
    os.fstat(fd)
    raise AssertionError("fd still open")
except OSError:
    pass
deny = True
cast.open()
wait(lambda: len(log) == 3)
assert log[2] == ("failed", True), log
deny = False
cast.open(); cast.open()         # impatient user: only the second one counts
wait(lambda: len(log) == 4)
for _ in range(20):
    ctx.iteration(False)
assert [x[0] for x in log[3:]] == ["ready"], log
cast.close()

orig_call = Gio.DBusConnection.call_sync
press, bound = [], []
Gio.DBusConnection.call_sync = lambda *a: None      # Registry is optional
keys = portal.Shortcuts([("toggle-bar", "Open", "Alt+Z"), ("save-clip", "Save", "")],
                        press.append, lambda *a: bound.append(a))
Gio.DBusConnection.call_sync = orig_call
wait(lambda: bound)
assert bound == [("toggle-bar", "Alt+Z"), ("save-clip", "")]
assert "preferred_trigger" not in seen["BindShortcuts"][1][1][1]
assert seen["BindShortcuts"][1][0][1]["preferred_trigger"] == "ALT+z"
for raw, want in (
    ("Meta+Z", "LOGO+z"),
    ("Super+Shift+S", "LOGO+SHIFT+s"),
    ("Alt+F9", "ALT+F9"),
    ("Ctrl+Return", "CTRL+Return"),
    ("Ctrl+PageUp", "CTRL+Page_Up"),
    ("Ctrl++", "CTRL+plus"),
    ("Ctrl+Enter", "CTRL+KP_Enter"),
    ("Ctrl+,", "CTRL+comma"),
    ("Ctrl+Ü", "CTRL+U00FC"),
    ("Alt+1", "ALT+1"),
):
    got = portal._trigger(raw)
    assert got == want, f"{raw} -> {got!r}, expected {want!r}"
for name in ("other", "toggle-bar"):
    server.emit_signal(None, portal.PATH, portal.SHORTCUTS, "Activated",
                       GLib.Variant("(osta{sv})", (SESSION, name, 0, {})))
wait(lambda: press)
assert press == ["toggle-bar"]
print("OK")
