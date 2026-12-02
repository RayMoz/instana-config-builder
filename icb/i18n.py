"""Mehrsprachigkeit der Oberfläche und der Server-Meldungen.

Texte liegen je Sprache in web/i18n/<code>.json (flaches Objekt Schlüssel → Text, dazu
"_meta": {"name": "English"}). Eine neue Sprache entsteht durch eine weitere Datei; fehlende
Schlüssel fallen auf Deutsch zurück. Platzhalter: {name} – nur Wörter aus Buchstaben, Ziffern und _,
damit Texte wie „{tag:KEY}“ unverändert bleiben.

Die Sprache gilt je Anfrage (Thread): der Server setzt sie mit set_lang() aus dem Header X-ICB-Lang.
Katalogtexte übersetzt icb/catalog.py (catalog/i18n/<code>.json).
"""

import json
import os
import re
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(ROOT, "web", "i18n")
DEFAULT = "de"
CODE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")
_PH = re.compile(r"\{(\w+)\}")
_local = threading.local()
_cache = {}  # code → (mtime, dict)


def _path(code):
    return os.path.join(UI_DIR, code + ".json")


def messages(code):
    """Texte einer Sprache (bei Änderung der Datei neu gelesen)."""
    if not CODE.match(code or ""):
        return {}
    p = _path(code)
    try:
        mtime = os.path.getmtime(p)
    except OSError:
        return {}
    hit = _cache.get(code)
    if hit and hit[0] == mtime:
        return hit[1]
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    _cache[code] = (mtime, data)
    return data


def languages():
    """Verfügbare Sprachen: [{"code": "de", "name": "Deutsch"}, …], Deutsch zuerst."""
    out = []
    try:
        names = sorted(os.listdir(UI_DIR))
    except OSError:
        names = []
    for n in names:
        code = n[:-5] if n.endswith(".json") else ""
        if CODE.match(code):
            meta = messages(code).get("_meta") or {}
            out.append({"code": code, "name": meta.get("name") or code})
    out.sort(key=lambda x: (x["code"] != DEFAULT, x["code"]))
    return out


def normalize(code):
    """Unterstützte Sprache zu einem Code wie 'en-US' oder None."""
    if not code:
        return None
    code = code.strip()
    avail = {x["code"] for x in languages()}
    if code in avail:
        return code
    base = code.split("-")[0].lower()
    return base if base in avail else None


def set_lang(code):
    _local.lang = normalize(code) or DEFAULT


def get_lang():
    return getattr(_local, "lang", DEFAULT)


def fmt(_text, **kw):
    # Parameternamen mit _ – Platzhalter wie {text} oder {key} dürfen nicht kollidieren
    return _PH.sub(lambda m: str(kw[m.group(1)]) if m.group(1) in kw else m.group(0), _text)


def tr(_key, **kw):
    """Text in der aktuellen Sprache, sonst Deutsch, sonst der Schlüssel selbst."""
    text = messages(get_lang()).get(_key)
    if text is None:
        text = messages(DEFAULT).get(_key, _key)
    return fmt(text, **kw)
