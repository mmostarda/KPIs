"""Impostazioni salvate dall'utente (preset con nome), in un file JSON accanto all'app.

Struttura del file:
    {
      "time_series": {"presets": {"nome": {...}}, "startup": "nome" | null},
      "kpi_filter":  {"presets": {"nome": {"kpis": [...]}}, "startup": "nome" | null},
      "last":        {"dir_A": "...", "dir_B": "...", "ts_src": "dir"}
    }
"startup" è il preset riapplicato quando si rilancia l'app: l'ultimo salvato o caricato.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import defaults

SECTIONS = ("time_series", "kpi_filter")


def settings_path() -> Path:
    p = Path(defaults.SETTINGS_FILE)
    return p if p.is_absolute() else defaults.ROOT / p


def load_all(path: Path | None = None) -> dict:
    path = path or settings_path()
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}     # file illeggibile: si riparte da vuoto (verrà riscritto al prossimo salvataggio)
    if not isinstance(data.get("last"), dict):
        data["last"] = {}                 # ultimi valori usati (es. cartelle delle manovre)
    for s in SECTIONS:
        sec = data.setdefault(s, {})
        if not isinstance(sec.get("presets"), dict):
            sec["presets"] = {}
        sec.setdefault("startup", None)
    return data


def _write(data: dict, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".impostazioni_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)          # scrittura atomica: niente file a metà se l'app si chiude


def presets(section: str, path: Path | None = None) -> dict[str, dict]:
    return load_all(path)[section]["presets"]


def startup(section: str, path: Path | None = None) -> tuple[str, dict] | None:
    sec = load_all(path)[section]
    name = sec.get("startup")
    return (name, sec["presets"][name]) if name in sec["presets"] else None


def save_preset(section: str, name: str, values: dict, path: Path | None = None) -> None:
    data = load_all(path)
    data[section]["presets"][name] = values
    data[section]["startup"] = name
    _write(data, path)


def set_startup(section: str, name: str | None, path: Path | None = None) -> None:
    data = load_all(path)
    data[section]["startup"] = name if name in data[section]["presets"] else None
    _write(data, path)


def delete_preset(section: str, name: str, path: Path | None = None) -> None:
    data = load_all(path)
    data[section]["presets"].pop(name, None)
    if data[section]["startup"] == name:
        data[section]["startup"] = None
    _write(data, path)


def last(key: str, default=None, path: Path | None = None):
    """Ultimo valore usato per `key` (es. la cartella delle manovre A), riproposto al riavvio."""
    return load_all(path)["last"].get(key, default)


def set_last(key: str, value, path: Path | None = None) -> None:
    data = load_all(path)
    if data["last"].get(key) != value:
        data["last"][key] = value
        _write(data, path)
