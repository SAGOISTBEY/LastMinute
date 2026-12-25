import argparse
import faulthandler
import glob
import os
import platform
import queue
import signal
import sys
import threading
import time

import PySide6.QtQuick  # noqa: F401  (gives the windows their real type)
from gi.repository import Gio, GLib
import shiboken6
from PySide6.QtCore import QDate, QLocale, QObject, Property, QTimer, QUrl, Signal, Slot, qVersion
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMenu, QSystemTrayIcon

from . import APP_ID, APP_NAME, __version__
from .config import Config
from .engine import EngineError, Recorder, audio_devices, gst_version, has, pick_encoder
from .hotkey import BAR, SAVE, Hotkey, combine, desktop, name
from .i18n import LANGUAGES, T, duration, load, locale
from .pointer import Pointer
from .portal import CAST, ScreenCast, available

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "ui", "lastminute.png")
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                         "autostart", APP_ID + ".desktop")
# in the user's own folder: /tmp is shared with other users
SOCKET = os.path.join(os.environ["XDG_RUNTIME_DIR"], APP_ID + ".sock") if os.environ.get("XDG_RUNTIME_DIR") else APP_ID
LENGTHS = (30, 60, 120, 300)
HEIGHTS = [(720, "720p"), (1080, "1080p"), (1440, "2K"), (2160, "4K")]


def command():
    """Exec line for .desktop files"""
    def quote(text):
        for c in '\\"`$':
            text = text.replace(c, "\\" + c)
        return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'
    return f"{quote(sys.executable)} {quote(os.path.join(os.path.dirname(HERE), 'run.py'))}"


def x11():
    return QGuiApplication.platformName() == "xcb" and not os.environ.get("WAYLAND_DISPLAY")


def x11_source(name):
    """GStreamer source for one monitor of an X11 session"""
    screens = QGuiApplication.screens()
    s = next((s for s in screens if s.name() == name), QGuiApplication.primaryScreen())
    g, scale = s.geometry(), s.devicePixelRatio()
    x, y = g.x(), g.y()
    w, h = round(g.width() * scale) // 2 * 2, round(g.height() * scale) // 2 * 2
    return f"ximagesrc use-damage=false startx={x} starty={y} endx={x + w - 1} endy={y + h - 1}"


