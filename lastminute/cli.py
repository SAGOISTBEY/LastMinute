"""The commands that only print something: --status, --doctor, --update, --uninstall."""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

from . import __version__

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "SAGOISTBEY/LastMinute"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
SOURCE = f"https://github.com/{REPO}/archive/refs/tags/%s.tar.gz"


MAX_DOWNLOAD = 50 * 1024 * 1024
MAX_EXTRACT = 100 * 1024 * 1024
REQUIRED_GST = ("h264parse", "mp4mux", "appsrc", "videoconvert", "videoscale", "audiomixer", "volume")


# ---------- status ----------
def status(answer, as_json):
    """answer: what the running app said, None = it is not running"""
    if answer is None:
        info = {"status": "not running"}
    else:
        try:
            parsed = json.loads(answer)
            info = parsed if isinstance(parsed, dict) else {"status": "unknown"}
        except ValueError:            # a version before 0.3.0
            info = {"status": "unknown"}
    state = info.get("status", "unknown")
    if as_json:
        print(json.dumps(info))
    elif state == "recording":
        buffered = info.get("buffered", 0)
        print(f"recording ({buffered:.0f}s buffered)" + (", too slow" if info.get("slow") else ""))
    else:
        print(state)
    return int(answer is None)


# ---------- doctor ----------
def desktop_info():
    """(desktop, session, support, hotkey)"""
    from .hotkey import desktop
    from .portal import SHORTCUTS, available
    names = desktop()
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    session = "Wayland" if wayland else "X11" if os.environ.get("DISPLAY") else "none"
    if "KDE" in names:
        keys = "KDE global shortcuts"
    elif session == "X11":
        keys = "X11 key grabs"
    elif available(SHORTCUTS):
        keys = "GlobalShortcuts portal"
    else:
        keys = None
    support = "tested" if "KDE" in names or session == "X11" else "not tested yet, reports are welcome"
    return ":".join(x for x in names if x) or "unknown", session, support, keys


def doctor():
    from .engine import EngineError, audio_devices, gst_version, has, pick_audio, pick_encoder
    from .portal import CAST, available
    bad = []

    def line(name, value, problem="", needed=True):
        print(f"{'ok' if not problem else 'XX' if needed else '--'}  {name + ':':<18}{problem or value}")
        if problem and needed:
            bad.append(name)

    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except (OSError, AttributeError):
        system = "Linux"
    print(f"LastMinute {__version__}")
    line("System", f"{system}, Linux {platform.release()}")
    line("Software", f"Python {platform.python_version()}, GStreamer {gst_version()}")
    name, session, support, keys = desktop_info()
    line("Desktop", f"{name}, {session} ({support})", "" if session != "none" else "no graphical session")
    line("Hotkey", keys, "" if keys else "none, bind “lastminute --toggle” to a key", needed=False)
    if session == "X11":
        line("Screen", "ximagesrc", "" if has("ximagesrc") else "ximagesrc is missing (gst-plugins-good)")
    elif session == "Wayland":
        line("PipeWire", "pipewiresrc", "" if has("pipewiresrc") else "pipewiresrc is missing (GStreamer plugin of PipeWire)")
        line("Screen portal", "available", "" if available(CAST) else "no ScreenCast portal (xdg-desktop-portal)")
    else:
        line("Display session", "", "no X11 or Wayland session detected", needed=False)
    missing_gst = [e for e in REQUIRED_GST if not has(e)]
    line("GStreamer parts", "all present", "" if not missing_gst else "missing: " + ", ".join(missing_gst))
    try:
        encoder = pick_encoder()[0]
        soft = encoder in ("x264enc", "openh264enc")
        line("Video encoder", encoder + (" (processor, uses more power)" if soft else " (graphics card)"))
    except EngineError as e:
        line("Video encoder", "", str(e))
    decoder = next((d for d in ("avdec_h264", "openh264dec", "vah264dec", "nvh264dec") if has(d)), None)
    line("Video decoder", decoder, "" if decoder else "none, only the original resolution can be saved", needed=False)
    audio = pick_audio()
    line("Audio encoder", audio and audio[0].split()[0], "" if audio else "none, clips have no sound", needed=False)
    has_pulse = has("pulsesrc")
    line("Audio capture", "pulsesrc", "" if has_pulse else "pulsesrc is missing", needed=False)
    speakers, mics = audio_devices() if has_pulse else ([], [])
    line("Speakers", ", ".join(d for _, d in speakers), "" if speakers else "none found", needed=False)
    line("Microphones", ", ".join(d for _, d in mics), "" if mics else "none found", needed=False)
    from . import denoise
    line("Noise filter", "RNNoise", "" if denoise.available() else "RNNoise is missing (rnnoise or librnnoise0)", needed=False)
    print("Problems: " + ", ".join(bad) if bad else "Everything needed is there.")
    return int(bool(bad))


