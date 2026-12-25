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


# ---------- status ----------
def status(answer, as_json):
    """answer: what the running app said, None = it is not running"""
    if answer is None:
        info = {"status": "not running"}
    else:
        try:
            info = json.loads(answer)
        except ValueError:            # a version before 0.3.0
            info = {"status": "unknown"}
    if as_json:
        print(json.dumps(info))
    elif info["status"] == "recording":
        print(f"recording ({info['buffered']:.0f}s buffered)" + (", too slow" if info["slow"] else ""))
    else:
        print(info["status"])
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
    else:
        line("PipeWire", "pipewiresrc", "" if has("pipewiresrc") else "pipewiresrc is missing (GStreamer plugin of PipeWire)")
        line("Screen portal", "available", "" if available(CAST) else "no ScreenCast portal (xdg-desktop-portal)")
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
    speakers, mics = audio_devices() if has("pulsesrc") else ([], [])
    line("Speakers", ", ".join(d for _, d in speakers), "" if speakers else "none found", needed=False)
    line("Microphones", ", ".join(d for _, d in mics), "" if mics else "none found", needed=False)
    print("Problems: " + ", ".join(bad) if bad else "Everything needed is there.")
    return int(bool(bad))


# ---------- update ----------
def number(version):
    """v0.3.0 -> (0, 3, 0)"""
    if not re.fullmatch(r"v?\d+(\.\d+)*", version):
        raise ValueError(f"unexpected version: {version!r}")
    return tuple(int(x) for x in version.lstrip("v").split("."))


def unpack(archive, folder):
    """Unpacks a release and returns its folder; nothing may land outside of it."""
    with tarfile.open(archive) as tar:
        for m in tar.getmembers():
            if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in m.name.split("/"):
                raise ValueError(f"unexpected file in the download: {m.name}")
        tar.extractall(folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    found = [os.path.join(folder, d) for d in os.listdir(folder)]
    if len(found) != 1 or not os.path.isfile(os.path.join(found[0], "install.sh")):
        raise ValueError("the download has no installer")
    return found[0]


def packaged():
    """Installed by a package manager, not by install.sh"""
    return not os.access(ROOT, os.W_OK) or ROOT.startswith("/usr/")


def update():
    if packaged():
        print("LastMinute came with your package manager, please update it there", file=sys.stderr)
        return 1
    if os.path.exists(os.path.join(ROOT, ".git")):
        print("This is a git clone, update it with: git pull && ./install.sh", file=sys.stderr)
        return 1
    try:
        with urllib.request.urlopen(LATEST, timeout=15) as r:
            tag = json.load(r)["tag_name"]
        if number(tag) <= number(__version__):
            print(f"LastMinute {__version__} is already up to date")
            return 0
        print(f"Updating LastMinute {__version__} → {tag.lstrip('v')} ...", flush=True)
        with tempfile.TemporaryDirectory(prefix="lastminute-") as d:
            archive, folder = os.path.join(d, "release.tar.gz"), os.path.join(d, "release")
            with urllib.request.urlopen(SOURCE % tag, timeout=30) as r, open(archive, "wb") as f:
                shutil.copyfileobj(r, f)
            os.mkdir(folder)
            return subprocess.run(["sh", os.path.join(unpack(archive, folder), "install.sh")]).returncode
    except (OSError, ValueError, KeyError, tarfile.TarError) as e:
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
