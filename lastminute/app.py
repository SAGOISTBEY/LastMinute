import argparse
import faulthandler
import glob
import json
import os
import platform
import queue
import signal
import subprocess
import sys
import threading
import time

import PySide6.QtQuick  # noqa: F401  (gives the windows their real type)
from gi.repository import Gio, GLib
import shiboken6
from PySide6.QtCore import QDate, QLocale, QObject, Property, QStandardPaths, QTimer, QUrl, Signal, Slot, qVersion
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMenu, QSystemTrayIcon

from . import APP_ID, APP_NAME, __version__, cli, config, denoise, themes
from .config import Config
from .engine import MIC, SPEAKER, EngineError, Recorder, audio_devices, gst_version, has, pick_encoder, scaled
from .hotkey import BAR, SAVE, Hotkey, combine, desktop, name
from .i18n import LANGUAGES, T, duration, load, locale
from .pointer import Pointer, backend
from .portal import CAST, ScreenCast, available

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "ui", "lastminute.png")
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                         "autostart", APP_ID + ".desktop")
# in the user's own folder: /tmp is shared with other users
SOCKET = os.path.join(os.environ["XDG_RUNTIME_DIR"], APP_ID + ".sock") if os.environ.get("XDG_RUNTIME_DIR") else f"{APP_ID}-{os.getuid()}"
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
    if s is None:
        raise EngineError("No screen found")
    g, scale = s.geometry(), s.devicePixelRatio()
    x, y = g.x(), g.y()
    w, h = round(g.width() * scale) // 2 * 2, round(g.height() * scale) // 2 * 2
    return f"ximagesrc use-damage=false startx={x} starty={y} endx={x + w - 1} endy={y + h - 1}"