# ---------- update ----------
def number(version):
    """v0.3.0 -> (0, 3)"""
    if not re.fullmatch(r"v?\d+(\.\d+)*", version):
        raise ValueError(f"unexpected version: {version!r}")
    parts = [int(x) for x in version.lstrip("v").split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def unpack(archive, folder):
    """Unpacks a release and returns its folder; nothing may land outside of it."""
    root = os.path.realpath(folder)
    total = 0
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        for m in members:
            if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in m.name.split("/"):
                raise ValueError(f"unexpected file in the download: {m.name}")
            target = os.path.realpath(os.path.join(root, m.name))
            if os.path.commonpath([root, target]) != root:
                raise ValueError(f"unexpected file in the download: {m.name}")
            total += m.size
            if total > MAX_EXTRACT:
                raise ValueError("the download extracts to more than allowed")
            if not hasattr(tarfile, "data_filter"):
                m.mode &= 0o777
        tar.extractall(folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    found = [os.path.join(folder, d) for d in os.listdir(folder)]
    if len(found) != 1 or not os.path.isfile(os.path.join(found[0], "install.sh")):
        raise ValueError("the download has no installer")
    return found[0]


def _request(url):
    return urllib.request.Request(url, headers={"User-Agent": f"LastMinute/{__version__}"})


def packaged():
    """Installed by a package manager, not by install.sh"""
    return not os.access(ROOT, os.W_OK) or ROOT.startswith("/usr/")


def newest():
    """The tag of the latest release"""
    with urllib.request.urlopen(_request(LATEST), timeout=15) as r:
        tag = json.load(r)["tag_name"]
    number(tag)                       # ValueError if it is not a version
    return tag


def updatable():
    """Can update() replace this installation?"""
    return not packaged() and not os.path.exists(os.path.join(ROOT, ".git"))


def update():
    if packaged():
        print("LastMinute came with your package manager, please update it there", file=sys.stderr)
        return 1
    if os.path.exists(os.path.join(ROOT, ".git")):
        print("This is a git clone, update it with: git pull && ./install.sh", file=sys.stderr)
        return 1
    try:
        tag = newest()
        if number(tag) <= number(__version__):
            print(f"LastMinute {__version__} is already up to date")
            return 0
        print(f"Updating LastMinute {__version__} → {tag.lstrip('v')} ...", flush=True)
        with tempfile.TemporaryDirectory(prefix="lastminute-") as d:
            archive, folder = os.path.join(d, "release.tar.gz"), os.path.join(d, "release")
            with urllib.request.urlopen(_request(SOURCE % tag), timeout=30) as r, open(archive, "wb") as f:
                written = 0
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_DOWNLOAD:
                        raise ValueError("Release archive too large")
                    f.write(chunk)
            os.mkdir(folder)
            return subprocess.run(["sh", os.path.join(unpack(archive, folder), "install.sh")]).returncode
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as e:
        print(f"Update failed: {e}", file=sys.stderr)
        return 1


def uninstall():
    if packaged():
        print("LastMinute came with your package manager, please remove it there", file=sys.stderr)
        return 1
    script = os.path.join(ROOT, "install.sh")
    if not os.path.exists(script):
        print("install.sh is missing, take the one from the source code", file=sys.stderr)
        return 1
    return subprocess.run(["sh", script, "--uninstall"]).returncode
