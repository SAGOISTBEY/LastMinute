"""Backgrounds of the interface. A new one is a line in THEMES and its name
("theme_…") in lang/; every other colour is mixed from these four."""
import glob
import os
import time

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImageReader

from . import config

DEFAULT = "red"
# background, what lightens it for cards and buttons, accent from left to right
THEMES = {
    "red": ("#121215", "#dcdce6", "#e5252f", "#f5533d"),
    "night": ("#0d1220", "#d2defa", "#2563eb", "#3f8cf5"),
    "purple": ("#140f1e", "#e2d8fa", "#7c3aed", "#b04df0"),
    "emerald": ("#0c1613", "#d0eee2", "#0b7f58", "#149a6c"),
    "sunset": ("#1a1013", "#f5dcd6", "#d62f6b", "#ee6a28"),
    "oled": ("#000000", "#dcdce6", "#e5252f", "#f5533d"),
}
LARGEST = 2560          # pixels of a picture's longer side: enough for the window, small in memory


def _mix(a, b, part, alpha=""):
    """`part` of colour b in colour a; alpha: two hex digits"""
    rgb = [(int(a[i:i + 2], 16), int(b[i:i + 2], 16)) for i in (1, 3, 5)]
    return "#" + alpha + "".join("%02x" % round(x + (y - x) * part) for x, y in rgb)


def look(name, picture=False):
    """The colours for QML. With a picture behind them, cards let some of it through."""
    back, light, accent, accent2 = THEMES.get(name) or THEMES[DEFAULT]
    glow = 0 if name == "oled" else 1
    card, through = _mix(back, light, 0.044), "dc" if picture else "ff"
    return {
        "back": back,
        "glow": _mix(back, accent, 0.265 * glow), "glowIdle": _mix(back, light, 0.1 * glow),
        "card": _mix(back, light, 0.044, through), "cardHover": _mix(back, light, 0.075, through),
        "line": _mix(back, light, 0.125), "lineHover": _mix(card, accent, 0.25),
        "chip": _mix(back, light, 0.12), "chipHover": _mix(back, light, 0.203),
        "chipLine": _mix(back, light, 0.18), "chipLineHover": _mix(back, light, 0.33),
        "list": _mix(back, light, 0.085), "listLine": _mix(back, light, 0.28),
        "accent": accent, "accent2": accent2,
        "accentHover": _mix(accent, "#ffffff", 0.12), "accent2Hover": _mix(accent2, "#ffffff", 0.12),
        "frame": _mix(card, accent, 0.31),
        "icon": _mix(card, accent, 0.28), "icon2": _mix(card, accent, 0.13),
        "hero": _mix(card, accent, 0.32), "hero2": _mix(card, accent, 0.08),
        "bar": _mix(back, light, 0.02, "f5"), "barGlow": _mix(back, accent, 0.19 * glow, "f5"),
    }


def formats():
    """File name patterns of the pictures that can be opened"""
    return " ".join("*." + bytes(f).decode() for f in QImageReader.supportedImageFormats()
                    if bytes(f) not in (b"pdf", b"svg", b"svgz"))


def keep_picture(path):
    """Puts a smaller copy next to the settings, so that the original may be moved or
    deleted. Returns its file name, or None if it is not a picture."""
    reader = QImageReader(path)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)               # photos of a phone may lie on their side
    size, box = reader.size(), QSize(LARGEST, LARGEST)
    if size.isValid() and max(size.width(), size.height()) > LARGEST:
        reader.setScaledSize(size.scaled(box, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return None
    if max(image.width(), image.height()) > LARGEST:
        image = image.scaled(box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    os.makedirs(config.DIR, exist_ok=True)
    name = f"background-{time.time_ns()}.png"    # a new name: Qt remembers pictures by their name
    return name if image.save(os.path.join(config.DIR, name)) else None


def clean(used):
    """Removes copies that are no longer the background"""
    for f in glob.glob(os.path.join(glob.escape(config.DIR), "background-*.png")):
        if os.path.basename(f) != used:
            os.unlink(f)
