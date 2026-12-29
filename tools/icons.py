"""Draws lastminute/ui/icons/*.png. Only needed after changing an icon; PNG files
work everywhere, SVG needs a Qt plugin that some distributions do not install."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QByteArray, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ICONS = {
    "video": '<rect x="2.5" y="6" width="13" height="12" rx="2.5"/><path d="M15.5 10.5l6-3.5v10l-6-3.5z"/>',
    "sound": '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/>',
    "mic": '<rect x="9" y="2.5" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4M8.5 21.5h7"/>',
    "denoise": '<path d="M3 12v.1M6.5 9v6M10 5v14M13.5 8v8M17 10.5v3M20.5 12v.1"/>',
    "clips": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M10 8.8v6.4l5.2-3.2z" fill="#fff"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h7M15 17h5"/><circle cx="15" cy="7" r="2"/>'
                '<circle cx="9" cy="12" r="2"/><circle cx="13" cy="17" r="2"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.1"/>',
    "size": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "speed": '<path d="M4.2 17a9 9 0 1 1 15.6 0M12 14l4-5"/><circle cx="12" cy="14" r="1.2"/>',
    "screen": '<rect x="2.5" y="4" width="19" height="12.5" rx="2"/><path d="M8.5 20.5h7M12 16.5v4"/>',
    "folder": '<path d="M3 18V6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18z"/>',
    "power": '<path d="M12 3v9M7 6.2a8 8 0 1 0 10 0"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18"/>',
    "key": '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10v.1M10 10v.1M14 10v.1M17.5 10v.1M8 14.2h8"/>',
    "save": '<path d="M12 3.5v11M7.5 10.5l4.5 4.5 4.5-4.5M4 19.5h16"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z" fill="#fff"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="#fff"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "look": '<path d="M12 3a9 9 0 0 0 0 18c1.6 0 2.2-1 1.8-2.2-.5-1.6.4-2.8 2-2.8H18a3 3 0 0 0 3-3c0-5.5-4-10-9-10z"/>'
            '<path d="M7.5 12.500v.1M9.5 8v.1M14.5 8v.1"/>',
    "picture": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.6"/>'
               '<path d="M3.5 17.500l5-4.5 3.5 3 4-4.5 5 5"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3"/>',
}

app = QGuiApplication([])
target = os.path.join(os.path.dirname(__file__), "..", "lastminute", "ui", "icons")
os.makedirs(target, exist_ok=True)
for name, shape in ICONS.items():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#fff" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{shape}</svg>')
    image = QImage(96, 96, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    image.save(os.path.join(target, name + ".png"))
