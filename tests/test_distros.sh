#!/bin/bash
# Stub-based regression test for tests/distros.sh (no container images pulled).
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUNNER="$ROOT/tests/distros.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Case 1: missing podman must fail
nopod="$tmp/nopod"
mkdir -p "$nopod"
for cmd in bash dirname mktemp chmod rm sed; do
    ln -s "$(command -v "$cmd")" "$nopod/$cmd"
done
if env -i PATH="$nopod" "$RUNNER" ubuntu >"$tmp/c1.out" 2>&1; then
    echo "FAIL: expected failure when podman is missing" >&2
    exit 1
fi
echo "ok: missing podman fails"

# Helper to build stub podman
stub="$tmp/stub"
mkdir -p "$stub"
cat > "$stub/podman" <<'SH'
#!/bin/bash
case "$*" in
    *ubuntu:24.04*) echo "ubuntu ran"; exit "${STUB_UBUNTU_RC:-0}" ;;
    *debian:13*)    echo "debian ran"; exit "${STUB_DEBIAN_RC:-0}" ;;
    *archlinux*)    echo "arch ran"; exit "${STUB_ARCH_RC:-0}" ;;
    *opensuse*)     echo "opensuse ran"; exit "${STUB_OPENSUSE_RC:-0}" ;;
    *)              echo "unexpected podman args: $*" >&2; exit 99 ;;
esac
SH
chmod +x "$stub/podman"

# Case 2: unknown distro must exit 2
rc=0
PATH="$stub:$PATH" "$RUNNER" fedora-invalid >"$tmp/c2.out" 2>&1 || rc=$?
if [ "$rc" -ne 2 ]; then
    echo "FAIL: expected exit 2 for unknown distro, got $rc" >&2
    cat "$tmp/c2.out" >&2
    exit 1
fi
echo "ok: unknown distro exits 2"

# Case 3: stub podman returning 42 must fail runner
rc=0
PATH="$stub:$PATH" STUB_UBUNTU_RC=42 "$RUNNER" ubuntu >"$tmp/c3.out" 2>&1 || rc=$?
if [ "$rc" -eq 0 ]; then
    echo "FAIL: expected non-zero exit when podman exits 42" >&2
    cat "$tmp/c3.out" >&2
    exit 1
fi
grep -q '^\[ubuntu\] ubuntu ran$' "$tmp/c3.out" || { echo "FAIL: missing [ubuntu] prefix" >&2; exit 1; }
echo "ok: podman exit 42 propagates failure"

# Case 4: mixed parallel run (ubuntu passes, debian fails) must wait for both and fail
rc=0
PATH="$stub:$PATH" STUB_UBUNTU_RC=0 STUB_DEBIAN_RC=42 "$RUNNER" ubuntu debian >"$tmp/c4.out" 2>&1 || rc=$?
if [ "$rc" -eq 0 ]; then
    echo "FAIL: expected non-zero exit on mixed parallel run" >&2
    cat "$tmp/c4.out" >&2
    exit 1
fi
grep -q '^\[ubuntu\] ubuntu ran$' "$tmp/c4.out" || { echo "FAIL: ubuntu did not finish" >&2; exit 1; }
grep -q '^\[debian\] debian ran$' "$tmp/c4.out" || { echo "FAIL: debian did not finish" >&2; exit 1; }
echo "ok: mixed parallel run waits for all and fails"

# Case 5: all-passing parallel run returns 0 with prefixed output
PATH="$stub:$PATH" "$RUNNER" ubuntu arch >"$tmp/c5.out" 2>&1
grep -q '^\[ubuntu\] ubuntu ran$' "$tmp/c5.out" || { echo "FAIL: missing [ubuntu] prefix" >&2; exit 1; }
grep -q '^\[arch\] arch ran$' "$tmp/c5.out" || { echo "FAIL: missing [arch] prefix" >&2; exit 1; }
echo "ok: all-passing parallel run exits 0 with prefixes"

# Case 6: default (no args) runs all four distributions
PATH="$stub:$PATH" "$RUNNER" >"$tmp/c6.out" 2>&1
for d in ubuntu debian arch opensuse; do
    grep -q "^\[$d\] $d ran$" "$tmp/c6.out" || { echo "FAIL: default run missed $d" >&2; exit 1; }
done
echo "ok: default invocation runs all four distros"

# Case 7: 4-way parallel partial failure waits for all four and exits non-zero
rc=0
PATH="$stub:$PATH" STUB_OPENSUSE_RC=7 "$RUNNER" >"$tmp/c7.out" 2>&1 || rc=$?
if [ "$rc" -eq 0 ]; then
    echo "FAIL: expected non-zero exit on 4-way partial failure" >&2
    exit 1
fi
for d in ubuntu debian arch opensuse; do
    grep -q "^\[$d\] $d ran$" "$tmp/c7.out" || { echo "FAIL: 4-way run missed $d" >&2; exit 1; }
done
echo "ok: 4-way partial failure waits for all and fails"

# Case 8: temporary lockfile cleanup (no stray lock files left in TMPDIR)
ltmp="$tmp/locktmp"
mkdir -p "$ltmp"
TMPDIR="$ltmp" PATH="$stub:$PATH" "$RUNNER" ubuntu >"$tmp/c8.out" 2>&1
if [ -n "$(ls -A "$ltmp")" ]; then
    echo "FAIL: stray temp files left behind: $(ls -A "$ltmp")" >&2
    exit 1
fi
echo "ok: temporary lockfile cleaned up"

echo "ALL OK"
