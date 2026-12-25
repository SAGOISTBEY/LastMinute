import json
import os

from . import APP_ID

DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), APP_ID)
FILE = os.path.join(DIR, "config.json")


def _videos():
    from PySide6.QtCore import QStandardPaths
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
    return os.path.join(base or os.path.expanduser("~"), "LastMinute")


class Config(dict):
    def __init__(self):
        super().__init__(seconds=60, fps=60, height=0, folder=_videos(), system_audio=True,
                         microphone=False, speaker="", mic="", speaker_volume=100, mic_volume=100, token="", screen="",
                         record=True, strict=False, language="",
                         key_bar="Alt+Z", key_save="")
        try:
            with open(FILE) as f:
                saved = json.load(f)
            self.update({k: v for k, v in saved.items() if k in self and type(v) is type(self[k])})
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        os.makedirs(DIR, exist_ok=True)
        with open(FILE + ".tmp", "w") as f:
            json.dump(self, f, indent=1)
        os.chmod(FILE + ".tmp", 0o600)      # contains the screen permission token
        os.replace(FILE + ".tmp", FILE)
