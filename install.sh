#!/bin/sh
# Installs LastMinute for the current user (no root needed).
# Options: --check (verify dependencies only), --uninstall (remove app, keep clips/settings).
set -eu
data="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$data/lastminute-app"
bin="$HOME/.local/bin/lastminute"
desktop="$data/applications/lastminute.desktop"
here="$(cd "$(dirname "$0")" && pwd)"
version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/lastminute/__init__.py" 2>/dev/null || true; }
check_only=0
case "${1:-}" in
    "") ;;
    --check) check_only=1 ;;
    --uninstall)
        if [ -x "$bin" ]; then "$bin" --quit 2>/dev/null || true; fi
        rm -rf "$dest"
        rm -f "$bin" "$desktop" "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/lastminute.desktop"
        echo "LastMinute removed. Your clips and settings were kept."
        exit 0
        ;;
    *)
        echo "Usage: $0 [--check | --uninstall]" >&2
        exit 2
        ;;
esac

distro_hint() {
    if [ -r /etc/os-release ]; then
        id=$(. /etc/os-release && printf '%s %s' "${ID:-}" "${ID_LIKE:-}")
        case " $id " in
            *" arch "*|*" cachyos "*|*" endeavouros "*|*" manjaro "*)
                echo "Hint (Arch/CachyOS): see the Arch section in README.md (add gst-plugin-va for AMD/Intel VA-API)." ;;
            *" fedora "*|*" rhel "*)
                echo "Hint (Fedora): see the Fedora section in README.md (RPM Fusion provides x264enc/ffmpeg)." ;;
            *" ubuntu "*|*" linuxmint "*|*" pop "*)
                echo "Hint (Ubuntu/Mint/Pop!_OS): see the Ubuntu section in README.md." ;;
            *" debian "*)
                echo "Hint (Debian): see the Debian 13 section in README.md." ;;
            *" opensuse "*|*" suse "*)
                echo "Hint (openSUSE): see the openSUSE Tumbleweed section in README.md." ;;
            *)
                echo "The README lists the packages for your distribution." ;;
        esac
    else
        echo "The README lists the packages for your distribution."
    fi
}

fail() {
    echo "$1" >&2
    distro_hint >&2
    exit 1
}
[ "$here" != "$dest" ] || fail "LastMinute is already installed. To update it: $bin --update"
command -v python3 >/dev/null || fail "Missing: python3"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail "Python 3.9 or newer is needed"
python3 - <<'PY' || fail "Install the missing parts first."
import sys
try:
    import gi
    for lib in ("Gst", "GstApp", "GstVideo"):
        gi.require_version(lib, "1.0")
    from gi.repository import Gst, GstApp, GstVideo
except (ImportError, ValueError) as e:
    sys.exit("Missing: PyGObject with GStreamer (%s)" % e)
Gst.init(None)
find = Gst.ElementFactory.find
missing = [e for e in ("h264parse", "mp4mux", "appsrc", "videoconvert", "videoscale", "audiomixer", "volume") if not find(e)]
hw_encs = ("vah264enc", "vah264lpenc", "nvh264enc", "vaapih264enc")
sw_encs = ("x264enc", "openh264enc")
if not any(map(find, hw_encs + sw_encs)):
    missing.append("an H.264 encoder, e.g. x264enc or openh264enc")
if not find("pipewiresrc") and not find("ximagesrc"):
    missing.append("pipewiresrc (Wayland) or ximagesrc (X11)")
if missing:
    sys.exit("Missing in GStreamer: " + ", ".join(missing))
if not any(map(find, hw_encs)):
    print("Note: no hardware H.264 encoder found (vah264enc/nvh264enc); software encoding will be used")
if not any(map(find, ("fdkaacenc", "avenc_aac", "voaacenc", "opusenc"))):
    print("Note: no AAC/Opus audio encoder found; recording will have no sound")
if not any(map(find, ("vah264dec", "avdec_h264", "openh264dec", "nvh264dec"))):
    print("Note: no H.264 decoder found; only the original resolution can be saved")
for e, why in (("pipewiresrc", "recording on Wayland"), ("pulsesrc", "sound")):
    if not find(e):
        print("Note: %s is missing, no %s" % (e, why))
PY

check='import PySide6.QtQuick, PySide6.QtWidgets, PySide6.QtNetwork, shiboken6'
if [ "$check_only" = 1 ]; then
    if python3 -c "$check" 2>/dev/null; then
        echo "OK: system PySide6 is available."
    elif [ -x "$dest/venv/bin/python3" ] && "$dest/venv/bin/python3" -c "$check" 2>/dev/null; then
        echo "OK: PySide6 is available in $dest/venv."
    else
        echo "Note: PySide6 is not installed yet; ./install.sh will install PySide6-Essentials into a local venv."
    fi
    echo "All required dependencies are present."
    exit 0
fi

old="$(version "$dest")"
mkdir -p "$dest" "$(dirname "$bin")" "$(dirname "$desktop")"
python=python3
if ! python3 -c "$check" 2>/dev/null; then
    python="$dest/venv/bin/python3"
    if ! "$python" -c "$check" 2>/dev/null; then
        echo "PySide6 is not installed, downloading it from PyPI (only for LastMinute) ..."
        python3 -m venv --clear --system-site-packages "$dest/venv" || fail "Missing: python3-venv"
        "$python" -m pip install --quiet --disable-pip-version-check PySide6-Essentials \
            || fail "PySide6 could not be installed"
    fi
fi
rm -rf "$dest/lastminute"
cp -r "$here/lastminute" "$here/run.py" "$here/install.sh" "$dest/"
find "$dest/lastminute" -name __pycache__ -type d -prune -exec rm -rf {} +
esc_dq() {
    printf '%s' "$1" | sed 's/[\\"`$]/\\&/g'
}
esc_desktop_exec() {
    # escaped twice: for the quotes of Exec, then as a string of a .desktop file
    esc_dq "$1" | sed 's/\\/\\\\/g; s/%/%%/g'
}
cat > "$bin" <<SH
#!/bin/sh
exec "$(esc_dq "$python")" "$(esc_dq "$dest/run.py")" "\$@"
SH
chmod +x "$bin"
cat > "$desktop" <<DESK
[Desktop Entry]
Type=Application
Name=LastMinute
Comment=Save the last minute of your screen
Comment[de]=Die letzte Minute deines Bildschirms speichern
Comment[tr]=Ekranının son dakikasını kaydet
Icon=$dest/lastminute/ui/lastminute.png
Exec="$(esc_desktop_exec "$bin")"
Categories=AudioVideo;Recorder;
DESK
new="$(version "$dest")"
if [ -z "$old" ]; then echo "Installed LastMinute $new."
elif [ "$old" = "$new" ]; then echo "LastMinute $new was installed again."
else echo "Updated LastMinute $old -> $new."
fi
# a running app would go on with the old version; --quit waits for clips being saved
if "$bin" --quit 2>/dev/null; then
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        if command -v setsid >/dev/null; then setsid "$bin" --hidden >/dev/null 2>&1 &
        else "$bin" --hidden >/dev/null 2>&1 &
        fi
        echo "LastMinute was restarted (the buffer starts again)."
    else
        echo "LastMinute was closed, please start it again."
    fi
else
    echo "Start LastMinute from the menu or with: $bin"
fi
