"""Lettura dei .mat di una manovra: la variabile `time` e i segnali (array) da plottare.

- Formati: MATLAB v5/v7 (scipy) e v7.3 (HDF5, serve h5py).
- `time` è obbligatoria (si accetta anche Time/TIME).
- Un segnale è un array numerico lungo quanto `time`. Le matrici N×k (con N = lunghezza di time)
  diventano k segnali `nome[1]`, …, `nome[k]`. Le altre variabili (scalari, lunghezze diverse,
  struct, testo) vengono elencate come non plottabili, con il motivo.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np


class MatError(Exception):
    pass


@dataclass
class MatSignals:
    name: str                                   # etichetta (es. "NN")
    source: str                                 # percorso o nome del file
    time: np.ndarray
    signals: dict[str, np.ndarray]              # nome -> valori (stessa lunghezza di time)
    skipped: dict[str, str] = field(default_factory=dict)   # nome -> motivo

    @property
    def duration(self) -> float:
        return float(self.time[-1] - self.time[0]) if len(self.time) > 1 else 0.0


def _load_v5(data: bytes) -> dict[str, object]:
    from scipy.io import loadmat
    raw = loadmat(io.BytesIO(data), squeeze_me=False, struct_as_record=True)
    return {k: v for k, v in raw.items() if not k.startswith("__")}


def _load_v73(data: bytes) -> dict[str, object]:
    try:
        import h5py
    except ImportError as e:
        raise MatError("Il file è in formato MATLAB v7.3: per leggerlo installa h5py (pip install h5py), "
                       "oppure salvalo da MATLAB con save(..., '-v7').") from e
    out: dict[str, object] = {}
    with h5py.File(io.BytesIO(data), "r") as f:
        for k, obj in f.items():
            if k.startswith("#"):
                continue
            if isinstance(obj, h5py.Dataset):
                cls = obj.attrs.get("MATLAB_class", b"")
                cls = cls.decode() if isinstance(cls, bytes) else str(cls)
                if cls in ("char", "cell", "struct") or obj.dtype.kind in "OSUV":
                    out[k] = f"tipo MATLAB '{cls or obj.dtype}'"
                else:
                    out[k] = np.asarray(obj[()]).T          # MATLAB salva per colonne
            else:
                out[k] = "struct (gruppo HDF5)"
    return out


def read_mat(src: str | Path | BinaryIO | bytes, name: str = "", source_label: str | None = None) -> MatSignals:
    if isinstance(src, (str, Path)):
        label = source_label or str(src)
        data = Path(src).read_bytes()
    elif isinstance(src, bytes):
        label, data = source_label or "file.mat", src
    else:
        label, data = source_label or getattr(src, "name", "file.mat"), src.read()

    if data[:19] == b"MATLAB 7.3 MAT-file" or data[:8] == b"\x89HDF\r\n\x1a\n":
        raw = _load_v73(data)
    else:
        try:
            raw = _load_v5(data)
        except NotImplementedError:      # scipy: "Please use HDF reader for matlab v7.3 files"
            raw = _load_v73(data)
        except Exception as e:  # noqa: BLE001
            raise MatError(f"File .mat non leggibile ({label}): {e}") from e

    tkey = next((k for k in raw if k == "time"), None) or next((k for k in raw if k.lower() == "time"), None)
    if tkey is None or isinstance(raw[tkey], str):
        raise MatError(f"Nel file {Path(label).name} manca la variabile 'time'. Variabili trovate: "
                       + ", ".join(sorted(raw)[:30]))
    t = np.asarray(raw[tkey], dtype=float).ravel()
    n = len(t)

    signals: dict[str, np.ndarray] = {}
    skipped: dict[str, str] = {}
    for k, v in raw.items():
        if k == tkey:
            continue
        if isinstance(v, str):
            skipped[k] = v
            continue
        a = np.asarray(v)
        if a.dtype.kind not in "biuf":
            skipped[k] = "struct/cell/testo" if a.dtype.kind in "OV" else f"tipo {a.dtype}"
            continue
        a = np.squeeze(a)
        if a.ndim == 0 or a.size == 1:
            skipped[k] = "scalare"
        elif a.ndim == 1:
            if len(a) == n:
                signals[k] = a.astype(float)
            else:
                skipped[k] = f"lunghezza {len(a)} ≠ time {n}"
        elif a.ndim == 2 and n in a.shape:
            cols = a if a.shape[0] == n else a.T
            for j in range(cols.shape[1]):
                signals[f"{k}[{j + 1}]"] = cols[:, j].astype(float)
        else:
            skipped[k] = f"dimensioni {a.shape} (time = {n})"
    if not signals:
        raise MatError(f"Nessun segnale lungo quanto 'time' ({n} campioni) in {Path(label).name}.")
    return MatSignals(name=name or Path(label).stem, source=label, time=t, signals=dict(sorted(signals.items())),
                      skipped=skipped)