class Backend(QObject):
    changed = Signal()            # settings and state
    tick = Signal()               # fill level
    clipsChanged = Signal()
    languageChanged = Signal()
    notify = Signal(str, str)
    _saved = Signal(str, str)     # path, error (from the saving thread)
    _failed = Signal(str, bool)   # from a GStreamer thread

    def __init__(self):
        super().__init__()
        self.cfg = Config()
        load(self.cfg["language"])
        self.state, self.hotkey = "stopped", None
        self.keys, self.key_error = {BAR: "", SAVE: ""}, ""
        self.x11, self.sound = x11(), 0
        self.names, self.jobs = set(), queue.Queue()      # clips being written
        self.devices = [], []
        self.rec = Recorder(LENGTHS[-1], self._failed.emit)   # always the longest
        for kind, key in enumerate(self.VOLUME):
            self.rec.set_volume(kind, max(0, min(200, self.cfg[key])) / 100)
        self.cast = ScreenCast(self._ready, self._denied, self._closed)
        self._saved.connect(self._on_saved)
        self._failed.connect(self._on_failed)
        self.thread = threading.Thread(target=self._writer, daemon=True)
        self.thread.start()
        self.timer = QTimer(self)          # interval=500 fails in Turkish (i and İ)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    # ---------- for QML ----------
    def _get(key):
        return lambda self: self.cfg[key]

    seconds = Property(int, _get("seconds"), notify=changed)
    fps = Property(int, _get("fps"), notify=changed)
    height = Property(int, _get("height"), notify=changed)
    folder = Property(str, _get("folder"), notify=changed)
    speakers = Property("QVariantList", lambda self: self._choices(0), notify=changed)
    microphones = Property("QVariantList", lambda self: self._choices(1), notify=changed)
    speaker = Property(str, lambda self: self._chosen(0), notify=changed)
    microphone = Property(str, lambda self: self._chosen(1), notify=changed)
    status = Property(str, lambda self: self.state, notify=changed)
    isSaving = Property(bool, lambda self: bool(self.names), notify=changed)
    barKey = Property(str, lambda self: self.keys[BAR], notify=changed)
    saveKey = Property(str, lambda self: self.keys[SAVE], notify=changed)
    keysEditable = Property(bool, lambda self: bool(self.hotkey and self.hotkey.editable), notify=changed)
    keyError = Property(str, lambda self: self.key_error, notify=changed)
    autostart = Property(bool, lambda self: os.path.exists(AUTOSTART), notify=changed)
    buffered = Property(float, lambda self: min(self.rec.buffered(), self.cfg["seconds"]), notify=tick)
    language = Property(str, _get("language"), notify=changed)
    languages = Property("QVariantList", lambda self: [{"value": "", "label": T["syslang"]}] + [
        {"value": c, "label": n} for c, n in LANGUAGES.items()], notify=changed)
    sourceHeight = Property(int, lambda self: self.rec.size()[1], notify=tick)
    lengths = Property("QVariantList", lambda self: [{"value": v, "label": duration(v)} for v in LENGTHS],
                       notify=changed)
    heights = Property("QVariantList", lambda self: [{"value": v, "label": n} for v, n in HEIGHTS],
                       constant=True)

    speakerVolume = Property(int, _get("speaker_volume"), notify=changed)
    micVolume = Property(int, _get("mic_volume"), notify=changed)
    SOUND = (("system_audio", "speaker"), ("microphone", "mic"))      # on/off, device
    VOLUME = ("speaker_volume", "mic_volume")

    def _choices(self, kind):
        return [{"value": "off", "label": T["off"]}, {"value": "", "label": T["default"]}] + [
            {"value": n, "label": d} for n, d in self.devices[kind]]

    def _chosen(self, kind):
        on, device = (self.cfg[k] for k in self.SOUND[kind])
        return device if on else "off"

    @Property(str, notify=tick)
    def ready(self):
        """What a press on save would give right now"""
        if self.state != "recording":
            return T["idle"] if self.state == "stopped" else ""
        return T["ready"].replace("%1", duration(min(self.rec.buffered() + 0.1, self.cfg["seconds"])))

    CONFIG = {BAR: "key_bar", SAVE: "key_save"}

    def bound(self, action, key):
        self.keys[action] = key
        self.changed.emit()

    @Slot(bool)
    def typeKeys(self, on):
        """While new keys are typed, the current ones must not do anything."""
        self.key_error = ""
        self.hotkey.suspend(on)
        self.changed.emit()

    @Slot(str, int, int, result=bool)
    def setKeys(self, action, key, modifiers):
        """False: go on typing (only a modifier so far, or not possible)"""
        combined = combine(key, modifiers)
        if combined is None:
            return False
        if combined == 0:
            self.key_error = T["key_modifier"]
        elif name(combined) in [k for a, k in self.keys.items() if a != action] \
                or not self.hotkey.set(action, combined):
            self.key_error = T["key_taken"].replace("%1", name(combined))
        else:
            self.key_error = ""
            self.cfg[self.CONFIG[action]] = name(combined)
            self.cfg.save()
        self.changed.emit()
        return not self.key_error

    @Slot(str)
    def clearKeys(self, action):
        self.key_error = ""
        self.hotkey.set(action, 0)
        self.cfg[self.CONFIG[action]] = ""
        self.cfg.save()
        self.changed.emit()

    @Slot(str)
    def setLanguage(self, code):
        self.cfg["language"] = code
        self.cfg.save()
        load(code)
        # later: the list that was clicked is built again
        QTimer.singleShot(0, self.languageChanged.emit)

    @Slot()
    def findDevices(self):
        self.devices = audio_devices()
        self.changed.emit()

    @Slot(int, str)
    def setDevice(self, kind, value):
        """kind: 0 = speakers, 1 = microphone; value: off, "" (default) or a device"""
        if value == self._chosen(kind):
            return
        on, device = self.SOUND[kind]
        self.cfg[on] = value != "off"
        if value != "off":
            self.cfg[device] = value
        self.cfg.save()
        if self.state == "recording":
            self.start()
        self.changed.emit()

    @Slot(int, int, bool)
    def setVolume(self, kind, percent, done):
        """0 to 200 %, takes effect at once; done = the slider was released"""
        self.cfg[self.VOLUME[kind]] = max(0, min(200, percent))
        self.rec.set_volume(kind, self.cfg[self.VOLUME[kind]] / 100)
        self.changed.emit()
        if done:
            self.cfg.save()

    def _sound(self, kind):
        """What the engine should record: False, True (default) or a device name"""
        on, device = (self.cfg[k] for k in self.SOUND[kind])
        if not on or self.sound == 2:
            return False
        # unplugged devices are replaced by the default
        return device if self.sound == 0 and device in [n for n, _ in self.devices[kind]] else True

    @Property("QVariantList", notify=clipsChanged)
    def clips(self):
        files = sorted(glob.glob(os.path.join(glob.escape(self.cfg["folder"]), "LastMinute_*.mp4")),
                       reverse=True)[:20]
        out = []
        for f in files:
            day, _, clock = os.path.basename(f)[11:-4].partition("_")
            when = QDate.fromString(day, "yyyy-MM-dd")
            try:
                mb = os.path.getsize(f) / 1e6
            except OSError:            # deleted just now
                continue
            out.append({"path": f, "size": ("%.1f MB" if mb < 10 else "%.0f MB") % mb, "time": clock[:8].replace("-", ":") + clock[8:].replace("_", "  #"),
                        "date": locale(self.cfg["language"]).toString(when, QLocale.FormatType.LongFormat) if when.isValid() else day})
        return out

    version = Property(str, lambda self: __version__, constant=True)

    @Slot(result="QVariantList")
    def about(self):
        try:
            system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
        except (OSError, AttributeError):      # Python 3.9 does not have it
            system = "Linux"
        try:
            encoder = pick_encoder()[0]
        except EngineError:
            encoder = "–"
        session = "X11" if self.x11 else "Wayland"
        return [{"name": n, "value": v} for n, v in (
            (T["version"], __version__), (T["developer"], "SAGOIST"), (T["license"], "MIT"),
            (T["system"], f"{system} · Linux {platform.release()}"),
            (T["desktop"], f"{os.environ.get('XDG_CURRENT_DESKTOP') or '–'} · {session}"),
            (T["encoder"], encoder),
            (T["software"], f"Python {platform.python_version()} · Qt {qVersion()} · GStreamer {gst_version()}"))]

    @Slot()
    def copyAbout(self):
        QGuiApplication.clipboard().setText(
            APP_NAME + "\n" + "\n".join(f"{r['name']}: {r['value']}" for r in self.about()))

    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in ("seconds", "fps", "height"):
            return
        value = type(self.cfg[key])(value)
        if value == self.cfg[key]:
            return
        self.cfg[key] = value
        self.cfg.save()
        if key == "seconds":
            self.tick.emit()
        elif key != "height" and self.state == "recording":
            self.start()
        self.changed.emit()

    @Slot()
    def toggleRecording(self):
        if self.state == "stopped":
            self.start()
        else:
            self.stop()
        self.cfg["record"] = self.state != "stopped"
        self.cfg.save()

    @Slot()
    def pickScreen(self):
        if self.x11:
            names = [s.name() for s in QGuiApplication.screens()]
            now = names.index(self.cfg["screen"]) if self.cfg["screen"] in names else 0
            name, ok = QInputDialog.getItem(None, APP_NAME, T["pick"], names, now, False)
            if not ok:
                return
            self.cfg["screen"] = name
        self.cfg["token"] = ""
        self.cfg.save()
        if self.state != "stopped":
            self.start()

    @Slot(bool)
    def setAutostart(self, on):
        if on:
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            with open(AUTOSTART, "w") as f:
                f.write(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nIcon={ICON}\n"
                        f"Exec={command()} --hidden\n")
        elif os.path.exists(AUTOSTART):
            os.unlink(AUTOSTART)
        self.changed.emit()

    @Slot(str)
    def openPath(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @Slot()
    def openFolder(self):
        os.makedirs(self.cfg["folder"], exist_ok=True)
        self.openPath(self.cfg["folder"])

    def setFolder(self, path):
        if path:
            self.cfg["folder"] = path
            self.cfg.save()
            self.changed.emit()
            self.clipsChanged.emit()

    # ---------- recording ----------
    def _set_state(self, state):
        self.state = state
        self.changed.emit()
        self.tick.emit()

    def start(self, sound=0):
        self.sound = sound            # 0 chosen devices, 1 default devices, 2 no sound
        self.rec.stop()
        self.cast.close()
        if self.x11:
            return self._record(x11_source(self.cfg["screen"]) + f" ! video/x-raw,framerate={self.cfg['fps']}/1")
        if not has("pipewiresrc") or not available(CAST):
            self._set_state("stopped")
            return self.notify.emit(T["error"], T["noportal"])
        self._set_state("waiting")
        self.cast.open(self.cfg["token"])

    def stop(self):
        self.rec.stop()
        self.cast.close()
        self._set_state("stopped")

    def _ready(self, fd, node, token):
        self.cfg["token"] = token
        self.cfg.save()
        # Frames only arrive when something changes; keepalive repeats the last
        # one so that the clip has no holes on a still screen.
        self._record(f"pipewiresrc fd={fd} path={node} do-timestamp=true keepalive-time=100")

    def _record(self, source):
        self.findDevices()
        system, mic = self._sound(0), self._sound(1)
        try:
            self.rec.start(source, self.cfg["fps"], system, mic)
        except EngineError as e:
            self.cast.close()
            self._set_state("stopped")
            return self.notify.emit(T["error"], str(e))
        self._set_state("recording")
        if (self.cfg["system_audio"] or self.cfg["microphone"]) and not self.rec.has_sound:
            self.notify.emit(T["nosound"], "")

    def _denied(self, cancelled):
        self._set_state("stopped")
        self.notify.emit(T["error"], T["denied"] if cancelled else T["noportal"])

    def _closed(self):
        self.rec.stop()
        self._set_state("stopped")
        self.notify.emit(T["stopped"], T["ended"])

    def _on_failed(self, text, is_sound):
        if is_sound and self.state == "recording":
            self.start(self.sound + 1)      # then the default device, then none
        elif self.state != "stopped":
            self.stop()
            self.notify.emit(T["error"], text)

    # ---------- saving ----------
    @Slot()
    def save(self):
        """Freezes the moment right away; the files are written one after the other."""
        try:
            snapshot = self.rec.snapshot(self.cfg["seconds"])
        except EngineError:
            return
        folder = self.cfg["folder"]
        base = path = os.path.join(folder, time.strftime("LastMinute_%Y-%m-%d_%H-%M-%S"))
        n = 1
        while path + ".mp4" in self.names or os.path.exists(path + ".mp4"):
            n += 1
            path = f"{base}_{n}"
        path += ".mp4"
        self.names.add(path)
        self.jobs.put((snapshot, path, self.cfg["height"] or None))
        self.changed.emit()

    def _writer(self):
        while job := self.jobs.get():
            snapshot, path, height = job
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self.rec.write(snapshot, path, height)
                error = ""
            except Exception as e:      # shown to the user
                error = str(e) or type(e).__name__
            job = snapshot = None       # frees the memory
            self._saved.emit(path, error)

    def finish(self):
        """Waits for clips that are still being written."""
        self.jobs.put(None)
        self.thread.join(120)

    def _on_saved(self, path, error):
        self.names.discard(path)
        self.changed.emit()
        self.clipsChanged.emit()
        self.notify.emit(T["failed"] if error else T["saved"], error or path)


class App:
    def __init__(self, qapp, hidden):
        self.qapp, self.b = qapp, Backend()
        self.engine = QQmlApplicationEngine()
        ctx = self.engine.rootContext()
        ctx.setContextProperty("backend", self.b)
        ctx.setContextProperty("controller", self._controller())
        ctx.setContextProperty("T", dict(T))
        self.b.languageChanged.connect(self._language)
        self.main = self._load("Main.qml")
        # these desktops do not support layer-shell windows
        plain = self.b.x11 or not {"GNOME", "UNITY", "X-CINNAMON", "PANTHEON", "BUDGIE"}.isdisjoint(desktop())
        self.bar = (None if plain else self._load("Bar.qml")) or self._load("BarPlain.qml")
        if not self.main or not self.bar:
            sys.exit("LastMinute: the interface could not be loaded")
        self.pointer = Pointer("KDE" in desktop())
        self.hotkey = self.b.hotkey = Hotkey({BAR: T["open_bar"], SAVE: T["save_now"]}, self.b.x11,
                                             {a: self.b.cfg[k] for a, k in self.b.CONFIG.items()})
        self.hotkey.pressed.connect(self._pressed)
        self.hotkey.bound.connect(self.b.bound)
        self.hotkey.start()
        self.bar.setProperty("focusless", self.hotkey.editable)
        self.bar.visibleChanged.connect(lambda _=None: self.hotkey.navigate(self.bar.isVisible()))
        self._tray()
        self.b.notify.connect(self._notify)
        if not hidden:
            self.show_main()
        if self.b.cfg["record"]:
            self.b.start()

    def _load(self, name):
        before = len(self.engine.rootObjects())
        self.engine.load(QUrl.fromLocalFile(os.path.join(HERE, "ui", name)))
        roots = self.engine.rootObjects()
        return roots[-1] if len(roots) > before else None

    def _pressed(self, action):
        if action == BAR:
            self.toggle_bar()
        elif action == SAVE:
            self.b.save()
        elif self.bar.property("visible"):
            self.navigate(action[4:])

    def navigate(self, what):
        """The keys of the bar: left, right, up, down, save, close"""
        if what in ("left", "right"):
            values = list(LENGTHS)
        else:
            source = self.b.rec.size()[1]
            values = [h for h, _ in HEIGHTS if not source or h <= source]
        if what in ("left", "right", "up", "down"):
            key = "seconds" if what in ("left", "right") else "height"
            now = self.b.cfg[key] or values[-1:][0] if values else 0
            i = max((i for i, v in enumerate(values) if v <= now), default=0)
            i += 1 if what in ("right", "up") else -1
            if 0 <= i < len(values):
                self.b.set(key, values[i])
            return
        if what.startswith("save"):
            self.b.save()
        self.bar.setProperty("visible", False)

    def _notify(self, title, text):
        try:                      # works without a tray, too (GNOME)
            Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, ICON, title, GLib.markup_escape_text(text), [],
                                                 {"desktop-entry": GLib.Variant("s", APP_ID)}, 5000)),
                None, Gio.DBusCallFlags.NONE, 3000, None, None)
        except GLib.Error:
            print(title, text, file=sys.stderr)

    def _language(self):
        self.engine.rootContext().setContextProperty("T", dict(T))
        self._menu()
        for signal_ in (self.b.changed, self.b.tick, self.b.clipsChanged):
            signal_.emit()

    def _controller(self):
        app = self

        class Controller(QObject):
            @Slot(str)
            def navigate(self, what):
                app.navigate(what)

            @Slot()
            def closeBar(self):
                app.bar.setProperty("visible", False)

            @Slot()
            def showMain(self):
                app.bar.setProperty("visible", False)
                app.show_main()

            @Slot(bool)
            def chooseFolder(self, from_bar):
                app.choose_folder(from_bar)
        self.controller = Controller()
        return self.controller

    def _tray(self):
        self.tray = QSystemTrayIcon(QIcon(ICON), self.qapp)
        self.menu = QMenu()
        self._menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda r: r == QSystemTrayIcon.ActivationReason.Trigger and self.toggle_bar())
        self.tray.setToolTip(APP_NAME)
        self.tray.show()

    def _menu(self):
        self.menu.clear()
        self.menu.addAction(T["save"], self.b.save)
        self.menu.addAction(T["settings"], self.show_main)
        self.menu.addSeparator()
        self.menu.addAction(T["quit"], self.qapp.quit)

    def toggle_bar(self):
        if self.bar.property("visible"):
            self.bar.setProperty("visible", False)
        else:
            self.pointer.find(self.show_bar)

    def show_bar(self, screen):
        """On the screen with the mouse; None = the desktop decides."""
        self.bar.setProperty("anyScreen", screen is None)
        if screen:
            self.bar.setScreen(screen)
        self.bar.setProperty("visible", True)

    def show_main(self):
        self.b.clipsChanged.emit()
        self.b.findDevices()
        self.main.show()
        self.main.raise_()
        self.main.requestActivate()

    def choose_folder(self, from_bar):
        self.bar.setProperty("visible", False)
        self.dialog = QFileDialog(None, T["folder"], self.b.cfg["folder"])
        self.dialog.setFileMode(QFileDialog.FileMode.Directory)
        self.dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        self.dialog.fileSelected.connect(self.b.setFolder)
        if from_bar:
            self.dialog.finished.connect(lambda _: self.pointer.find(self.show_bar))
        self.dialog.open()

    def quit(self):
        """Cleans up, after the event loop has ended."""
        self.b.finish()
        self.bar.setProperty("visible", False)
        self.hotkey.release()
        self.b.timer.stop()
        self.b.rec.stop()
        self.b.cast.close()
        self.tray.hide()
        self.main = self.bar = None
        self.engine.clearComponentCache()
        shiboken6.delete(self.engine)   # before the objects that the windows use

    def message(self, text):
        {"toggle": self.toggle_bar, "save": self.b.save, "show": self.show_main,
         "quit": self.qapp.quit}.get(text, lambda: None)()


