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
for extra in tests/test_bugs.py tests/test_mp4.py tests/test_engine_advanced.py tests/test_desktops.py; do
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
Xvfb :77 -screen 0 1920x1080x24 >/dev/null 2>&1 & xvfb=$!
export DISPLAY=:77; sleep 2
app=~/.local/bin/lastminute
dbus-run-session "$app" --hidden >/tmp/app.log 2>&1 & 
sleep 8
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
dbus-run-session "$app" --hidden >>/tmp/app.log 2>&1 &
sleep 6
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
