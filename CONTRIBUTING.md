# Contributing to LastMinute

Thanks for helping improve LastMinute!

## Running from Source

You do not need to install LastMinute to test changes:

```sh
./install.sh --check
./run.py
```

On distributions where `install.sh` installs PySide6 into a local venv (such as Ubuntu 24.04), run from source with:

```sh
~/.local/share/lastminute-app/venv/bin/python3 run.py
```

## Running Tests

| Test | Command | Purpose |
|---|---|---|
| Distro runner regression | `tests/test_distros.sh` | Verifies exit code propagation in `tests/distros.sh` with stub `podman` (fast, no images needed). |
| Core bug regressions | `python3 tests/test_bugs.py` | Config validation, `0o600` temp file creation, `fps=0` / `stop()` safety, audio device property handling, `pickScreen`, hotkey fallback & guard. |
| MP4, buffer, pointer | `python3 tests/test_mp4.py`, `test_engine_advanced.py`, `test_pointer.py` | Fast checks without a screen. |
| Portal & shortcuts | `dbus-run-session python3 tests/test_portal.py` | Tests `ScreenCast` and `GlobalShortcuts` against a fake D-Bus portal. |
| UI (Turkish locale) | `QT_QPA_PLATFORM=offscreen dbus-run-session python3 tests/test_ui.py` | Opens every tab and checks translations and QML warnings in `tr_TR.UTF-8`. |
| Engine | `python3 tests/test_engine.py` | Encodes synthetic video + audio to MP4 and validates frames, durations, and sync (requires `ffmpeg` and a PulseAudio sink). |
| Noise suppression | `python3 tests/test_denoise.py` | Typing and an artificial voice through the microphone filter (requires RNNoise). |
| Saving & privacy | `python3 tests/test_saving.py` | Slow encoders, strict trimming, and unplugged microphones. |
| CLI & updater | `dbus-run-session python3 tests/test_cli.py` | Install, update, `--status`, `--doctor`, and uninstall flows. |
| KWin focus (KDE only) | `python3 tests/kwin_test.py` | Verifies a fullscreen game keeps focus inside headless `kwin_wayland`. |
| One-line installer | `tests/setup_distros.sh [ubuntu debian arch opensuse fedora]` | Pipes `setup.sh` into bash in clean Podman containers, really installs, updates and uninstalls. |
| Multi-distro X11 | `tests/distros.sh [ubuntu debian arch opensuse]` | Runs `tests/x11_test.sh` inside Podman containers. |

## Adding a Translation

All UI strings live in `lastminute/lang/<code>.json`. Copy `en.json` to a new file (e.g. `nl.json`), set `"_name"` to the language's native name, translate every key (keeping placeholders like `%1`), and run `tests/test_ui.py` to confirm no keys are missing.

## Adding a Background

Add a line with four colours to `THEMES` in `lastminute/themes.py` and its name as `theme_<name>` to every file in `lastminute/lang`. White text must stay readable on both accent colours; `tests/test_ui.py [folder]` saves a picture of each background.

## Pull Request Guidelines

- Keep PRs small and focused on one logical change.
- Include the test command you ran and note any environment limitations (e.g. software encoding, headless container).
- Do not commit local tooling files or generated recordings.
