#!/bin/bash
# Installs LastMinute and uses it in a virtual X11 session: real key press, real clip.
# Needs: Xvfb xdotool ffmpeg pulseaudio. Meant for containers, see distros.sh
set -u
cd "$(dirname "$0")/.."
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-$(mktemp -d)} QT_QUICK_BACKEND=software XDG_SESSION_TYPE=x11
unset WAYLAND_DISPLAY
fail() { echo "FAILED: $1"; tail -20 /tmp/app.log 2>/dev/null; exit 1; }
sh install.sh || fail install
python=~/.local/share/lastminute-app/venv/bin/python; [ -x "$python" ] || python=python3
QT_QPA_PLATFORM=offscreen dbus-run-session "$python" tests/test_ui.py 2>&1 | tail -4 | cut -c1-200
[ "${PIPESTATUS[0]}" = 0 ] || fail interface
PATH="$(dirname "$(command -v "$python")"):$PATH" dbus-run-session "$python" tests/test_cli.py 2>&1 | tail -3 | cut -c1-300
[ "${PIPESTATUS[0]}" = 0 ] || fail commands
dbus-run-session "$python" tests/test_portal.py || fail portal
for extra in tests/test_bugs.py tests/test_mp4.py tests/test_engine_advanced.py tests/test_pointer.py tests/test_denoise.py; do
    if [ -f "$extra" ]; then
        "$python" "$extra" || fail "$(basename "$extra")"
    fi
done
pulseaudio --daemonize --exit-idle-time=-1 --load="module-native-protocol-unix" --load="module-null-sink" -n 2>/dev/null
[ -e /lock ] && exec 9>>/lock && flock 9          # one container after the other
python3 tests/test_engine.py 2>&1 | tail -6 | cut -c1-150
engine=${PIPESTATUS[0]}
python3 tests/test_saving.py 2>&1 | tail -6 | cut -c1-150
saving=${PIPESTATUS[0]}; exec 9>&-
[ "$saving" = 0 ] || fail saving
[ "$engine" = 0 ] || fail engine
Xvfb :77 -noreset -screen 0 1920x1080x24 >/dev/null 2>&1 & xvfb=$!
export DISPLAY=:77; sleep 2
app=~/.local/bin/lastminute
ready() {                         # how long the start takes depends on the computer
    for i in $(seq 60); do
        "$app" --status 2>/dev/null | grep -q '^recording' && { echo "recording after $i tries"; sleep 1; return; }
        sleep 0.5
    done
    fail "the app does not record"
}
dbus-run-session "$app" --hidden >/tmp/app.log 2>&1 &
ready
visible() { xdotool search --onlyvisible --name '^LastMinute$' 2>/dev/null | wc -l; }
[ "$(visible)" = 0 ] || fail "bar is open too early"
xdotool key alt+z; sleep 2
[ "$(visible)" -ge 1 ] || fail "Alt+Z did not open the bar"
eval "$(xdotool search --onlyvisible --name '^LastMinute$' getwindowgeometry --shell | tail -5)"
[ "$X" -ge 0 ] && [ $((X + WIDTH)) -le "$(xdotool getdisplaygeometry | cut -d' ' -f1)" ] || fail "the bar is wider than the screen: $X $WIDTH"
xdotool key alt+z; sleep 1
[ "$(visible)" = 0 ] || fail "Alt+Z did not close the bar"
xdotool key alt+z; sleep 2
# no window manager gives the bar the focus here: its keys are grabbed
xdotool key Down; sleep 0.5; xdotool key Up; sleep 0.5
xdotool key Return; sleep 4
clip=$(find ~ -name 'LastMinute_*.mp4' 2>/dev/null | head -1)
[ -n "$clip" ] || fail "Enter did not save a clip"
ffprobe -v error -show_entries stream=codec_name,width,height,duration -of csv=p=0 "$clip"
want=$(xdotool getdisplaygeometry | tr ' ' ,)
ffprobe -v error -select_streams v -show_entries stream=width,height -of csv=p=0 "$clip" | grep -q "^$want" \
    || fail "clip is not as large as the screen ($want)"
"$app" --quit; sleep 2
mkdir -p ~/.config/lastminute
echo '{"key_bar": "Ctrl+Shift+R", "key_save": "F9"}' > ~/.config/lastminute/config.json
# Works with other keyboard layouts? Keycode 27 is R on a US keyboard
layout() {
    setxkbmap "$1"; sleep 0.5
    python3 -c 'import ctypes, sys
x = ctypes.CDLL("libX11.so.6"); x.XOpenDisplay.restype = ctypes.c_void_p; d = ctypes.c_void_p(x.XOpenDisplay(None))
assert x.XkbLockGroup(d, 0x100, int(sys.argv[1])); x.XSync(d, 0)' "$2"
    sleep 0.5
    for want in 1 0; do
        xdotool keydown 37 keydown 50 key 27 keyup 50 keyup 37; sleep 1.5
        [ "$(visible)" -ge 1 ] && now=1 || now=0
        [ "$now" = $want ] || fail "the hotkey does not work with the layout $1, group $2"
    done
}
for start in ru ru,us; do             # the app starts with a layout without Latin letters
    setxkbmap $start; [ "$(setxkbmap -query | sed -n "s/^layout: *//p")" = $start ] || fail "layout $start"
    dbus-run-session "$app" --hidden >>/tmp/app.log 2>&1 &
    ready
    layout $start 0
    [ $start = ru ] || layout ru,us 1
    "$app" --quit; sleep 2
done
setxkbmap us
dbus-run-session "$app" --hidden >>/tmp/app.log 2>&1 &
ready
layout ru 0; layout us,ru 1; layout us 0       # switched while it runs
xdotool key alt+z; sleep 1.5
[ "$(visible)" = 0 ] || fail "the old hotkey still works"
xdotool key ctrl+shift+r; sleep 1.5
[ "$(visible)" -ge 1 ] || fail "the own hotkey did not open the bar"
xdotool key Escape; sleep 1
[ "$(visible)" = 0 ] || fail "Escape did not close the bar"
xdotool key F9; sleep 4
[ "$(find ~ -name 'LastMinute_*.mp4' | wc -l)" = 2 ] || fail "the save key did not save"
"$app" --quit; sleep 2
grep -E 'Error|error|Traceback|Fatal' /tmp/app.log && fail "errors in the log"
pgrep -f 'lastminute-app/run.py' >/dev/null && fail "did not quit"
kill $xvfb
sh install.sh --uninstall && [ ! -e "$app" ] && [ -e "$clip" ] || fail uninstall
echo "ALL OK"
