#!/usr/bin/env bash
# One-command installer for LastMinute (dependencies + user-local install).
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash
#   # Optional flags:
#   #   bash -s -- --check | --yes | --no-deps | --uninstall | --ref <ref> | --dir <dir> | --dry-run
set -euo pipefail

REPO_URL="${LASTMINUTE_REPO_URL:-https://github.com/SAGOISTBEY/LastMinute.git}"
REF="main"
SRC_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/lastminute-src"
OS_RELEASE="/etc/os-release"
CHECK_ONLY=0
ASSUME_YES=0
NO_DEPS=0
UNINSTALL=0
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage: setup.sh [OPTIONS]

Installs system dependencies for your Linux distribution and sets up LastMinute
for the current user (~/.local/bin/lastminute).

Options:
  --check             Verify dependencies and desktop environment only
  -y, --yes           Install system packages without prompting
  --no-deps           Skip system package installation
  --uninstall         Remove LastMinute (keeps clips and settings)
  --ref <git-ref>     Git branch or tag to clone (default: main)
  --dir <path>        Directory to clone/update LastMinute source
  --os-release <path> Path to os-release file (for testing)
  --dry-run           Print planned commands without making changes
  -h, --help          Show this help message
EOF
}

# Everything runs from main() at the very end: with curl | bash, a download that
# stops halfway does nothing, and no command can swallow the rest of this script.
main() {
while [ "$#" -gt 0 ]; do
    case "$1" in
        --check) CHECK_ONLY=1 ;;
        -y|--yes) ASSUME_YES=1 ;;
        --no-deps) NO_DEPS=1 ;;
        --uninstall) UNINSTALL=1 ;;
        --ref) shift; [ "$#" -gt 0 ] || { echo "Missing value for --ref" >&2; exit 2; }; REF="$1" ;;
        --dir) shift; [ "$#" -gt 0 ] || { echo "Missing value for --dir" >&2; exit 2; }; SRC_DIR="$1" ;;
        --os-release) shift; [ "$#" -gt 0 ] || { echo "Missing value for --os-release" >&2; exit 2; }; OS_RELEASE="$1" ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

say() { printf '%s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*" >&2; }

detect_distro() {
    DISTRO_FAMILY="unknown"
    DISTRO_LABEL="Unknown Linux"
    if [ ! -r "$OS_RELEASE" ]; then
        return
    fi
    local id="" id_like="" pretty="" line k v
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        case "$line" in
            ID=*|ID_LIKE=*|PRETTY_NAME=*)
                k="${line%%=*}"
                v="${line#*=}"
                case "$v" in
                    \"*\") v="${v#\"}"; v="${v%\"}" ;;
                    \'*\') v="${v#\'}"; v="${v%\'}" ;;
                esac
                case "$k" in
                    ID) id="$v" ;;
                    ID_LIKE) id_like="$v" ;;
                    PRETTY_NAME) pretty="$v" ;;
                esac
                ;;
        esac
    done < "$OS_RELEASE"
    pretty="${pretty:-$id}"
    DISTRO_LABEL="${pretty:-Unknown Linux}"
    local tokens=" ${id} ${id_like} "
    case "$tokens" in
        *" arch "*|*" cachyos "*|*" endeavouros "*|*" manjaro "*)
            DISTRO_FAMILY="arch" ;;
        *" debian "*)
            if [ "$id" = "ubuntu" ] || [ "$id" = "linuxmint" ] || [ "$id" = "pop" ]; then
                DISTRO_FAMILY="ubuntu"
            else
                DISTRO_FAMILY="debian"
            fi ;;
        *" ubuntu "*|*" linuxmint "*|*" pop "*)
            DISTRO_FAMILY="ubuntu" ;;
        *" fedora "*|*" rhel "*)
            DISTRO_FAMILY="fedora" ;;
        *" opensuse"*|*" suse "*)
            DISTRO_FAMILY="opensuse" ;;
        *)
            DISTRO_FAMILY="unknown" ;;
    esac
}

rpmfusion_enabled() {
    if ! command -v dnf >/dev/null 2>&1; then
        return 1
    fi
    dnf repolist --enabled 2>/dev/null | grep -i 'rpmfusion-free' >/dev/null
}

has_tty() {
    ( : </dev/tty ) 2>/dev/null
}

