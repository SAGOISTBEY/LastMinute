# LastMinute

🇬🇧 **English** · [🇹🇷 Türkçe](README.tr.md)

**Something great just happened on your screen? Press Alt+Z and save the last minute.**

LastMinute is an instant-replay recorder for Linux, on Wayland and X11. It keeps the
last five minutes of your screen in memory and only writes a file when you ask for it.

![The bar](docs/bar.png)

![The app](docs/main.png)

![Backgrounds](docs/themes.png)

## Features

- **Alt+Z** opens a bar on top of your game: pick 720p, 1080p, 2K or 4K, pick the folder, save
- The game stays in fullscreen and keeps the keyboard; the bar listens to the arrow keys,
  Enter and Escape (KDE Plasma and X11)
- Choose your own hotkeys, also one that saves right away without opening the bar
- The bar opens on the screen where your mouse is
- Optional noise suppression takes keyboard, mouse and fans out of your microphone
  (with [RNNoise](https://github.com/xiph/rnnoise): package `rnnoise` on Fedora and Arch,
  `librnnoise0` on openSUSE)
- Tells you when a new version is out and installs it with one click (can be switched off)
- Six backgrounds with matching colours, or your own picture behind the window
- English, German, Turkish, French, Spanish and Italian; a new language is one file in
  `lastminute/lang`
- The resolution is chosen **when saving** – the buffer always holds the full picture
- 30 seconds, 1, 2 or 5 minutes, also chosen when saving
- Recording never stops: saving does not interrupt it or clear the buffer
- 30 / 60 / 120 fps
- System sound and microphone, with a choice of devices and a volume for each
- Encodes on the graphics card, the buffer lives in RAM and does not wear out your SSD

## Requirements

Python 3.9+, PyGObject, GStreamer with an H.264 encoder and PySide6 (the installer
downloads PySide6 if your distribution does not have it).

**Fedora** (with [RPM Fusion](https://rpmfusion.org))
```sh
sudo dnf install python3-pyside6 python3-gobject pipewire-gstreamer layer-shell-qt \
  gstreamer1-plugins-good gstreamer1-plugins-bad-free gstreamer1-plugins-bad-freeworld \
  gstreamer1-plugins-ugly gstreamer1-plugin-libav
```
**Ubuntu 24.04, Mint 22, Pop!_OS**
```sh
sudo apt install python3-gi python3-venv python3-pip gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly \
  gstreamer1.0-libav gstreamer1.0-pipewire gstreamer1.0-pulseaudio libxcb-cursor0
```
**Debian 13**: the same, plus
```sh
sudo apt install python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtnetwork \
  qml6-module-qtquick-window qml6-module-qtquick-layouts
```
**Arch, CachyOS, Manjaro, EndeavourOS**
```sh
sudo pacman -S --needed pyside6 python-gobject gst-plugins-base gst-plugins-good \
  gst-plugins-bad gst-plugins-ugly gst-libav gst-plugin-pipewire layer-shell-qt
```
For hardware H.264 encoding on Arch/CachyOS, also install `gst-plugin-va` (AMD / Intel VA-API).
**openSUSE Tumbleweed**
```sh
sudo zypper install python3-pyside6 python3-gobject gstreamer-plugins-good gstreamer-plugins-bad \
  gstreamer-plugins-ugly gstreamer-plugins-libav gstreamer-plugin-pipewire \
  typelib-1_0-GstApp-1_0 typelib-1_0-GstVideo-1_0
```

## Install

### Quick install (one command)

Installs system dependencies for your distribution and LastMinute for your user:

```sh
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash
```

Optional flags:

```sh
# Non-interactive (installs dependencies without prompting)
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash -s -- --yes
# Check dependencies only (no install)
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash -s -- --check
```

### Manual install (from source)

```sh
git clone https://github.com/SAGOISTBEY/LastMinute.git
cd LastMinute
./install.sh --check      # optional: verify dependencies without installing
./install.sh              # for your user only, no root
~/.local/bin/lastminute --version
```

If `~/.local/bin` is not in your `PATH`, add it to your shell profile or run `~/.local/bin/lastminute`.
Later, `lastminute --update` installs the newest release and restarts the app, and
`lastminute --uninstall` removes it (your clips and settings stay). Coming from 0.2.0:
run `git pull` and `./install.sh` once more.

On Arch you can build a package instead: `cd packaging/arch && makepkg -si`

On Wayland your desktop asks once which screen may be recorded.

| Command | |
|---|---|
| `lastminute` | open the app |
| `lastminute --toggle` | open or close the bar |
| `lastminute --save` | save right away |
| `lastminute --quit` | quit, after clips that are being saved are finished |
| `lastminute --status` | what the app is doing, e.g. `recording (58s buffered)`; add `--json` for status bars |
| `lastminute --doctor` | checks your computer; please add its output to bug reports |
| `lastminute --update` | install the newest release |
| `lastminute --uninstall` | remove the app |

## What works where

| | Hotkey | Bar |
|---|---|---|
| KDE Plasma | Alt+Z, change it in the app | above everything |
| GNOME 48+ | your desktop asks once | normal window on top |
| GNOME before 48 on Wayland | bind `lastminute --toggle` to a key | normal window on top |
| Hyprland | bind it in the Hyprland settings | above everything |
| Sway and others on Wayland | bind `lastminute --toggle` to a key | above everything |
| Every desktop on X11 | Alt+Z, change it in the app | above everything |

Tested so far:

- Fedora 44, KDE Plasma 6.8, Wayland, AMD RX 7900 XTX: by hand
- Ubuntu 24.04, Debian 13, Arch, openSUSE Tumbleweed: automatically in containers
  (`tests/distros.sh`), on X11 with software encoding
- Not tested on real systems: GNOME, Hyprland, Sway, NVIDIA and Intel graphics.
  Reports are welcome.

## Good to know

- One screen is recorded at a time. Screens wider than 4096 pixels are scaled down.
- The buffer uses at most an eighth of your RAM; if that is full, long clips get shorter.
- Clips end at the moment you press save and are exactly as long as chosen. In the
  original resolution this uses an MP4 edit list: up to about a second from before the clip
  stays hidden in the file, and a player that ignores edit lists shows it. Turn on *General →
  Remove hidden pictures* if that matters when you share clips; saving then takes longer.
- If the microphone you chose is unplugged, LastMinute records without it and tells you.
  It never switches to another microphone by itself (with PipeWire).
- If your computer is too slow for the recording, the app says so. Choose fewer frames per
  second then.
- Without a supported graphics card the processor encodes, which costs more power.
- Everything stays on your computer. The network is only used for updates: the app asks
  GitHub for the newest release twice a day. Switch it off under *About → Updates*.

## How it works

`portal.py` asks the desktop for the screen, `engine.py` encodes it with GStreamer into a
ring buffer and writes MP4 files, `hotkey.py` registers the hotkey, `app.py` and `ui/` are
the interface. `./run.py` starts it without installing (on distributions where PySide6 is
installed into the local venv, such as Ubuntu 24.04, run
`~/.local/share/lastminute-app/venv/bin/python3 run.py`).

```sh
python3 tests/test_ui.py                          # opens every tab, in Turkish (i and İ are special)
python3 tests/test_engine.py                      # recording and saving (needs ffmpeg)
python3 tests/test_saving.py                      # slow encoders, clean cuts, lost microphones
dbus-run-session python3 tests/test_cli.py        # install, update, commands, uninstall
for t in bugs mp4 engine_advanced pointer denoise; do python3 tests/test_$t.py; done   # small, fast checks
dbus-run-session python3 tests/test_portal.py     # screen permission and hotkey
python3 tests/kwin_test.py                        # a fullscreen game keeps the focus (KDE, invisible)
tests/distros.sh                                  # X11, UI, portal and engine tests in containers (podman)
```

Note: `tests/distros.sh` runs `tests/x11_test.sh` inside containers; it does not run the KDE-specific `tests/kwin_test.py`. See [CONTRIBUTING.md](CONTRIBUTING.md) for details on running tests, adding translations, and submitting pull requests.

## License

[MIT](LICENSE) © 2026 SAGOIST
