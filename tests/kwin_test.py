"""A fullscreen game must stay as it is when the bar opens: python3 tests/kwin_test.py [source folder]
Starts an own, invisible KWin with real key presses. Nothing touches the running desktop.
Needs KDE Plasma 6 with Xwayland."""
import os
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.abspath(__file__)
ROLE = os.environ.get("LM_ROLE")
SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(HERE))
KEYS = {"alt": 56, "z": 44, "enter": 28, "esc": 1, "right": 106, "down": 108, "w": 17, "ctrl": 29, "f9": 67}


def game():
    """Like many games: minimizes itself when it loses the keyboard focus."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    class Game(QWidget):
        def changeEvent(self, e):
            if e.type() == QEvent.ActivationChange:
                print("focus" if self.isActiveWindow() else "LOST", flush=True)
                if not self.isActiveWindow():
                    self.showMinimized()

        def keyPressEvent(self, e):
            print("key", Qt.Key(e.key()).name, flush=True)

        def mousePressEvent(self, e):
            print("click", flush=True)
    app = QApplication([])
    w = Game()
    w.setWindowTitle("game")
    w.showFullScreen()
    app.exec()


def lastminute():
    sys.path.insert(0, SRC)
    from lastminute import app as A

    def start(self, sound=0):
        self.rec.start("videotestsrc is-live=true ! video/x-raw,format=NV12,width=1920,height=1080,framerate=30/1",
                       30, False, False)
        self._set_state("recording")
    A.Backend.start = start
    A.APP_ID = "lastminute-test"           # 0.1.0 would find the running app of the user
    A.App._notify = lambda self, title, text: print("message", text, flush=True)
    show = A.Backend.set

    def changed(self, key, value):
        show(self, key, value)
        print("set", key, self.cfg[key], flush=True)
    A.Backend.set = changed

    def choose(*_):                    # what the page with the hotkeys does
        from PySide6.QtCore import Qt
        b = backend[0]
        b.typeKeys(True)
        print("set", "taken", b.setKeys("toggle-bar", int(Qt.Key_F4), 0x08000000), flush=True)   # KWin: close
        print("set", "same", b.setKeys("toggle-bar", int(Qt.Key_Z), 0x08000000), flush=True)
        print("set", "bar", b.setKeys("toggle-bar", int(Qt.Key_W), 0x0C000000), b.keys, flush=True)
        b.typeKeys(False)
        print("set", "save", b.setKeys("save-clip", int(Qt.Key_F9), 0), flush=True)
    backend, init = [], A.Backend.__init__

    def remember(self):
        init(self)
        backend.append(self)
    A.Backend.__init__ = remember
    signal.signal(signal.SIGUSR1, choose)
    sys.argv = ["lastminute", "--hidden"]
    sys.exit(A.main())


class Input:
    """Minimal Wayland client for KWin's fake input protocol."""

    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
        self.send(1, 1, struct.pack("I", 2))          # get_registry
        self.send(1, 0, struct.pack("I", 3))          # sync
        data, name = b"", None
        while True:
            data += self.s.recv(65536)
            pos = 0
            while len(data) - pos >= 8:
                obj, op = struct.unpack_from("II", data, pos)
                size, op = op >> 16, op & 0xFFFF
                if len(data) - pos < size:
                    break
                if obj == 2 and op == 0:
                    n, length = struct.unpack_from("II", data, pos + 8)
                    if data[pos + 16:pos + 16 + length - 1] == b"org_kde_kwin_fake_input":
                        name = n
                if obj == 3:
                    assert name, "KWin offers no fake input"
                    self.send(2, 0, struct.pack("I", name) + self.text("org_kde_kwin_fake_input")
                              + struct.pack("II", 4, 4))
                    self.send(4, 0, self.text("test") + self.text("test"))
                    return
                pos += size
            data = data[pos:]

    @staticmethod
    def text(t):
        b = t.encode() + b"\0"
        return struct.pack("I", len(b)) + b + b"\0" * (-len(b) % 4)

    def send(self, obj, op, body):
        self.s.sendall(struct.pack("II", obj, (len(body) + 8) << 16 | op) + body)

    def press(self, *keys):
        for down, order in ((1, keys), (0, keys[::-1])):
            for k in order:
                self.send(4, 10, struct.pack("II", KEYS[k], down))
                time.sleep(0.04)
        time.sleep(0.7)

    def click(self, x, y):
        self.send(4, 9, struct.pack("ii", x * 256, y * 256))
        time.sleep(0.1)
        for down in (1, 0):
            self.send(4, 2, struct.pack("II", 0x110, down))
            time.sleep(0.04)
        time.sleep(0.7)