build_pkg_cmd() {
    PKG_CMD=""
    PKG_NOTE=""
    PKG_UPDATE_ARGS=()
    PKG_ARGS=()
    local sudo_cmd=()
    local sudo_prefix=""
    if [ "$(id -u)" -ne 0 ]; then
        if command -v sudo >/dev/null 2>&1; then
            sudo_cmd=(sudo)
            sudo_prefix="sudo "
        else
            PKG_NOTE="Run as root or install sudo to install system packages automatically."
            return
        fi
    fi
    case "$DISTRO_FAMILY" in
        arch)
            local flags=(--needed)
            [ "$ASSUME_YES" = 1 ] && flags=(--noconfirm --needed)
            local pkgs=(git pyside6 python-gobject gst-plugins-base gst-plugins-good gst-plugins-bad gst-plugins-ugly gst-libav gst-plugin-pipewire layer-shell-qt qt6-wayland rnnoise)
            PKG_ARGS=("${sudo_cmd[@]}" pacman -S "${flags[@]}" "${pkgs[@]}")
            PKG_CMD="${sudo_prefix}pacman -S ${flags[*]} ${pkgs[*]}"
            if compgen -G "/dev/dri/renderD*" >/dev/null 2>&1; then
                PKG_NOTE="Tip: for AMD/Intel VA-API hardware encoding, also install gst-plugin-va."
            fi
            ;;
        # without recommended packages, so the useful ones are listed: va-driver-all is for
        # hardware encoding, without qt6-wayland Qt would run through XWayland
        ubuntu)
            local pkgs=(git python3-gi python3-venv python3-pip gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav gstreamer1.0-pipewire gstreamer1.0-pulseaudio libxcb-cursor0 va-driver-all)
            PKG_UPDATE_ARGS=("${sudo_cmd[@]}" apt-get update)
            PKG_ARGS=("${sudo_cmd[@]}" apt-get install -y --no-install-recommends "${pkgs[@]}")
            PKG_CMD="${sudo_prefix}apt-get update && ${sudo_prefix}apt-get install -y --no-install-recommends ${pkgs[*]}"
            ;;
        debian)
            local pkgs=(git python3-gi python3-venv python3-pip gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav gstreamer1.0-pipewire gstreamer1.0-pulseaudio libxcb-cursor0 va-driver-all qt6-wayland python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtnetwork qml6-module-qtquick-window qml6-module-qtquick-layouts)
            PKG_UPDATE_ARGS=("${sudo_cmd[@]}" apt-get update)
            PKG_ARGS=("${sudo_cmd[@]}" apt-get install -y --no-install-recommends "${pkgs[@]}")
            PKG_CMD="${sudo_prefix}apt-get update && ${sudo_prefix}apt-get install -y --no-install-recommends ${pkgs[*]}"
            ;;
        fedora)
            local pkgs=(git python3-pyside6 python3-gobject pipewire-gstreamer layer-shell-qt gstreamer1-plugins-base gstreamer1-plugins-good gstreamer1-plugins-bad-free gstreamer1-plugins-ugly-free gstreamer1-plugin-openh264 rnnoise)
            if rpmfusion_enabled; then
                pkgs+=(gstreamer1-plugins-bad-freeworld gstreamer1-plugins-ugly gstreamer1-plugin-libav)
            else
                PKG_NOTE="Tip: enable RPM Fusion to get x264enc and ffmpeg (stock Fedora ships openh264enc)."
            fi
            PKG_ARGS=("${sudo_cmd[@]}" dnf install -y "${pkgs[@]}")
            PKG_CMD="${sudo_prefix}dnf install -y ${pkgs[*]}"
            ;;
        opensuse)
            local flags=()
            local flag_str=""
            if [ "$ASSUME_YES" = 1 ]; then
                flags=(-n)
                flag_str="-n "
            fi
            local pkgs=(git python3-pyside6 python3-gobject gstreamer-plugins-base gstreamer-plugins-good gstreamer-plugins-bad gstreamer-plugins-ugly gstreamer-plugins-libav gstreamer-plugin-pipewire typelib-1_0-GstApp-1_0 typelib-1_0-GstVideo-1_0 librnnoise0)
            PKG_ARGS=("${sudo_cmd[@]}" zypper "${flags[@]}" install "${pkgs[@]}")
            PKG_CMD="${sudo_prefix}zypper ${flag_str}install ${pkgs[*]}"
            ;;
        *)
            PKG_NOTE="Unsupported/unknown distribution ($DISTRO_LABEL). See README.md for required packages."
            ;;
    esac
}

run_pkg_install() {
    if [ "${#PKG_UPDATE_ARGS[@]}" -gt 0 ]; then
        "${PKG_UPDATE_ARGS[@]}"
    fi
    "${PKG_ARGS[@]}"
}

