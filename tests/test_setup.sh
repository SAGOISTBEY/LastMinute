#!/usr/bin/env bash
# Dry-run regression tests for setup.sh across Linux distribution families.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SETUP="$ROOT/setup.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Help output
"$SETUP" --help | grep -q -- '--dry-run'
echo "ok: --help works"

check_distro() {
    local name="$1" os_content="$2" expect_family="$3" expect_cmd="$4"
    local osf="$tmp/$name.os"
    printf '%s\n' "$os_content" > "$osf"
    local out
    out=$("$SETUP" --dry-run --yes --os-release "$osf")
    echo "$out" | grep -q "family: $expect_family" || {
        echo "FAIL ($name): expected family '$expect_family', got:" >&2
        echo "$out" >&2
        exit 1
    }
    if [ -n "$expect_cmd" ]; then
        echo "$out" | grep -q "$expect_cmd" || {
            echo "FAIL ($name): expected command fragment '$expect_cmd', got:" >&2
            echo "$out" >&2
            exit 1
        }
    fi
    echo "ok: $name detected as $expect_family"
}

check_distro "cachyos" $'ID=cachyos\nID_LIKE=arch\nPRETTY_NAME="CachyOS Linux"' "arch" "pacman -S --noconfirm --needed"
check_distro "cachyos-qt6-wayland" $'ID=cachyos\nID_LIKE=arch\nPRETTY_NAME="CachyOS Linux"' "arch" "qt6-wayland"
check_distro "ubuntu"  $'ID=ubuntu\nID_LIKE=debian\nPRETTY_NAME="Ubuntu 24.04 LTS"' "ubuntu" "apt-get install -y --no-install-recommends"
check_distro "debian"  $'ID=debian\nPRETTY_NAME="Debian GNU/Linux 13"' "debian" "python3-pyside6.qtquick"
check_distro "debian-norecommends" $'ID=debian\nPRETTY_NAME="Debian GNU/Linux 13"' "debian" "apt-get install -y --no-install-recommends"
check_distro "fedora"  $'ID=fedora\nPRETTY_NAME="Fedora Linux 41"' "fedora" "dnf install -y"
check_distro "opensuse" $'ID=opensuse-tumbleweed\nID_LIKE="opensuse suse"\nPRETTY_NAME="openSUSE Tumbleweed"' "opensuse" "zypper -n install"
check_distro "unknown" $'ID=weirdos\nPRETTY_NAME="WeirdOS 1.0"' "unknown" ""

# os-release must never execute shell substitutions (no eval)
pwn="$tmp/pwned"
osf="$tmp/inject.os"
printf 'ID=arch\nPRETTY_NAME="$(touch %s)Arch"\n' "$pwn" > "$osf"
"$SETUP" --dry-run --yes --os-release "$osf" >/dev/null
if [ -e "$pwn" ]; then
    echo "FAIL: os-release parser executed command substitution!" >&2
    exit 1
fi
echo "ok: os-release parser does not execute shell code"

# Piped run without --yes and without a controlling TTY must exit cleanly
out=$(python3 - "$SETUP" "$tmp/cachyos.os" <<'PY'
import subprocess, sys
setup, osf = sys.argv[1], sys.argv[2]
with open(setup, "rb") as f:
    p = subprocess.run(
        ["bash", "-s", "--", "--os-release", osf],
        stdin=f,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        text=True,
    )
if p.returncode == 0:
    sys.stderr.write("FAIL: expected non-zero exit without --yes or TTY\n")
    sys.exit(1)
print(p.stdout, end="")
PY
)
echo "$out" | grep -q "Non-interactive shell without --yes" || {
    echo "FAIL: missing friendly non-interactive message, got:" >&2
    echo "$out" >&2
    exit 1
}
if echo "$out" | grep -q "/dev/tty: No such device"; then
    echo "FAIL: hit /dev/tty error in non-TTY pipe:" >&2
    echo "$out" >&2
    exit 1
fi
echo "ok: non-TTY pipe without --yes fails cleanly"

# install.sh wrapper quoting keeps double quotes and escapes metacharacters
python3 - "$ROOT/install.sh" <<'PY'
import re, subprocess, sys
src = open(sys.argv[1]).read()
m = re.search(r"esc_dq\(\) \{.*?\n\}", src, re.S)
assert m, "esc_dq helper missing from install.sh"
out = subprocess.check_output(
    ["sh", "-c", m.group(0) + '\nprintf "%s" "$(esc_dq "$1")"', "--", 'a"b$c`d\\e'],
    text=True,
)
assert out == r'a\"b\$c\`d\\e', f"unexpected esc_dq output: {out!r}"
PY
echo "ok: install.sh escapes wrapper metacharacters"

# the Exec line must be readable for desktops and give back the same path
python3 - "$ROOT/install.sh" <<'PY'
import re, subprocess, sys
from gi.repository import GLib
src = open(sys.argv[1]).read()
helpers = "\n".join(re.search(name + r"\(\) \{.*?\n\}", src, re.S).group(0) for name in ("esc_dq", "esc_desktop_exec"))
for path in ("/h/a b/x", "/h/a$b/x", "/h/a`b/x", '/h/a"b/x', "/h/a\\b/x", "/h/50%/x"):
    line = subprocess.check_output(["sh", "-c", helpers + '\nprintf "%s" "$(esc_desktop_exec "$1")"', "--", path], text=True)
    data = f'[Desktop Entry]\nExec="{line}"\n'
    entry = GLib.KeyFile()
    entry.load_from_data(data, len(data.encode()), GLib.KeyFileFlags.NONE)
    got = GLib.shell_parse_argv(entry.get_string("Desktop Entry", "Exec"))[1][0].replace("%%", "%")
    assert got == path, f"{path} -> {got}"
PY
echo "ok: install.sh writes a valid Exec line"

out=$("$SETUP" --dry-run --yes --os-release "$tmp/debian.os")
for need in qt6-wayland va-driver-all; do
    echo "$out" | grep -q " $need " || { echo "FAIL: Debian installs without $need" >&2; exit 1; }
done
echo "ok: Debian gets the Wayland and VA-API packages"

# --check inside repo runs install.sh --check cleanly
out=$("$SETUP" --check)
echo "$out" | grep -q "All required dependencies are present." || {
    echo "FAIL: setup.sh --check did not report OK:" >&2
    echo "$out" >&2
    exit 1
}
echo "ok: setup.sh --check passed"

echo "ALL OK"
