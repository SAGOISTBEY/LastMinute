"""Desktop environment detection and support-tier reporting.

Uses only the Python standard library so install.sh and setup.sh can run
`python3 -m lastminute.desktop` before PySide6 or GStreamer are installed.
"""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class DesktopInfo:
    id: str
    name: str
    session: str              # "wayland" | "x11" | "unknown"
    support_tier: str         # "tested" | "experimental" | "unknown"
    tested_note: str
    layer_shell: bool
    hotkey_backend: str       # "kglobalaccel" | "x11" | "portal" | "manual-bind"
    pointer_backend: str      # "kwin" | "hyprland" | "sway" | "x11" | "compositor"
    hints: tuple = ()


def _session(env, x11_override=None):
    if x11_override is True:
        return "x11"
    if x11_override is False:
        return "wayland"
    stype = env.get("XDG_SESSION_TYPE", "").lower()
    if stype == "x11" or (env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY") and stype != "wayland"):
        return "x11"
    if env.get("WAYLAND_DISPLAY") or stype == "wayland":
        return "wayland"
    return "unknown"


def _desktop_tokens(env):
    parts = [env.get("XDG_CURRENT_DESKTOP", ""), env.get("DESKTOP_SESSION", "")]
    tokens = []
    for raw in parts:
        for item in raw.upper().replace(";", ":").split(":"):
            item = item.strip()
            if item and item not in tokens:
                tokens.append(item)
    return tokens


def detect(env=None, x11_override=None):
    """Detects the current desktop environment, session type, and backend defaults."""
    env = os.environ if env is None else env
    session = _session(env, x11_override=x11_override)
    tokens = _desktop_tokens(env)

    def has(*names):
        return any(n in tokens for n in names)

    if has("KDE", "PLASMA") or env.get("KDE_FULL_SESSION"):
        if session == "x11":
            return DesktopInfo(
                id="kde", name="KDE Plasma", session=session,
                support_tier="tested",
                tested_note="Tested on X11 via automated container suite.",
                layer_shell=False, hotkey_backend="kglobalaccel", pointer_backend="x11",
                hints=("If KGlobalAccel is unavailable, falls back to X11 key grabs.",),
            )
        return DesktopInfo(
            id="kde", name="KDE Plasma", session=session,
            support_tier="tested",
            tested_note="Tested on Fedora 44 / KDE Plasma 6.8 Wayland (by hand) and headless kwin_wayland.",
            layer_shell=True, hotkey_backend="kglobalaccel", pointer_backend="kwin",
            hints=("Install layer-shell-qt so the bar stays above fullscreen games.",),
        )

    if has("HYPRLAND") or env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return DesktopInfo(
            id="hyprland", name="Hyprland", session="wayland" if session == "unknown" else session,
            support_tier="experimental",
            tested_note="Not yet verified on a real Hyprland session; reports are welcome.",
            layer_shell=True, hotkey_backend="portal", pointer_backend="hyprland",
            hints=(
                "Install xdg-desktop-portal-hyprland and PipeWire for screen capture.",
                "Add to hyprland.conf: bind = ALT, Z, exec, lastminute --toggle",
                "Optional instant save: bind = , F9, exec, lastminute --save",
            ),
        )

    if has("SWAY") or env.get("SWAYSOCK"):
        return DesktopInfo(
            id="sway", name="Sway", session="wayland" if session == "unknown" else session,
            support_tier="experimental",
            tested_note="Not yet verified on a real Sway session; reports are welcome.",
            layer_shell=True, hotkey_backend="manual-bind", pointer_backend="sway",
            hints=(
                "Install xdg-desktop-portal-wlr and PipeWire for screen capture.",
                "Add to sway config: bindsym Alt+z exec lastminute --toggle",
                "Optional instant save: bindsym F9 exec lastminute --save",
            ),
        )

    if has("COSMIC"):
        return DesktopInfo(
            id="cosmic", name="COSMIC", session=session,
            support_tier="experimental",
            tested_note="Not yet verified on a real COSMIC session; reports are welcome.",
            layer_shell=True, hotkey_backend="portal", pointer_backend="compositor",
            hints=(
                "Ensure xdg-desktop-portal-cosmic and PipeWire are installed.",
                "If global hotkeys are not prompted, bind `lastminute --toggle` in Settings.",
            ),
        )

    if has("GNOME", "UBUNTU", "UNITY") or env.get("GNOME_DESKTOP_SESSION_ID"):
        if session == "x11":
            return DesktopInfo(
                id="gnome", name="GNOME", session=session,
                support_tier="tested",
                tested_note="Generic X11 capture and hotkeys are tested in containers.",
                layer_shell=False, hotkey_backend="x11", pointer_backend="x11",
            )
        return DesktopInfo(
            id="gnome", name="GNOME", session=session,
            support_tier="experimental",
            tested_note="Not yet verified on a real GNOME Wayland session; reports are welcome.",
            layer_shell=False, hotkey_backend="portal", pointer_backend="compositor",
            hints=(
                "GNOME Shell uses a normal always-on-top bar window (no layer-shell).",
                "GNOME 48+ uses the GlobalShortcuts portal; older GNOME: bind `lastminute --toggle`.",
            ),
        )

    if has("WAYFIRE", "RIVER", "LABWC", "NIRI"):
        name = next(t.title() for t in tokens if t in ("WAYFIRE", "RIVER", "LABWC", "NIRI"))
        return DesktopInfo(
            id="wlroots", name=name, session="wayland" if session == "unknown" else session,
            support_tier="experimental",
            tested_note="Not yet verified on a real session; reports are welcome.",
            layer_shell=True, hotkey_backend="manual-bind", pointer_backend="compositor",
            hints=(
                "Ensure a ScreenCast xdg-desktop-portal backend and PipeWire are running.",
                "Bind `lastminute --toggle` and `lastminute --save` in your compositor config.",
            ),
        )

    for token, label in (
        ("XFCE", "XFCE"),
        ("X-CINNAMON", "Cinnamon"),
        ("CINNAMON", "Cinnamon"),
        ("MATE", "MATE"),
        ("I3", "i3"),
        ("LXQT", "LXQt"),
        ("BUDGIE", "Budgie"),
        ("PANTHEON", "Pantheon"),
    ):
        if has(token):
            if session == "x11":
                return DesktopInfo(
                    id=label.lower(), name=label, session=session,
                    support_tier="tested",
                    tested_note="Generic X11 capture and hotkeys are tested in containers.",
                    layer_shell=False, hotkey_backend="x11", pointer_backend="x11",
                )
            return DesktopInfo(
                id=label.lower(), name=label, session=session,
                support_tier="experimental",
                tested_note="Not yet verified on Wayland; reports are welcome.",
                layer_shell=False, hotkey_backend="portal", pointer_backend="compositor",
                hints=("Bind `lastminute --toggle` if global shortcuts are unavailable.",),
            )

    if session == "x11":
        return DesktopInfo(
            id="unknown", name="Generic X11", session=session,
            support_tier="tested",
            tested_note="Generic X11 capture and hotkeys are tested in containers.",
            layer_shell=False, hotkey_backend="x11", pointer_backend="x11",
        )
    return DesktopInfo(
        id="unknown", name="Unknown Desktop", session=session,
        support_tier="unknown",
        tested_note="Desktop environment could not be identified; using Wayland portal defaults.",
        layer_shell=True, hotkey_backend="portal", pointer_backend="compositor",
        hints=(
            "Ensure xdg-desktop-portal with ScreenCast and PipeWire are installed.",
            "If hotkeys are not available, bind `lastminute --toggle` and `lastminute --save`.",
        ),
    )


def format_report(info):
    """Formats a concise human-readable report for installers and diagnostics."""
    bar = "layer-shell (fallback to regular window)" if info.layer_shell else "regular always-on-top window"
    lines = [
        f"Desktop environment: {info.name} ({info.session})",
        f"Support status:      {info.support_tier} — {info.tested_note}",
        f"Overlay bar:         {bar}",
        f"Hotkeys backend:     {info.hotkey_backend}",
        f"Pointer monitor:     {info.pointer_backend}",
    ]
    if info.hints:
        lines.append("Tips:")
        for hint in info.hints:
            lines.append(f"  - {hint}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(format_report(detect()))
