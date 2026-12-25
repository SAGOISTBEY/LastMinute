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
check_distro "ubuntu"  $'ID=ubuntu\nID_LIKE=debian\nPRETTY_NAME="Ubuntu 24.04 LTS"' "ubuntu" "apt-get install -y"
check_distro "debian"  $'ID=debian\nPRETTY_NAME="Debian GNU/Linux 13"' "debian" "python3-pyside6.qtquick"
check_distro "fedora"  $'ID=fedora\nPRETTY_NAME="Fedora Linux 41"' "fedora" "dnf install -y"
check_distro "opensuse" $'ID=opensuse-tumbleweed\nID_LIKE="opensuse suse"\nPRETTY_NAME="openSUSE Tumbleweed"' "opensuse" "zypper -n install"
check_distro "unknown" $'ID=weirdos\nPRETTY_NAME="WeirdOS 1.0"' "unknown" ""

# --check inside repo runs install.sh --check cleanly
out=$("$SETUP" --check)
echo "$out" | grep -q "All required dependencies are present." || {
    echo "FAIL: setup.sh --check did not report OK:" >&2
    echo "$out" >&2
    exit 1
}
echo "ok: setup.sh --check passed"

echo "ALL OK"