confirm_and_run() {
    say "Will run: $PKG_CMD"
    if [ "$DRY_RUN" = 1 ]; then
        return 0
    fi
    if [ "$ASSUME_YES" != 1 ]; then
        local reply=""
        if [ -t 0 ]; then
            read -r -p "Proceed with installing system packages? [y/N] " reply
        elif has_tty; then
            read -r -p "Proceed with installing system packages? [y/N] " reply </dev/tty
        else
            say "Non-interactive shell without --yes. Re-run with: bash -s -- --yes (or --no-deps)."
            exit 1
        fi
        case "$reply" in
            [yY]|[yY][eE][sS]) ;;
            *) say "Skipped system package installation."; return 0 ;;
        esac
    fi
    if [ "$DISTRO_FAMILY" = "ubuntu" ] || [ "$DISTRO_FAMILY" = "debian" ]; then
        export DEBIAN_FRONTEND=noninteractive
    fi
    # stdin may be this script (curl | bash): package managers must ask the terminal
    if [ "$ASSUME_YES" = 1 ]; then
        run_pkg_install </dev/null
    elif has_tty; then
        run_pkg_install </dev/tty
    else
        run_pkg_install
    fi
}

find_source_dir() {
    local here=""
    if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
        here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    fi
    if [ -n "$here" ] && [ -f "$here/install.sh" ] && [ -f "$here/lastminute/__init__.py" ]; then
        printf '%s\n' "$here"
        return 0
    fi
    if [ -f "$PWD/install.sh" ] && [ -f "$PWD/lastminute/__init__.py" ]; then
        printf '%s\n' "$PWD"
        return 0
    fi
    return 1
}

# prints the folder, so every message has to go to stderr
fetch_source() {
    if [ "$DRY_RUN" = 1 ]; then
        say "Would clone $REPO_URL (ref: $REF) into $SRC_DIR" >&2
        printf '%s\n' "$SRC_DIR"
        return 0
    fi
    command -v git >/dev/null 2>&1 || { warn "git is required to clone LastMinute."; exit 1; }
    if [ -d "$SRC_DIR/.git" ]; then
        say "Updating existing source checkout in $SRC_DIR ..." >&2
        git -C "$SRC_DIR" fetch --depth 1 origin "$REF" >&2
        git -C "$SRC_DIR" checkout --force FETCH_HEAD >&2
    else
        say "Cloning LastMinute ($REF) into $SRC_DIR ..." >&2
        mkdir -p "$(dirname "$SRC_DIR")"
        git clone --depth 1 --branch "$REF" "$REPO_URL" "$SRC_DIR" >&2
    fi
    printf '%s\n' "$SRC_DIR"
}

detect_distro
say "LastMinute setup — detected: $DISTRO_LABEL (family: $DISTRO_FAMILY)"

if [ "$UNINSTALL" = 1 ]; then
    src=""
    if src="$(find_source_dir)"; then
        [ "$DRY_RUN" = 1 ] && { say "Would run: sh \"$src/install.sh\" --uninstall"; exit 0; }
        exec sh "$src/install.sh" --uninstall
    fi
    bin="$HOME/.local/bin/lastminute"
    if [ "$DRY_RUN" = 1 ]; then
        say "Would remove LastMinute from ~/.local/share/lastminute-app and $bin"
        exit 0
    fi
    [ -x "$bin" ] && "$bin" --quit 2>/dev/null || true
    rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/lastminute-app" "$bin" \
        "${XDG_DATA_HOME:-$HOME/.local/share}/applications/lastminute.desktop" \
        "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/lastminute.desktop"
    say "LastMinute removed. Your clips and settings were kept."
    exit 0
fi

build_pkg_cmd

if [ "$CHECK_ONLY" = 1 ]; then
    [ -n "$PKG_CMD" ] && say "Package command: $PKG_CMD"
    [ -n "$PKG_NOTE" ] && say "$PKG_NOTE"
    if src="$(find_source_dir)"; then
        exec sh "$src/install.sh" --check
    fi
    if [ "$DRY_RUN" = 1 ]; then
        say "Would clone source and run install.sh --check"
        exit 0
    fi
    src="$(fetch_source)"
    exec sh "$src/install.sh" --check
fi

if [ "$NO_DEPS" = 0 ]; then
    if [ "${#PKG_ARGS[@]}" -gt 0 ]; then
        confirm_and_run
    fi
    [ -n "$PKG_NOTE" ] && say "$PKG_NOTE"
fi

if src="$(find_source_dir)"; then
    :
else
    src="$(fetch_source)"
fi

if [ "$DRY_RUN" = 1 ]; then
    say "Would run: sh \"$src/install.sh\""
    exit 0
fi

sh "$src/install.sh"

bin="$HOME/.local/bin/lastminute"
if [ -x "$bin" ]; then
    ver="$("$bin" --version 2>/dev/null || true)"
    [ -n "$ver" ] && say "Verified version: $ver"
fi
case ":${PATH:-}:" in
    *":$HOME/.local/bin:"*) ;;
    *) say "Note: $HOME/.local/bin is not in your PATH. Add it or launch with: $bin" ;;
esac
}

main "$@"
