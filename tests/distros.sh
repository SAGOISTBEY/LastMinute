#!/bin/bash
# Runs x11_test.sh in containers: tests/distros.sh [ubuntu debian arch opensuse]
set -u
cd "$(dirname "$0")/.."
command -v podman >/dev/null 2>&1 || { echo "Missing: podman" >&2; exit 1; }
distros=("$@")
[ "${#distros[@]}" -eq 0 ] && distros=(ubuntu debian arch opensuse)
for d in "${distros[@]}"; do
    case "$d" in
        ubuntu|debian|arch|opensuse) ;;
        *) echo "Unknown distribution: $d" >&2; exit 2 ;;
    esac
done
test="xvfb x11-xkb-utils xdotool ffmpeg pulseaudio dbus procps findutils"
deb="python3-gi gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav gstreamer1.0-pipewire gstreamer1.0-pulseaudio"
qt="python3-venv python3-pip libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libdbus-1-3 libfontconfig1"
apt="export DEBIAN_FRONTEND=noninteractive; apt-get update -q && apt-get install -qy --no-install-recommends"
run() {
    case $1 in
        ubuntu)   image=docker.io/library/ubuntu:24.04; setup="$apt $deb $qt $test" ;;
        debian)   image=docker.io/library/debian:13; setup="$apt $deb python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtnetwork qml6-module-qtquick-window qml6-module-qtquick-layouts $test" ;;
        arch)     image=docker.io/library/archlinux:latest; setup="pacman -Syu --noconfirm --needed python pyside6 python-gobject gst-plugins-base gst-plugins-good gst-plugins-bad gst-plugins-ugly gst-libav gst-plugin-pipewire layer-shell-qt rnnoise xorg-server-xvfb xorg-setxkbmap xdotool ffmpeg pulseaudio dbus procps-ng" ;;
        opensuse) image=registry.opensuse.org/opensuse/tumbleweed:latest; setup="zypper -n install --no-recommends python3 python3-pyside6 python3-gobject python3-gobject-Gdk gstreamer-plugins-base gstreamer-plugins-good gstreamer-plugins-bad gstreamer-plugins-ugly gstreamer-plugins-libav gstreamer-plugin-pipewire typelib-1_0-GstApp-1_0 typelib-1_0-GstVideo-1_0 librnnoise0 xorg-x11-server-Xvfb setxkbmap xdotool ffmpeg pulseaudio dbus-1 dbus-1-daemon procps findutils shadow" ;;
        *)        echo "Unknown distribution: $1" >&2; return 2 ;;
    esac
    podman run --rm --security-opt label=disable -v "$PWD:/src:ro" -v "$lock:/lock" "$image" bash -c "
        ($setup) >/tmp/setup.log 2>&1 || { echo 'SETUP FAILED'; tail -15 /tmp/setup.log; exit 1; }
        useradd -m tester; cp -r /src /home/tester/src; chown -R tester /home/tester
        su tester -c 'bash ~/src/tests/x11_test.sh'"
}
# the engine test measures frame rates: only one at a time (see x11_test.sh)
lock=$(mktemp); chmod 666 "$lock"; trap 'rm -f "$lock"' EXIT
pids=()
names=()
for d in "${distros[@]}"; do
    (set -o pipefail; run "$d" 2>&1 | sed "s/^/[$d] /") &
    pids+=($!)
    names+=("$d")
done
failed=0
for i in "${!pids[@]}"; do
    if ! wait "${pids[$i]}"; then
        echo "[${names[$i]}] FAILED" >&2
        failed=1
    fi
done
exit "$failed"