class Backend(QObject):
    changed = Signal()            # settings and state
    tick = Signal()               # fill level
    clipsChanged = Signal()
    languageChanged = Signal()
    lookChanged = Signal()
    notify = Signal(str, str)
    updateChanged = Signal()
    _checked = Signal(str, bool)  # newer version or "", asked by the user (from a thread)
    _update_ended = Signal(int)
    _saved = Signal(str, str)     # path, error (from the saving thread)
    _failed = Signal(str, object) # text, source (from a GStreamer thread)

    def __init__(self):
        super().__init__()
        self.cfg = Config()
        load(self.cfg["language"])
        self.state, self.hotkey = "stopped", None
        self.keys, self.key_error = {BAR: "", SAVE: ""}, ""
        self.x11, self.sound = x11(), 0
        self.names, self.jobs = set(), queue.Queue()      # clips being written
        self.stuttering = set()       # those saved while the encoder was too slow
        self.devices = [], []
        self.rec = Recorder(LENGTHS[-1], self._failed.emit)   # always the longest
        for kind, key in enumerate(self.VOLUME):
            self.rec.set_volume(kind, max(0, min(200, self.cfg[key])) / 100)
        self.rec.set_denoise(self.cfg["denoise"])
        self.cast = ScreenCast(self._ready, self._denied, self._closed)
        self._saved.connect(self._on_saved)
        self._failed.connect(self._on_failed)
        self.thread = threading.Thread(target=self._writer, daemon=True)
        self.thread.start()
        self.timer = QTimer(self)          # interval=500 fails in Turkish (i and İ)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.new_version, self.update_state, self.asked = "", "", None      # time of the last answer
        self._checked.connect(self._on_checked)
        self._update_ended.connect(self._on_update_ended)
        self.update_timer = QTimer(self)
        self.update_timer.setInterval(self.FIRST_CHECK)
        self.update_timer.timeout.connect(self._check_regularly)
        self.update_timer.start()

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
    clipSize = Property(str, lambda self: self._clip_size(), notify=tick)
    lengths = Property("QVariantList", lambda self: [{"value": v, "label": duration(v)} for v in LENGTHS],
                       notify=changed)
    heights = Property("QVariantList", lambda self: [{"value": v, "label": n} for v, n in HEIGHTS],
                       constant=True)

    strict = Property(bool, _get("strict"), notify=changed)
    slow = Property(bool, lambda self: self.rec.slow(), notify=tick)
    speakerVolume = Property(int, _get("speaker_volume"), notify=changed)
    micVolume = Property(int, _get("mic_volume"), notify=changed)
    look = Property("QVariantMap", lambda self: themes.look(self.cfg["theme"], bool(self._picture())), notify=lookChanged)
    theme = Property(str, lambda self: self.cfg["theme"] if self.cfg["theme"] in themes.THEMES else themes.DEFAULT,
                     notify=lookChanged)
    themes = Property("QVariantList", lambda self: [
        {"value": n, "label": T["theme_" + n], **themes.look(n)} for n in themes.THEMES], notify=changed)
    picture = Property(str, lambda self: self._picture(), notify=lookChanged)
    dim = Property(int, _get("dim"), notify=lookChanged)
    denoise = Property(bool, _get("denoise"), notify=changed)
    canDenoise = Property(bool, lambda self: denoise.available(), constant=True)
    SOUND = (("system_audio", "speaker"), ("microphone", "mic"))      # on/off, device
    VOLUME = ("speaker_volume", "mic_volume")

    def _clip_size(self):
        """What a clip would measure right now, "" = not known yet"""
        w, h = self.rec.size()
        return "%d × %d" % scaled(w, h, self.cfg["height"]) if h else ""

    def _choices(self, kind):
        out = [{"value": "off", "label": T["off"]}, {"value": "", "label": T["default"]}] + [
            {"value": n, "label": d} for n, d in self.devices[kind]]
        if self._chosen(kind) not in [x["value"] for x in out]:
            out.append({"value": self._chosen(kind), "label": T["unplugged"]})
        return out

    def _chosen(self, kind):
        on, device = (self.cfg[k] for k in self.SOUND[kind])
        return device if on else "off"

    @Property(str, notify=tick)
    def ready(self):
        """What a press on save would give right now"""
        if self.state != "recording":
            return T["idle"] if self.state == "stopped" else ""
        text = T["ready"].replace("%1", duration(min(self.rec.buffered() + 0.1, self.cfg["seconds"])))
        return text + (" · " + T["slow"] if self.rec.slow() else "")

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

    def _picture(self):
        """Address of the own background picture, "" = none (or its file is gone)"""
        path = os.path.join(config.DIR, os.path.basename(self.cfg["picture"]))
        return QUrl.fromLocalFile(path).toString() if self.cfg["picture"] and os.path.isfile(path) else ""

    @Slot(str)
    def setTheme(self, name):
        if name in themes.THEMES:
            self.cfg["theme"] = name
            self.cfg.save()
            self.lookChanged.emit()

    @Slot(str)
    def setPicture(self, path):
        """A picture as the background of the window, "" = none"""
        name = themes.keep_picture(path) if path else ""
        if name is None:
            return self.notify.emit(T["badpicture"], path)
        self.cfg["picture"] = name
        self.cfg.save()
        self.lookChanged.emit()
        themes.clean(name)

    @Slot(int, bool)
    def setDim(self, percent, done):
        """How dark the picture is; done = the slider was released"""
        self.cfg["dim"] = max(20, min(90, percent))
        self.lookChanged.emit()
        if done:
            self.cfg.save()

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

    @Slot()
    def toggleDenoise(self):
        """Takes effect at once and keeps the buffer"""
        self.cfg["denoise"] = not self.cfg["denoise"]
        self.cfg.save()
        self.rec.set_denoise(self.cfg["denoise"])
        self.changed.emit()

    def _sound(self, kind):
        """What the engine should record: False, True (default) or a device name"""
        on, device = (self.cfg[k] for k in self.SOUND[kind])
        there = device in [n for n, _ in self.devices[kind]]
        if kind == MIC:
            # never another microphone than the chosen one: it might hear something private
            return on and (device if there else not device)
        if not on or self.sound == 2:
            return False
        # unplugged speakers are replaced by the default
        return device if self.sound == 0 and there else True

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
        if key not in ("seconds", "fps", "height", "strict"):
            return
        if key != "strict" and isinstance(value, bool):
            return
        try:
            value = type(self.cfg[key])(value)
        except (TypeError, ValueError, OverflowError):
            return
        if key in ("fps", "seconds") and value <= 0:
            return
        if key == "height" and value < 0:
            return
        if value == self.cfg[key]:
            return
        self.cfg[key] = value
        self.cfg.save()
        if key in ("seconds", "height"):
            self.tick.emit()
        elif key == "fps" and self.state == "recording":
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
        # on Wayland only start() makes the desktop ask for the screen
        if not self.x11 or self.state != "stopped":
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

    # ---------- updates ----------
    FIRST_CHECK, RETRY, EVERY = 20 * 1000, 3600 * 1000, 12 * 3600      # ms, ms, s

    newVersion = Property(str, lambda self: self.new_version, notify=updateChanged)
    # "", checking, latest, offline, updating
    updateState = Property(str, lambda self: self.update_state, notify=updateChanged)
    updatable = Property(bool, lambda self: cli.updatable(), notify=updateChanged)
    updateCheck = Property(bool, _get("update_check"), notify=updateChanged)

    def _check_regularly(self):
        """Shortly after the start, then every hour: is it time to ask again?"""
        self.update_timer.setInterval(self.RETRY)
        if self.cfg["update_check"] and (self.asked is None or time.time() - self.asked >= self.EVERY):
            self._check(False)

    @Slot()
    def checkUpdate(self):
        self._check(True)

    def _check(self, by_hand):
        if self.update_state in ("checking", "updating"):
            return
        self.update_state = "checking"
        self.updateChanged.emit()

        def ask_github():
            try:
                tag = cli.newest()
                found = tag.lstrip("v") if cli.number(tag) > cli.number(__version__) else "latest"
            except Exception:         # no network, an answer that makes no sense
                found = "offline"
            try:
                self._checked.emit(found, by_hand)
            except RuntimeError:      # the app has been closed meanwhile
                pass
        threading.Thread(target=ask_github, daemon=True).start()

    def _on_checked(self, found, by_hand):
        # a failed check in the background is nobody's business
        self.update_state = found if found == "latest" or found == "offline" and by_hand else ""
        if found != "offline":
            self.asked = time.time()
            self.new_version = "" if found == "latest" else found
        self.updateChanged.emit()
        if self.new_version and found == self.new_version and self.cfg["update_seen"] != found:
            self.cfg["update_seen"] = found       # one message for each version
            self.cfg.save()
            if not by_hand:
                self.notify.emit(T["update_found"].replace("%1", found),
                                 T["update_open"] if cli.updatable() else T["update_elsewhere"])

    @Slot()
    def toggleUpdateCheck(self):
        self.cfg["update_check"] = not self.cfg["update_check"]
        self.cfg.save()
        self.updateChanged.emit()

    @Slot()
    def openNews(self):
        QDesktopServices.openUrl(QUrl(f"https://github.com/{cli.REPO}/releases/tag/v{self.new_version}"))

    @Slot()
    def installUpdate(self):
        """The same as lastminute --update; its installer closes and restarts this app."""
        if self.update_state == "updating" or not self.new_version or not cli.updatable():
            return
        try:
            process = subprocess.Popen([sys.executable, os.path.join(cli.ROOT, "run.py"), "--update"],
                                       cwd=os.path.expanduser("~"), start_new_session=True)
        except OSError:
            return self._on_update_ended(1)
        self.update_state = "updating"
        self.updateChanged.emit()

        def wait():
            code = process.wait()
            try:
                self._update_ended.emit(code)
            except RuntimeError:
                pass
        threading.Thread(target=wait, daemon=True).start()

    def _on_update_ended(self, code):
        self.update_state = ""
        self.updateChanged.emit()
        if code:
            self.notify.emit(T["update_failed"], T["update_failed_info"])

    def welcome(self):
        """After an update: tell that it worked"""
        before = self.cfg["version"]
        if before == __version__:
            return
        self.cfg["version"] = __version__
        self.cfg.save()
        try:
            newer = bool(before) and cli.number(__version__) > cli.number(before)
        except ValueError:
            newer = False
        if newer:
            self.notify.emit(T["updated"].replace("%1", __version__), "")

    # ---------- recording ----------
    def _set_state(self, state):
        self.state = state
        self.changed.emit()
        self.tick.emit()

    def start(self, sound=0):
        self.sound = sound            # 0 chosen speakers, 1 default speakers, 2 none
        self.rec.stop()
        self.cast.close()
        if self.x11:
            try:
                source = x11_source(self.cfg["screen"])
            except EngineError as e:
                self._set_state("stopped")
                return self.notify.emit(T["error"], str(e))
            return self._record(source + f" ! video/x-raw,framerate={self.cfg['fps']}/1")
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
        if self.cfg["microphone"] and not mic:
            self.notify.emit(T["nomic"], T["nomic_info"])
        if (system or mic) and not self.rec.has_sound:
            self.notify.emit(T["nosound"], "")

    def _denied(self, cancelled):
        self._set_state("stopped")
        self.notify.emit(T["error"], T["denied"] if cancelled else T["noportal"])

    def _closed(self):
        self.rec.stop()
        self._set_state("stopped")
        self.notify.emit(T["stopped"], T["ended"])

    def _on_failed(self, text, source):
        if source == MIC:
            if self.state == "recording":       # it goes on, the buffer stays
                self.findDevices()
                self.notify.emit(T["nomic"], T["nomic_info"])
        elif source == SPEAKER and self.state == "recording":
            self.start(self.sound + 1)      # then the default device, then none
        elif self.state != "stopped":
            self.stop()
            self.notify.emit(T["error"], text)

    # ---------- saving ----------
    @Slot()
    def save(self):
        """Freezes the moment right away; the files are written one after the other."""
        try:
            moment = self.rec.freeze(self.cfg["seconds"])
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
        if self.rec.slow():
            self.stuttering.add(path)
        self.jobs.put((moment, path, self.cfg["height"] or None, self.cfg["strict"]))
        self.changed.emit()

    def _writer(self):
        while job := self.jobs.get():
            moment, path, height, strict = job
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self.rec.write(self.rec.complete(moment), path, height, strict)
                error = ""
            except Exception as e:      # shown to the user
                error = str(e) or type(e).__name__
            job = moment = None         # frees the memory
            self._saved.emit(path, error)

    def finish(self):
        """Stops recording and waits for clips that are still being written."""
        if self.names:
            self.notify.emit(T["finishing"], T["finishing_info"])
        until = time.monotonic() + 3        # the last pictures may still be in the encoder
        while self.rec.moments and time.monotonic() < until:
            time.sleep(0.05)
        self.rec.stop()
        self.cast.close()
        self.jobs.put(None)
        self.thread.join()                  # write() has its own time limit

    def _on_saved(self, path, error):
        self.names.discard(path)
        self.changed.emit()
        self.clipsChanged.emit()
        slow = path in self.stuttering
        self.stuttering.discard(path)
        self.notify.emit(T["failed"] if error else T["saved"],
                         error or path + ("\n" + T["slow_info"] if slow else ""))

    def report(self):
        """For lastminute --status"""
        return json.dumps({"status": self.state, "buffered": round(self.buffered, 1),
                           "length": self.cfg["seconds"], "slow": self.rec.slow(),
                           "saving": len(self.names), "version": __version__})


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
        self.pointer = Pointer("" if self.b.x11 else backend(desktop()))
        self.hotkey = self.b.hotkey = Hotkey({BAR: T["open_bar"], SAVE: T["save_now"]}, self.b.x11,
                                             {a: self.b.cfg[k] for a, k in self.b.CONFIG.items()})
        self.hotkey.pressed.connect(self._pressed)
        self.hotkey.bound.connect(self.b.bound)
        self.hotkey.start()
        self.bar.setProperty("focusless", self.hotkey.editable)
        self.bar.visibleChanged.connect(lambda _=None: self.hotkey.navigate(self.bar.isVisible()))
        self._tray()
        self.b.notify.connect(self._notify)
        self.b.welcome()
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
        for signal_ in (self.b.changed, self.b.tick, self.b.clipsChanged, self.b.updateChanged):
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

            @Slot()
            def choosePicture(self):
                app.choose_picture()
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

    def choose_picture(self):
        pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        self.dialog = QFileDialog(None, T["picture_pick"], pictures, f"{T['picture']} ({themes.formats()})")
        self.dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        self.dialog.fileSelected.connect(self.b.setPicture)
        self.dialog.open()

    def quit(self):
        """Cleans up, after the event loop has ended."""
        self.bar.setProperty("visible", False)
        self.main.hide()
        self.hotkey.release()
        self.b.timer.stop()
        self.b.update_timer.stop()
        self.tray.hide()
        self.b.finish()
        self.main = self.bar = None
        self.engine.clearComponentCache()
        shiboken6.delete(self.engine)   # before the objects that the windows use

    def message(self, text):
        """A command from another process; returns the answer, if there is one."""
        if text == "status":
            return self.b.report()
        {"toggle": self.toggle_bar, "save": self.b.save, "show": self.show_main,
         "quit": self.qapp.quit}.get(text, lambda: None)()


