"""Opens every tab without a screen: python3 tests/test_ui.py [folder for pictures]
Any message about the interface is an error. Uses its own settings, not those of the user."""
import os
import subprocess
import sys
import tempfile
import time

if "LM_TEST" not in os.environ:          # run in a clean environment and watch the messages
    with tempfile.TemporaryDirectory() as d:
        lang = os.environ.get("TEST_LANG", "tr_TR")
        env = dict(os.environ, LM_TEST=d, XDG_CONFIG_HOME=d, QT_QPA_PLATFORM="offscreen", LANGUAGE=lang[:2],
                   QT_QUICK_BACKEND="software", LC_ALL=lang + ".UTF-8")
        r = subprocess.run([sys.executable, *sys.argv], env=env, stderr=subprocess.PIPE, text=True, timeout=120)
    # Bar.qml may fail: without LayerShellQt the app takes BarPlain.qml
    bad = [x for x in r.stderr.splitlines() if "layershell" not in x
           and (".qml" in x or "Error" in x or "Traceback" in x or "  File" in x)]
    print("\n".join(bad))
    print("OK" if not bad and r.returncode == 0 else f"FAILED ({r.returncode})")
    sys.exit(bool(bad) or r.returncode)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import app as A, config, i18n, themes  # noqa: E402
from PySide6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

SRC = "videotestsrc is-live=true pattern=ball ! video/x-raw,format=NV12,width=1920,height=1080,framerate=30/1"
OUT = sys.argv[1] if len(sys.argv) > 1 else None


def start(self, sound=0):
    self.rec.start(SRC, 30, False, False)
    self._set_state("recording")


A.Backend.start = start
A.Backend.FIRST_CHECK = 3600 * 1000       # updates() asks by itself


class Keys:                              # instead of the hotkeys of the real desktop
    taken, log = 0x04000000 | 0x51, []   # Ctrl+Q

    def __init__(self):
        self.now = {}

    def key(self, action):
        return self.now.get(action, 0)

    def set(self, action, key):
        if key != self.taken:
            self.now[action] = key
        return key != self.taken

    def pause(self, action, on):
        self.log.append((action, on))

    def navigate(self, on):
        self.log.append(on)

    def close(self):
        pass


def start_keys(self):
    self.impl = Keys()
    self.bound.emit("toggle-bar", "Alt+Z")


A.Hotkey.start = start_keys
A.Hotkey.editable = True
A.App._notify = lambda self, title, text: print("message:", title, text)
code = [1]


