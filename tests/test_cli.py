"""Installs, updates and removes the app in an empty home and tries the commands:
dbus-run-session python3 tests/test_cli.py"""
import functools
import http.server
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, SRC)
from lastminute import __version__, cli  # noqa: E402

home = tempfile.TemporaryDirectory(prefix="lm-cli-")
H = home.name
BIN, DEST = H + "/.local/bin/lastminute", H + "/.local/share/lastminute-app"
env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k not in ("DISPLAY",)}
env.update(HOME=H, XDG_RUNTIME_DIR=H + "/run", XDG_CONFIG_HOME=H + "/config", QT_QPA_PLATFORM="offscreen",
           WAYLAND_DISPLAY="none", QT_QUICK_BACKEND="software", XDG_CURRENT_DESKTOP="TEST", LC_ALL="C.UTF-8")
os.mkdir(H + "/run", 0o700)
os.makedirs(H + "/config/lastminute")
with open(H + "/config/lastminute/config.json", "w") as f:
    f.write('{"record": false, "update_check": false}')


def run(*args, code=0):
    r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == code, (args, r.returncode, r.stdout, r.stderr)
    return r.stdout.strip()


def wait_status(version):
    for _ in range(60):
        r = subprocess.run([BIN, "--status", "--json"], env=env, capture_output=True, text=True)
        if r.returncode == 0 and json.loads(r.stdout).get("version") == version:
            return json.loads(r.stdout)
        time.sleep(0.2)
    raise AssertionError(f"{version} does not run: {r.stdout}{r.stderr}")


def release(folder, version):
    """A release archive like the ones from GitHub"""
    path = f"{folder}/v{version}.tar.gz"

    def change(m):
        return None if "/." in m.name or "__pycache__" in m.name or "/docs" in m.name else m
    with tarfile.open(path, "w:gz") as tar:
        tar.add(SRC, f"LastMinute-{version}", filter=change)
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(path) as tar:
            tar.extractall(d)
        init = f"{d}/LastMinute-{version}/lastminute/__init__.py"
        text = open(init).read().replace(__version__, version)
        with open(init, "w") as f:
            f.write(text)
        with tarfile.open(path, "w:gz") as tar:
            tar.add(f"{d}/LastMinute-{version}", f"LastMinute-{version}")
    with open(folder + "/latest", "w") as f:
        json.dump({"tag_name": "v" + version}, f)


