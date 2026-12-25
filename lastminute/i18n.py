"""Texts of the interface: one file per language in lang/, English fills gaps.
A new language only needs a new file there."""
import glob
import json
import os

from PySide6.QtCore import QLocale

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang")
T = {}


def _read(code):
    with open(os.path.join(DIR, code + ".json"), encoding="utf-8") as f:
        return json.load(f)


# code -> the language's own name
LANGUAGES = {c: _read(c)["_name"] for c in sorted(os.path.basename(f)[:-5] for f in glob.glob(DIR + "/*.json"))}


def load(code=""):
    """Fills T; "" is the language of the system."""
    code = code if code in LANGUAGES else QLocale.system().name()[:2]
    T.update(_read("en"))
    if code in LANGUAGES:
        T.update(_read(code))


def locale(code=""):
    return QLocale(code) if code in LANGUAGES else QLocale.system()


def duration(seconds):
    """20 s, 1 min, 1:30 min"""
    m, s = divmod(int(seconds), 60)
    if not m:
        return f"{s} {T['sec']}"
    return f"{m}:{s:02} {T['min']}" if s else f"{m} {T['min']}"


load()