def ask(word):
    """Hands a command to the running app. None = it is not running."""
    sock = QLocalSocket()
    sock.connectToServer(SOCKET)
    if not sock.waitForConnected(300):
        return None
    if not word:
        return ""
    sock.write(word.encode())
    sock.waitForBytesWritten(1000)
    if word == "quit":          # clips may still be written: wait for the end
        sock.waitForDisconnected(1800 * 1000)
    if word != "status":
        return ""
    answer = b""
    while not answer.endswith(b"\n") and sock.waitForReadyRead(2000):
        answer += bytes(sock.readAll())
    return answer.decode(errors="replace")


def main():
    faulthandler.enable()
    p = argparse.ArgumentParser(prog="lastminute", description="Keeps the last minute of your screen.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--toggle", action="store_true", help="open or close the bar")
    g.add_argument("--save", action="store_true", help="save the buffer now")
    g.add_argument("--quit", action="store_true", help="quit the running app")
    g.add_argument("--hidden", action="store_true", help="start in the tray")
    g.add_argument("--status", action="store_true", help="tell what the running app does")
    g.add_argument("--doctor", action="store_true", help="check this computer, for bug reports")
    g.add_argument("--update", action="store_true", help="install the latest release from GitHub")
    g.add_argument("--uninstall", action="store_true", help="remove the app, keep clips and settings")
    p.add_argument("--json", action="store_true", help="with --status: machine-readable")
    p.add_argument("-v", "--version", action="version", version=__version__)
    a = p.parse_args()
    if a.json and not a.status:
        p.error("--json only works with --status")
    if a.status:
        return cli.status(ask("status"), a.json)
    for wanted, run in ((a.doctor, cli.doctor), (a.update, cli.update), (a.uninstall, cli.uninstall)):
        if wanted:
            return run()
    word = "toggle" if a.toggle else "save" if a.save else "quit" if a.quit else "show"

    # only one instance: hand the command to the running one
    if ask("" if a.hidden else word) is not None:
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
    if not server.listen(SOCKET):
        print(f"LastMinute: could not listen on {SOCKET}: {server.errorString()}", file=sys.stderr)

    app = App(qapp, a.hidden or a.toggle)

    def incoming():
        while (c := server.nextPendingConnection()) is not None:
            def read(conn=c):
                answer = app.message(bytes(conn.readAll()).decode(errors="replace"))
                if answer:
                    conn.write(answer.encode() + b"\n")
                    conn.flush()
            c.readyRead.connect(read)
            c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(incoming)
    if a.toggle:
        app.toggle_bar()
    for s in (signal.SIGINT, signal.SIGTERM):
        # not directly: the signal may arrive while the interface is being drawn
        signal.signal(s, lambda *_: QTimer.singleShot(0, qapp.quit))
    code = qapp.exec()
    app.quit()
    server.close()        # last: --quit and --update wait on it for clips being saved
    return code
