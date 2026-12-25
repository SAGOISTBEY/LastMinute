# Desktop Environments & Universal Support Guide

LastMinute aims to work across Linux desktops on both Wayland and X11. You can inspect what LastMinute detects on your system—and whether that environment is tested or experimental—with:

```sh
python3 -m lastminute.desktop
```

`install.sh` and `setup.sh` also print this summary automatically when checking dependencies.

## Support Matrix

| Desktop | Session | Status | Hotkeys | Bar placement |
|---|---|---|---|---|
| KDE Plasma | Wayland | **Tested** | `KGlobalAccel` (fallback: `GlobalShortcuts` portal) | KWin pointer script + `layer-shell-qt` |
| KDE Plasma | X11 | **Tested** | `KGlobalAccel` (fallback: `XGrabKey`) | X11 cursor |
| GNOME | Wayland | Experimental | `GlobalShortcuts` portal (48+) or custom bind | Compositor default (`BarPlain.qml`) |
| Hyprland | Wayland | Experimental | `GlobalShortcuts` portal or `hyprland.conf` bind | `hyprctl` cursor/focused monitor + `layer-shell-qt` |
| Sway | Wayland | Experimental | `sway/config` `bindsym` | `swaymsg` focused output + `layer-shell-qt` |
| COSMIC | Wayland | Experimental | `GlobalShortcuts` portal or custom bind | Compositor default + `layer-shell-qt` |
| Wayfire / River / Labwc / Niri | Wayland | Experimental | Compositor keybind | Compositor default + `layer-shell-qt` |
| XFCE / Cinnamon / MATE / i3 / LXQt | X11 | **Tested** (container) | `XGrabKey` | X11 cursor |

## Setup Snippets

### Hyprland
```ini
# ~/.config/hypr/hyprland.conf
bind = ALT, Z, exec, lastminute --toggle
bind = , F9, exec, lastminute --save
```
Requires `xdg-desktop-portal-hyprland` and PipeWire.

### Sway
```ini
# ~/.config/sway/config
bindsym Alt+z exec lastminute --toggle
bindsym F9 exec lastminute --save
```
Requires `xdg-desktop-portal-wlr` and PipeWire.

### GNOME (< 48 on Wayland)
Open **Settings → Keyboard → Custom Shortcuts** and add:
- Toggle bar: `lastminute --toggle`
- Save immediately: `lastminute --save`

## Hardware Encoding by GPU Vendor

1. `vah264enc` / `vah264lpenc` — **AMD & Intel VA-API** (`gst-plugin-va` on Arch/CachyOS)
2. `nvh264enc` — **NVIDIA NVENC** (proprietary driver + GStreamer `nvcodec`)
3. `vaapih264enc` — legacy VA-API plugin
4. `x264enc` / `openh264enc` — **Software fallback (CPU)** (stock Fedora ships `openh264enc`; RPM Fusion provides `x264enc`)

## Privacy Note: MP4 Edit Lists

When saving at the original resolution, LastMinute trims the start using an MP4 edit list (`elst`). Video packets from the preceding keyframe (up to ~1 second earlier) stay inside the file. If you share sensitive clips, re-encode first (e.g. `ffmpeg -i clip.mp4 -c:v libx264 -c:a copy safe.mp4`).

> This PR is a starter step for universal desktop support (see the roadmap discussion issue). Reports from real GNOME, Hyprland, Sway, COSMIC, NVIDIA, and Intel systems are very welcome!