def session():
    tmp = os.environ["LM_TMP"]
    logs = {}

    def run(role, **env):
        logs[role] = os.path.join(tmp, role + ".log")
        return subprocess.Popen([sys.executable, HERE, SRC], env=dict(os.environ, LM_ROLE=role, **env),
                                stdout=open(logs[role], "w"), stderr=subprocess.STDOUT)

    def new(role, seen={}):
        lines = open(logs[role]).read().splitlines()
        old, seen[role] = seen.get(role, 0), len(lines)
        return [x for x in lines[old:] if x.split(" ")[0] in ("focus", "LOST", "key", "click", "set", "message", "Traceback")]
    app = run("lastminute", QT_QPA_PLATFORM="wayland")
    time.sleep(4)
    g = run("game", QT_QPA_PLATFORM="xcb")
    time.sleep(3)
    keys, failed = Input(), []
    assert app.poll() is None, open(logs["lastminute"]).read()
    new("game"), new("lastminute")

    def check(what, wanted_game, wanted_app):
        a, b = new("game"), new("lastminute")
        ok = a == wanted_game and len(b) == len(wanted_app) and all(x.startswith(y) for x, y in zip(b, wanted_app))
        print("ok    " if ok else "FAILED", what, "| game:", a, "| app:", b, flush=True)
        failed.extend([] if ok else [what])
    keys.press("w")
    check("the game gets keys", ["key Key_W"], [])
    keys.press("alt", "z")
    new("lastminute")
    lost = [x for x in new("game") if x in ("LOST", "focus")]
    print("FAILED the game lost the focus" if lost else "ok     the bar opens, the game keeps the focus", flush=True)
    if lost:
        failed.append("focus")
    keys.press("right")
    check("right: longer", [], ["set seconds 120"])
    keys.press("down")
    check("down: resolution", [], ["set height 720"])
    keys.press("w")
    check("other keys still reach the game", ["key Key_W"], [])
    keys.press("enter")
    time.sleep(2)
    check("Enter saves", [], ["message"])
    keys.press("enter")
    check("Enter belongs to the game again", ["key Key_Return"], [])
    keys.press("alt", "z")
    new("game")
    keys.press("esc")
    keys.press("esc")
    check("Escape closes once, then belongs to the game", ["key Key_Escape"], [])
    keys.press("alt", "z")
    new("game")
    keys.click(960, 60)
    lost = [x for x in new("game") if x != "key Key_Alt"]
    print("ok     a click on the bar" if not lost else f"FAILED a click on the bar: {lost}", flush=True)
    failed.extend(lost)
    new("lastminute")
    if app.poll() is None:
        keys.press("esc")
        app.send_signal(signal.SIGUSR1)
        time.sleep(1.5)
        new("game")
        check("own hotkeys", [], ["set taken False", "set same True", "set bar True", "set save True"])
        keys.press("f9")
        time.sleep(1.5)
        check("the save key saves without the bar", [], ["message"])
        keys.press("ctrl", "alt", "w")
        new("game")
        keys.press("down")
        check("the new key opens the bar", [], ["set height"])
        app.send_signal(signal.SIGKILL)               # a crash while the bar is open
        time.sleep(1.5)
        new("game")
        keys.press("enter")
        check("after a crash Enter still works", ["key Key_Return"], [])
    g.kill()
    app.kill()
    for x in open(logs["lastminute"]).read().splitlines():
        if failed or "Error" in x or ".qml" in x:
            print("app log:", x)
    print("FAILED" if failed else "OK", flush=True)
    open(os.path.join(tmp, "result"), "w").write("bad" if failed else "ok")


if ROLE:
    {"game": game, "lastminute": lastminute, "session": session}[ROLE]()
else:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        os.mkdir(d + "/run", 0o700)
        env = dict(os.environ, LM_ROLE="session", LM_TMP=d, XDG_RUNTIME_DIR=d + "/run", TMPDIR=d, XDG_CONFIG_HOME=d,
                   XDG_CACHE_HOME=d, XDG_DATA_HOME=d, XDG_CURRENT_DESKTOP="KDE", XDG_SESSION_TYPE="wayland", HOME=d,
                   KWIN_WAYLAND_NO_PERMISSION_CHECKS="1", QT_QUICK_BACKEND="software", PYTHONPATH=":".join(sys.path[1:]))
        for x in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "QT_QPA_PLATFORM", "DBUS_SESSION_BUS_ADDRESS"):
            env.pop(x, None)
        with open(d + "/kxkbrc", "w") as f:               # Z is somewhere else on a German keyboard
            f.write("[Layout]\nLayoutList=us\nUse=true\n")
        script = d + "/session.sh"
        with open(script, "w") as f:
            f.write(f"#!/bin/sh\nexec '{sys.executable}' '{HERE}' '{SRC}'\n")
        os.chmod(script, 0o700)
        subprocess.run(["timeout", "75", "dbus-run-session", "kwin_wayland", "--virtual", "--width", "1920", "--height", "1080",
                        "--xwayland", "--no-lockscreen", "--exit-with-session", script], env=env, stderr=open(d + "/kwin.log", "w"))
        subprocess.run(["fusermount3", "-u", "-z", d + "/run/doc"], stderr=subprocess.DEVNULL)   # document portal
        good = os.path.exists(d + "/result") and open(d + "/result").read() == "ok"
        if not os.path.exists(d + "/result"):
            print(open(d + "/kwin.log").read()[-2500:])
    sys.exit(not good)