def main():
    faulthandler.enable()
    p = argparse.ArgumentParser(prog="lastminute", description="Keeps the last minute of your screen.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--toggle", action="store_true", help="open or close the bar")
    g.add_argument("--save", action="store_true", help="save the buffer now")
    g.add_argument("--quit", action="store_true", help="quit the running app")
    g.add_argument("--hidden", action="store_true", help="start in the tray")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    word = "toggle" if a.toggle else "save" if a.save else "quit" if a.quit else "show"

    # only one instance: hand the command to the running one
    sock = QLocalSocket()
    sock.connectToServer(SOCKET)
    if sock.waitForConnected(300):
        if not a.hidden:
            sock.write(word.encode())
            sock.waitForBytesWritten(1000)
        return 0
    if a.save or a.quit:
        print("LastMinute is not running", file=sys.stderr)
        return 1
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.environ.get("QT_QPA_PLATFORM")):
        print("LastMinute needs a graphical session", file=sys.stderr)
        return 1

    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName(APP_ID)
    qapp.setApplicationDisplayName(APP_NAME)
    qapp.setDesktopFileName(APP_ID)
    qapp.setWindowIcon(QIcon(ICON))
    qapp.setQuitOnLastWindowClosed(False)

    QLocalServer.removeServer(SOCKET)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(SOCKET)

    app = App(qapp, a.hidden or a.toggle)

    def incoming():
        c = server.nextPendingConnection()
        c.readyRead.connect(lambda: app.message(bytes(c.readAll()).decode(errors="replace")))
        c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(incoming)
    if a.toggle:
        app.toggle_bar()
    for s in (signal.SIGINT, signal.SIGTERM):
        # not directly: the signal may arrive while the interface is being drawn
        signal.signal(s, lambda *_: QTimer.singleShot(0, qapp.quit))
    code = qapp.exec()
    app.quit()
    return code
