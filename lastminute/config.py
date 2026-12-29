import json
import os
import tempfile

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
                         key_bar="Alt+Z", key_save="",
                         denoise=False, theme="red", picture="", dim=60,
                         update_check=True, update_seen="", version="")
        try:
            with open(FILE) as f:
                saved = json.load(f)
            self.update({k: v for k, v in saved.items() if k in self and type(v) is type(self[k])})
        except (OSError, ValueError, AttributeError):
            pass
        if self["fps"] <= 0:
            self["fps"] = 60
        if self["seconds"] <= 0:
            self["seconds"] = 60
        if self["height"] < 0:
            self["height"] = 0
        if not self["folder"].strip():
            self["folder"] = _videos()
        self["speaker_volume"] = max(0, min(200, self["speaker_volume"]))
        self["mic_volume"] = max(0, min(200, self["mic_volume"]))
        self["dim"] = max(20, min(90, self["dim"]))

    def save(self):
        os.makedirs(DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=DIR)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self, f, indent=1)
            os.chmod(tmp, 0o600)      # contains the screen permission token
            os.replace(tmp, FILE)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
