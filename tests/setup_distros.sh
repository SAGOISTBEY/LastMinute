#!/bin/bash
# The one-line installer in clean containers, like curl | bash:
# tests/setup_distros.sh [ubuntu debian arch opensuse fedora]
set -u
cd "$(dirname "$0")/.."
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
git clone -q --bare . "$work/repo.git" && git -C "$work/repo.git" branch -f main HEAD 2>/dev/null
git -C "$work/repo.git" symbolic-ref HEAD refs/heads/main
cp setup.sh "$work/setup.sh"; chmod -R a+rX "$work"
cat > "$work/terminal.py" <<'PY'
# Like a person at a terminal: answers when it is asked, and only then
import os, pty, re, sys
pid, fd = pty.fork()
if pid == 0:
    os.execvp("bash", ["bash", "-c", "cat /work/setup.sh | bash"])
new = b""
while True:
    try:
        data = os.read(fd, 4096)
    except OSError:                # the end
        break
    if not data:
        break
    os.write(1, data)
    new += data
    asked = re.search(rb"\[[yY]/[nN]\]|Enter a (number|selection)[^:]*:", new)
    if asked:
        os.write(fd, b"y\n" if asked[0][:1] == b"[" else b"\n")
        new = b""
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
PY
cat > "$work/user.sh" <<'SH'
set -eu
export LASTMINUTE_REPO_URL=file:///work/repo.git LC_ALL=C.UTF-8
bin=~/.local/bin/lastminute
cd ~
if [ "$1" = ask ]; then           # answer the questions in a terminal
    python3 /work/terminal.py
else
    cat /work/setup.sh | bash -s -- --yes
fi
"$bin" --version
"$bin" --doctor | grep -E '^ok +Video encoder'
cat /work/setup.sh | bash -s -- --no-deps --yes | grep 'was installed again'
cat /work/setup.sh | bash -s -- --check | grep 'All required dependencies are present'
cat /work/setup.sh | bash -s -- --uninstall
[ ! -e "$bin" ] && [ ! -e ~/.local/share/lastminute-app ]
SH
run() {
    mode=yes
    case $1 in
        ubuntu)   image=docker.io/library/ubuntu:24.04; setup="apt-get update -q && apt-get install -qy sudo" ;;
        debian)   image=docker.io/library/debian:13; setup="apt-get update -q && apt-get install -qy sudo" ;;
        # Arch asks: pacman reads the answer from the terminal, not from the script
        arch)     image=docker.io/library/archlinux:latest; mode=ask; setup="pacman -Syu --noconfirm --needed sudo python" ;;
        opensuse) image=registry.opensuse.org/opensuse/tumbleweed:latest; setup="zypper -n install sudo shadow findutils gawk" ;;
        fedora)   image=registry.fedoraproject.org/fedora:latest; setup="dnf install -y sudo util-linux" ;;
        *)        echo "Unknown distribution: $1"; return 2 ;;
    esac
    podman run --rm --security-opt label=disable -v "$work:/work:ro" "$image" bash -c "
        ($setup) >/tmp/log 2>&1 || { tail -15 /tmp/log; exit 1; }
        useradd -m tester; echo 'tester ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/tester
        git config --system --add safe.directory '*' 2>/dev/null || printf '[safe]\n\tdirectory = *\n' >/etc/gitconfig
        su tester -c 'bash /work/user.sh $mode' >/tmp/log 2>&1 && grep -vE 'Get:|Unpacking|Setting up' /tmp/log | tail -12 && echo ALL OK || { tail -40 /tmp/log; echo FAILED; exit 1; }"
}
pids=()
for d in "${@:-ubuntu debian arch opensuse fedora}"; do for x in $d; do
    (set -o pipefail; run "$x" 2>&1 | sed "s/^/[$x] /") & pids+=($!)
done; done
rc=0; for p in "${pids[@]}"; do wait "$p" || rc=1; done
exit $rc