try:
    assert cli.number("v0.10.0") > cli.number("0.9.1") and cli.number("1.0") > cli.number("0.9.9")
    assert cli.number("v0.3.0") == cli.number("0.3")
    for wrong in ("v1/../../x", "latest", ""):
        try:
            cli.number(wrong)
            raise SystemExit(f"accepted {wrong!r}")
        except ValueError:
            pass
    # status() must tolerate non-dict or incomplete JSON answers
    import io, contextlib
    for payload in ("null", "{}", '{"status":"recording"}'):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert cli.status(payload, False) == 0
        assert buf.getvalue().strip(), payload
    # doctor() must fail when mp4mux is missing and skip Wayland portal check when session == "none"
    from unittest import mock
    from lastminute import engine as _eng, portal as _por
    buf = io.StringIO()
    with mock.patch.object(_eng, "has", side_effect=lambda e: e != "mp4mux"), \
            mock.patch.object(_eng, "pick_encoder", return_value=("x264enc", "", "", "")), \
            mock.patch.object(_eng, "pick_audio", return_value=None), \
            mock.patch.object(cli, "desktop_info", return_value=("unknown", "none", "not tested", None)), \
            mock.patch.object(_por, "available", side_effect=AssertionError("should not probe portal when session is none")), \
            contextlib.redirect_stdout(buf):
        assert cli.doctor() == 1
    assert "mp4mux" in buf.getvalue(), buf.getvalue()
    assert "Screen portal" not in buf.getvalue(), buf.getvalue()
    bad = H + "/bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tar:
        tar.add(__file__, "../evil.py")
    try:
        cli.unpack(bad, H + "/run")
        raise SystemExit("unpacked a dangerous archive")
    except ValueError:
        pass

    # an older version is running: installing must replace and restart it
    old = H + "/old"
    os.mkdir(old)
    git = subprocess.run(f"git -C '{SRC}' archive v0.2.0 | tar -x -C '{old}'", shell=True, stderr=subprocess.DEVNULL)
    if git.returncode == 0 and os.path.exists(old + "/install.sh"):
        assert "Installed" in run("sh", old + "/install.sh")
        subprocess.Popen([BIN, "--hidden"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4)
        out = run("sh", SRC + "/install.sh")
        assert f"Updated LastMinute 0.2.0 -> {__version__}" in out and "restarted" in out, out
    else:
        assert f"Installed LastMinute {__version__}" in run("sh", SRC + "/install.sh")
        assert run(BIN, "--status", code=1) == "not running"
        subprocess.Popen([BIN, "--hidden"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    info = wait_status(__version__)
    assert info["status"] == "stopped" and info["saving"] == 0 and info["slow"] is False, info
    assert run(BIN, "--status") == "stopped"
    assert run(BIN, "-v") == run(BIN, "--version") == __version__
    run(BIN, "--json", code=2)
    doctor = subprocess.run([BIN, "--doctor"], env=env, capture_output=True, text=True, timeout=60)
    assert "Video encoder" in doctor.stdout and not doctor.stderr, doctor
    print(doctor.stdout)

    # update from a pretended GitHub
    web = H + "/web"
    os.mkdir(web)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
        type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=web))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    with open(BIN) as f:
        python = f.read().split('"')[1]
    update = [python, "-c", f"import sys; sys.path.insert(0, {DEST!r})\nfrom lastminute import cli\n"
              f"cli.LATEST, cli.SOURCE = {url + '/latest'!r}, {url + '/%s.tar.gz'!r}\nsys.exit(cli.update())"]
    run(*update, code=1)                                   # nothing there
    release(web, __version__)
    assert "already up to date" in run(*update)
    release(web, "9.9.9")
    out = run(*update)
    assert f"Updated LastMinute {__version__} -> 9.9.9" in out and "restarted" in out, out
    wait_status("9.9.9")
    # the button in the app: it is replaced and restarted by the installer it has started
    run(BIN, "--quit")
    release(web, "9.9.10")
    part = DEST + "/lastminute/cli.py"
    with open(part) as f:
        text = f.read()
    with open(part, "w") as f:
        f.write(text + f"\nLATEST, SOURCE = {url + '/latest'!r}, {url + '/%s.tar.gz'!r}\n")
    app = subprocess.Popen([python, "-c", f"import sys; sys.path.insert(0, {DEST!r}); sys.argv = ['lastminute', '--hidden']\n"
                            "from lastminute import app as A\nstart = A.App.__init__\n"
                            "def init(self, *a):\n    start(self, *a)\n    self.b.updateChanged.connect(self.b.installUpdate)\n"
                            "    A.QTimer.singleShot(500, self.b.checkUpdate)\n"
                            "A.App.__init__ = init\nsys.exit(A.main())"], env=env)
    assert app.wait(60) == 0
    wait_status("9.9.10")
    with open(H + "/config/lastminute/config.json") as f:
        assert json.load(f)["version"] == "9.9.10"
    run("sh", DEST + "/install.sh", code=1)                # would delete itself
    assert os.path.exists(DEST + "/lastminute/app.py")
    assert run(BIN, "--quit") == ""
    assert run(BIN, "--status", code=1) == "not running"
    assert json.loads(run(BIN, "--status", "--json", code=1)) == {"status": "not running"}
    run(BIN, "--uninstall")
    assert not os.path.exists(DEST) and not os.path.exists(BIN)
    assert os.path.exists(H + "/config/lastminute/config.json"), "the settings are gone"
    print("OK")
finally:
    if os.path.exists(BIN):
        subprocess.run([BIN, "--quit"], env=env, stderr=subprocess.DEVNULL, timeout=60)
    home.cleanup()