def picture(window, name):
    image = window.grabWindow()
    assert not image.isNull()
    if OUT:
        image.save(os.path.join(OUT, name + ".png"))


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def looks(a, click):
    """Every background, an own picture, and what happens when its file is gone"""
    def stored():
        return sorted(f for f in os.listdir(config.DIR) if f.startswith("background-"))

    def corner():                         # bottom left: nothing but the background
        return a.main.grabWindow().pixelColor(5, a.main.height() - 5)

    a.main.setProperty("tab", 4)
    before = a.b.rec.buffered()
    for i, name in enumerate(themes.THEMES):
        assert "theme_" + name in i18n._read("en")
        click(24 + 72 + (a.main.width() - 48 - 32 - 56 + 8) / 7 * (i + 0.5), a.main.property("lookY") + 90)
        wait(700)
        assert a.b.theme == name == a.b.cfg["theme"], (a.b.theme, name)
        assert corner().name() == themes.THEMES[name][0], (name, corner().name())
        picture(a.main, "theme_" + name)
        a.toggle_bar()
        wait(600)
        picture(a.bar, "bar_" + name)
        a.toggle_bar()
    a.b.setTheme("nonsense")
    assert a.b.theme == "oled"
    a.b.setTheme("night")
    file = os.path.join(os.environ["LM_TEST"], "ı İ #1 %20.png")       # characters that addresses treat specially
    image = QImage(5000, 3000, QImage.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(file)
    a.b.setPicture(file)
    os.unlink(file)                       # the app has its own copy
    wait(1500)
    assert len(stored()) == 1 and QImage(os.path.join(config.DIR, stored()[0])).width() == themes.LARGEST
    half = corner().red()
    assert 90 < half < 130, half        # white, darkened by 60 %
    picture(a.main, "picture")
    a.b.setDim(500, True)
    wait(300)
    assert a.b.dim == 90 and corner().red() < half - 60, corner().red()
    bad = os.path.join(os.environ["LM_TEST"], "bad.png")
    with open(bad, "w") as f:
        f.write("no picture")
    now = a.b.picture
    a.b.setPicture(bad)
    assert a.b.picture == now and len(stored()) == 1, "a broken file replaces the background"
    os.unlink(os.path.join(config.DIR, stored()[0]))
    assert a.b.picture == ""              # deleted by hand: the colours are back
    a.b.setPicture("")
    a.b.setTheme("red")
    wait(300)
    assert a.b.cfg["picture"] == "" and corner().name() == "#121215" and not stored()
    assert a.b.state == "recording" and a.b.rec.buffered() > before, "the background clears the buffer"


def updates(a, click):
    """A new version: one message, the banner, the button; never the real GitHub"""
    said, opened, started = [], [], []
    a.b.notify.connect(lambda title, text: said.append(title))
    answer = ["v" + A.__version__]

    def newest():
        if answer[0] is None:
            raise OSError("offline")
        return answer[0]

    def check(by_hand=False):
        a.b.checkUpdate() if by_hand else a.b._check_regularly()
        wait(300)

    A.cli.newest = newest
    a.main.setProperty("tab", 5)
    check()
    assert a.b.newVersion == "" and a.b.updateState == "latest" and not said
    answer[0] = "v99.1"
    check()                               # asked just now
    assert a.b.newVersion == ""
    a.b.asked -= a.b.EVERY
    a.b.toggleUpdateCheck()
    check()                               # switched off
    assert a.b.newVersion == "" and not a.b.cfg["update_check"]
    a.b.toggleUpdateCheck()
    check()
    assert a.b.newVersion == "99.1" and said == [A.T["update_found"].replace("%1", "99.1")], said
    a.b.asked = None
    check()
    check(True)
    assert len(said) == 1, "told twice"
    answer[0] = None
    a.b.asked = None
    check()
    assert a.b.newVersion == "99.1" and a.b.updateState == "", "a failed check in the background is shown"
    check(True)
    assert a.b.updateState == "offline"
    A.QDesktopServices.openUrl = lambda url: opened.append(url.toString())
    a.b.openNews()
    assert opened == ["https://github.com/SAGOISTBEY/LastMinute/releases/tag/v99.1"], opened
    picture(a.main, "update_elsewhere")
    a.b.installUpdate()                   # a git clone or a package: not from here
    assert a.b.updateState != "updating"

    class Process:
        def __init__(self, args, **more):
            started.append(args)

        def wait(self):
            time.sleep(0.6)
            return 1
    A.cli.updatable, A.subprocess = lambda: True, type("S", (), {"Popen": Process})
    a.b.installUpdate()
    a.b.installUpdate()                   # pressed twice
    wait(200)
    assert len(started) == 1 and started[0][-1] == "--update" and a.b.updateState == "updating", started
    picture(a.main, "updating")
    banner = a.main.grabWindow()
    assert banner.pixelColor(400, 243).name() == "#121215", "the banner is higher than its frame"
    wait(800)
    assert a.b.updateState == "" and said[-1] == A.T["update_failed"], said
    a.b.cfg["version"] = "0.1"
    a.b.welcome()
    a.b.welcome()
    assert said[-1] == A.T["updated"].replace("%1", A.__version__) and len(said) == 3, said
    assert a.b.state == "recording"
    answer[0] = "v" + A.__version__
    check(True)
    assert a.b.newVersion == ""


def run(a, q):
    def click(x, y):
        for kind, held in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            q.sendEvent(a.main, QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.LeftButton, held, Qt.NoModifier))

    a.show_main()
    a.b.save()
    wait(1200)
    a.b.save()
    for _ in range(50):
        wait(200)
        if not a.b.isSaving:
            break
    clips = a.b.clips
    assert len(clips) == 2, clips
    step = (a.main.width() - 48) / 6
    for i, name in enumerate(("video", "sound", "clips", "keys", "general", "about")):
        click(24 + step * (i + 0.5), 142)
        wait(450)
        assert a.main.property("tab") == i, name
        picture(a.main, name)
    for height, want in ((720, "1280 × 720"), (0, "1920 × 1080")):
        a.b.set("height", height)
        assert a.b.clipSize == want, a.b.clipSize
    a.main.setProperty("tab", 1)
    wait(300)
    click(200, 268)                       # open the list of the speakers, choose "off"
    wait(200)
    picture(a.main, "list")
    click(200, 268 + 21 + 6 + 17)
    assert a.b.speaker == "off", a.b.speaker
    a.b.cfg.update(microphone=True, mic="gone")      # chosen, but not plugged in
    assert a.b.microphone == "gone" and a.b.microphones[-1]["label"] == A.T["unplugged"]
    assert a.b._sound(A.MIC) is False, "another microphone is used"
    a.b.devices = [], [("gone", "back again")]
    assert a.b._sound(A.MIC) == "gone" and len(a.b.microphones) == 3
    a.b.cfg.update(mic="")
    assert a.b._sound(A.MIC) is True
    a.b._on_failed("", A.MIC)
    assert a.b.state == "recording" and a.b.rec.running, "a lost microphone stops the recording"
    a.b.cfg.update(microphone=False)
    kept = a.b.rec.pipeline
    for on in (True, False):              # noise suppression: at once, the buffer stays
        a.b.toggleDenoise()
        assert a.b.denoise == a.b.cfg["denoise"] == a.b.rec.denoise == on and a.b.rec.pipeline is kept
    assert not a.b.strict
    a.b.set("strict", True)
    assert a.b.strict and a.b.state == "recording"
    wait(1200)                            # another device has cleared the buffer
    a.b.save()
    for _ in range(100):
        wait(100)
        if not a.b.isSaving:
            break
    assert len(a.b.clips) == 3, a.b.clips
    really, a.b.rec.slow = a.b.rec.slow, lambda: True
    assert A.T["slow"] in a.b.ready
    a.b.tick.emit()
    a.toggle_bar()
    wait(600)                             # without KWin on the bus, the app waits 400 ms for it
    assert a.bar.isVisible()
    picture(a.bar, "bar_slow")
    a.toggle_bar()
    a.b.rec.slow = really
    texts = {}
    for lang in A.LANGUAGES:              # every language, switched while running
        a.b.setLanguage(lang)
        a.main.setProperty("tab", 4)
        wait(300)
        picture(a.main, "language_" + lang)
        texts[lang] = a.b.ready
        assert set(A.T) == set(i18n._read("en")) == set(i18n._read(lang)), f"texts missing in {lang}"
        assert "%1" in A.T["ready"]
    print(texts)
    assert len(set(texts.values())) == len(texts)
    a.b.setLanguage("tr")
    def press(key, mods=Qt.NoModifier):
        q.sendEvent(a.main, QKeyEvent(QEvent.KeyPress, key, mods))
    a.main.setProperty("tab", 3)
    a.main.requestActivate()
    wait(400)
    width = a.main.width()
    change = lambda: click(width - 24 - 16 - 38 - 8 - 40, 184 + 35)  # noqa: E731
    change()
    wait(100)
    assert Keys.log[-1] == ("save-clip", True), Keys.log
    picture(a.main, "typing")
    press(Qt.Key_Control, Qt.ControlModifier)
    press(Qt.Key_K)                       # would block typing
    assert a.b.keyError == A.T["key_modifier"] and a.b.barKey == "Alt+Z"
    press(Qt.Key_Q, Qt.ControlModifier)   # taken
    assert "Ctrl+Q" in a.b.keyError and a.b.barKey == "Alt+Z"
    picture(a.main, "taken")
    press(Qt.Key_R, Qt.ControlModifier | Qt.ShiftModifier)
    assert a.b.barKey == "Ctrl+Shift+R" == a.b.cfg["key_bar"], a.b.barKey
    assert Keys.log[-1] == ("save-clip", False), Keys.log
    a.b.setKeys("save-clip", int(Qt.Key_F9), 0)
    assert a.b.saveKey == "F9" and not a.b.setKeys("save-clip", int(Qt.Key_R), 0x06000000)   # used by the bar
    wait(200)
    picture(a.main, "keys_set")
    a.b.clearKeys("save-clip")
    assert a.b.saveKey == "" == a.b.cfg["key_save"]
    a.toggle_bar()
    wait(600)
    assert Keys.log[-1] is True
    a.b.set("seconds", 60)
    for what, key, want in (("right", "seconds", 120), ("left", "seconds", 60), ("down", "height", 720),
                            ("down", "height", 720), ("up", "height", 1080), ("up", "height", 1080)):
        a._pressed("bar-" + what)
        assert a.b.cfg[key] == want, (what, a.b.cfg[key])
    picture(a.bar, "bar")
    a._pressed("bar-close")
    wait(100)
    assert not a.bar.isVisible() and Keys.log[-1] is False
    looks(a, click)
    updates(a, click)
    a.b.copyAbout()
    text = q.clipboard().text()
    assert A.__version__ in text
    print(text)
    code[0] = 0


qapp = QApplication([])
qapp.setQuitOnLastWindowClosed(False)
app = A.App(qapp, True)
app.b.cfg["folder"] = os.environ["LM_TEST"]


def go():
    try:
        run(app, qapp)
    finally:
        qapp.quit()


QTimer.singleShot(2500, go)
qapp.exec()
app.quit()
sys.exit(code[0])
