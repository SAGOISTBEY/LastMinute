"""Opens every tab without a screen: python3 tests/test_ui.py [folder for pictures]
Any message about the interface is an error. Uses its own settings, not those of the user."""
import os
import subprocess
import sys
import tempfile

if "LM_TEST" not in os.environ:          # run in a clean environment and watch the messages
    with tempfile.TemporaryDirectory() as d:
        lang = os.environ.get("TEST_LANG", "tr_TR")
        env = dict(os.environ, LM_TEST=d, XDG_CONFIG_HOME=d, QT_QPA_PLATFORM="offscreen", LANGUAGE=lang[:2],
                   QT_QUICK_BACKEND="software", LC_ALL=lang + ".UTF-8")
        r = subprocess.run([sys.executable, *sys.argv], env=env, stderr=subprocess.PIPE, text=True, timeout=60)
    # Bar.qml may fail: without LayerShellQt the app takes BarPlain.qml
    bad = [x for x in r.stderr.splitlines() if "layershell" not in x
           and (".qml" in x or "Error" in x or "Traceback" in x or "  File" in x)]
    print("\n".join(bad))
    print("OK" if not bad and r.returncode == 0 else f"FAILED ({r.returncode})")
    sys.exit(bool(bad) or r.returncode)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lastminute import app as A, i18n  # noqa: E402
from PySide6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

SRC = "videotestsrc is-live=true pattern=ball ! video/x-raw,format=NV12,width=1920,height=1080,framerate=30/1"
OUT = sys.argv[1] if len(sys.argv) > 1 else None


def start(self, sound=0):
    self.rec.start(SRC, 30, False, False)
    self._set_state("recording")


A.Backend.start = start
A.Hotkey.start = lambda self: self.bound.emit("Alt+Z")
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
    step = (a.main.width() - 48) / 5
    for i, name in enumerate(("video", "sound", "clips", "general", "about")):
        click(24 + step * (i + 0.5), 142)
        wait(450)
        assert a.main.property("tab") == i, name
        picture(a.main, name)
    a.main.setProperty("tab", 1)
    wait(300)
    click(200, 268)                       # open the list of the speakers, choose "off"
    wait(200)
    picture(a.main, "list")
    click(200, 268 + 21 + 6 + 17)
    assert a.b.speaker == "off", a.b.speaker
    texts = {}
    for lang in A.LANGUAGES:              # every language, switched while running
        a.b.setLanguage(lang)
        a.main.setProperty("tab", 3)
        wait(300)
        picture(a.main, "language_" + lang)
        texts[lang] = a.b.ready
        assert set(A.T) == set(i18n._read("en")) == set(i18n._read(lang)), f"texts missing in {lang}"
        assert "%1" in A.T["ready"]
    print(texts)
    assert len(set(texts.values())) == len(texts)
    a.b.setLanguage("tr")
    a.toggle_bar()
    wait(600)
    picture(a.bar, "bar")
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
