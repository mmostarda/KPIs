"""Lettura dei .mat di una manovra: i segnali da plottare, ciascuno con il suo tempo.

Formati: MATLAB v5/v7 (scipy) e v7.3 (HDF5, serve h5py). Nello stesso file possono convivere:

- **array** con il tempo nella variabile `time` (anche Time/TIME). Le matrici N×k (N = lunghezza di
  time) diventano k segnali `nome[1]`, …, `nome[k]`;
- **struct con tempo proprio**, come il formato Simulink "Structure with time":
  `Ax.time` e `Ax.signals.values` → segnale `Ax`. Se `signals` contiene più segnali (struct array) il
  nome è `Ax.<label>` (o `Ax(i)` senza label). Vanno bene anche `Ax.time` + `Ax.values`;
- **struct di array** (es. `veh.Ax`, `veh.Ay`): i campi diventano segnali `veh.Ax`, … con il tempo
  della struct (campo `time`) oppure, se manca, con la variabile `time` del file.

Ogni segnale tiene il suo tempo: il tempo "principale" del file è la variabile `time` oppure, se manca,
quello condiviso dal maggior numero di segnali. Le variabili non plottabili (scalari, lunghezze diverse dal
loro tempo, testo, oggetti MATLAB come timeseries o Simulink Dataset) vengono elencate con il motivo.
"""

from __future__ import annotations

import io
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np

MAX_DEPTH = 8          # livelli di struct annidate esplorati
MAX_ITEMS = 200        # elementi di un cell/struct array esplorati


class MatError(Exception):
    pass


@dataclass
class MatSignals:
    name: str                                   # etichetta (es. "NN")
    source: str                                 # percorso o nome del file
    time: np.ndarray                            # tempo principale
    signals: dict[str, np.ndarray]              # nome -> valori
    skipped: dict[str, str] = field(default_factory=dict)          # nome -> motivo
    times: dict[str, np.ndarray] = field(default_factory=dict)     # tempi dei segnali che non usano `time`
    origin: dict[str, str] = field(default_factory=dict)            # segnale -> file di provenienza (unione)

    def t_of(self, name: str) -> np.ndarray:
        """Tempo del segnale `name`."""
        return self.times.get(name, self.time)

    @property
    def t_range(self) -> tuple[float, float]:
        ts = [self.time, *self.times.values()]
        return float(min(t[0] for t in ts if len(t))), float(max(t[-1] for t in ts if len(t)))

    @property
    def n_time_bases(self) -> int:
        return 1 + len({id(t) for t in self.times.values()})

    @property
    def duration(self) -> float:
        lo, hi = self.t_range
        return hi - lo


# --------------------------------------------------------------------------------------------
# Lettura grezza: struct -> dict, struct array / cell -> list, testo -> str, numeri -> ndarray
# --------------------------------------------------------------------------------------------

class _Opaque(str):
    """Variabile non convertibile (il testo è il motivo)."""


OPAQUE_REASON = ("oggetto MATLAB (es. timeseries, Simulink Dataset): per leggerlo installa mat-io "
                 "(pip install mat-io), oppure salvalo come struct o array")


def _load_v5(data: bytes) -> dict[str, object]:
    from scipy.io import loadmat
    raw = loadmat(io.BytesIO(data), simplify_cells=True)
    out = {}
    for k, v in raw.items():
        if k.startswith("__"):
            continue
        out[k] = _from_v5(v)
    return out


def _from_v5(v, depth=0):
    if type(v).__name__ == "MatlabOpaque":
        return _Opaque(OPAQUE_REASON)
    if depth > MAX_DEPTH:
        return _Opaque("struct troppo annidata")
    if isinstance(v, dict):
        return {k: _from_v5(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [_from_v5(x, depth + 1) for x in v[:MAX_ITEMS]]
    if isinstance(v, np.ndarray) and v.dtype.kind == "O":          # cell/struct array non semplificato
        return [_from_v5(x, depth + 1) for x in v.ravel()[:MAX_ITEMS]]
    return v


def _load_v73(data: bytes) -> dict[str, object]:
    try:
        import h5py
    except ImportError as e:
        raise MatError("Il file è in formato MATLAB v7.3: per leggerlo installa h5py (pip install h5py), "
                       "oppure salvalo da MATLAB con save(..., '-v7').") from e
    with h5py.File(io.BytesIO(data), "r") as f:
        return {k: _from_h5(f, obj) for k, obj in f.items() if not k.startswith("#")}


def _h5_cls(obj) -> str:
    c = obj.attrs.get("MATLAB_class", b"")
    return c.decode() if isinstance(c, bytes) else str(c)


def _from_h5(f, obj, depth=0):
    import h5py
    if depth > MAX_DEPTH:
        return _Opaque("struct troppo annidata")
    cls = _h5_cls(obj)
    if isinstance(obj, h5py.Group):
        if obj.attrs.get("MATLAB_object_decode") is not None or cls not in ("", "struct"):
            return _Opaque(OPAQUE_REASON)
        fields = {k: c for k, c in obj.items() if not k.startswith("#")}
        # struct array: ogni campo è un dataset di riferimenti (uno per elemento)
        refs = {k: c for k, c in fields.items()
                if isinstance(c, h5py.Dataset) and c.dtype == h5py.ref_dtype and _h5_cls(c) != "cell"}
        if fields and len(refs) == len(fields):
            cols = {k: np.ravel(c[()]) for k, c in refs.items()}
            n = {len(v) for v in cols.values()}
            if len(n) == 1:
                items = [{k: _from_h5(f, f[cols[k][i]], depth + 1) for k in cols}
                         for i in range(min(n.pop(), MAX_ITEMS))]
                return items[0] if len(items) == 1 else items
        return {k: _from_h5(f, c, depth + 1) for k, c in fields.items()}
    # dataset
    if obj.attrs.get("MATLAB_object_decode") is not None:          # oggetto (es. timeseries): riferimenti
        return _Opaque(OPAQUE_REASON)
    if obj.attrs.get("MATLAB_empty"):
        return np.array([])
    if obj.dtype == h5py.ref_dtype:                                 # cell array
        return [_from_h5(f, f[r], depth + 1) for r in np.ravel(obj[()])[:MAX_ITEMS]]
    if cls == "char":
        return "".join(chr(c) for c in np.ravel(obj[()].T))
    if obj.dtype.kind not in "biuf":
        return _Opaque(f"tipo MATLAB '{cls or obj.dtype}'")
    return np.squeeze(np.asarray(obj[()]).T)                       # MATLAB salva per colonne


# --------------------------------------------------------------------------------------------
# Oggetti MATLAB (timeseries, Simulink Dataset, table/timetable) con la libreria mat-io, se installata
# --------------------------------------------------------------------------------------------

def _has_opaque(v, depth=0) -> bool:
    if isinstance(v, _Opaque) and str(v) == OPAQUE_REASON:
        return True
    if depth > MAX_DEPTH:
        return False
    if isinstance(v, dict):
        return any(_has_opaque(x, depth + 1) for x in v.values())
    if isinstance(v, list):
        return any(_has_opaque(x, depth + 1) for x in v)
    return False


def _load_matio(data: bytes) -> dict[str, object] | None:
    """Rilegge il file con mat-io (decodifica gli oggetti MATLAB). None se mat-io non è installata."""
    try:
        from matio import load_from_mat
    except ImportError:
        return None
    import os
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".mat")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        raw = load_from_mat(tmp)
    finally:
        os.remove(tmp)
    return {k: _from_matio(v) for k, v in raw.items() if not k.startswith("__")}


def _num_or_none(v):
    v = _from_matio(v)
    if isinstance(v, np.ndarray) and v.dtype.kind in "biuf" and v.size:
        return v
    if isinstance(v, (int, float, np.number)) and not isinstance(v, bool):
        return np.asarray(float(v))
    return None


def _props(v) -> dict:
    p = getattr(v, "properties", v)
    if isinstance(p, np.ndarray) and p.dtype == object and p.size == 1:
        p = p.ravel()[0]
    return p if isinstance(p, dict) else {}


def _timeseries(props: dict):
    """timeseries MATLAB -> {"time", "values"} (formato letto come struct con tempo proprio)."""
    data = next((d for d in (_num_or_none(props.get(k)) for k in ("Data", "Data_", "data")) if d is not None), None)
    if data is None:
        return _Opaque("timeseries senza dati leggibili")
    t = next((x for x in (_num_or_none(props.get(k)) for k in ("Time", "Time_", "time")) if x is not None), None)
    if t is None or t.size < 2:                                   # tempo uniforme: Start + Increment
        info = _props(props.get("TimeInfo"))
        start = _num_or_none(info.get("Start"))
        inc = _num_or_none(info.get("Increment"))
        n = _num_or_none(info.get("Length"))
        d = np.squeeze(data)
        n = int(n) if n is not None else (d.shape[0] if d.ndim else 1)
        if inc is None or not np.isfinite(float(inc)):
            return _Opaque("timeseries senza vettore tempo leggibile")
        t = float(start if start is not None else 0.0) + float(inc) * np.arange(n)
    return {"time": np.squeeze(t).astype(float), "values": data}


def _frame(df):
    """table/timetable (pandas) -> struct: timetable con tempo proprio (secondi), table senza."""
    import pandas as pd
    out: dict[str, object] = {}
    idx = df.index
    if isinstance(idx, pd.TimedeltaIndex):
        out["time"] = idx.total_seconds().to_numpy(float)
    elif isinstance(idx, pd.DatetimeIndex):
        out["time"] = (idx - idx[0]).total_seconds().to_numpy(float)
    for c in df.columns:
        col = df[c]
        if pd.api.types.is_numeric_dtype(col):
            out[str(c)] = col.to_numpy(float)
    return out


def _from_matio(v, depth=0):
    if depth > MAX_DEPTH:
        return _Opaque("struct troppo annidata")
    cls = getattr(v, "classname", None)
    if cls is not None and hasattr(v, "properties"):              # MatlabOpaque
        if cls == "timeseries":
            return _timeseries({k: x for k, x in _props(v).items()})
        p = _props(v)
        return {k: _from_matio(x, depth + 1) for k, x in p.items()} if p else _Opaque(f"oggetto MATLAB '{cls}'")
    try:
        import pandas as pd
        if isinstance(v, pd.DataFrame):
            return _frame(v)
    except ImportError:
        pass
    if isinstance(v, dict):
        return {k: _from_matio(x, depth + 1) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        items = [_from_matio(x, depth + 1) for x in list(v)[:MAX_ITEMS]]
        return items[0] if len(items) == 1 else items
    if isinstance(v, np.void) and v.dtype.names:                   # elemento di struct
        return {n: _from_matio(v[n], depth + 1) for n in v.dtype.names}
    if isinstance(v, np.ndarray):
        if v.dtype.names:                                          # struct (array)
            items = [{n: _from_matio(e[n], depth + 1) for n in v.dtype.names} for e in v.ravel()[:MAX_ITEMS]]
            return items[0] if len(items) == 1 else items
        if v.dtype.kind == "O":                                    # cell / array di oggetti
            items = [_from_matio(x, depth + 1) for x in v.ravel()[:MAX_ITEMS]]
            return items[0] if len(items) == 1 else items
        if v.dtype.kind == "U":
            return "".join(v.ravel().tolist())
        return np.squeeze(np.asarray(v))
    return v


# --------------------------------------------------------------------------------------------
# Estrazione dei segnali
# --------------------------------------------------------------------------------------------

def _get(d: dict, key: str):
    """Campo di una struct, senza badare a maiuscole/minuscole."""
    if key in d:
        return d[key]
    return next((v for k, v in d.items() if k.lower() == key), None)


def _time_vec(v) -> np.ndarray | None:
    if isinstance(v, np.ndarray) and v.dtype.kind in "biuf":
        a = np.squeeze(v)
        if a.ndim == 1 and len(a) > 1:
            return a.astype(float)
    return None


def _label(sig: dict) -> str:
    lab = _get(sig, "label")
    return lab.strip() if isinstance(lab, str) else ""


class _Collector:
    def __init__(self, global_t):
        self.global_t = global_t
        self.signals: dict[str, np.ndarray] = {}
        self.sig_t: dict[str, np.ndarray] = {}
        self.skipped: dict[str, str] = {}

    def add(self, name: str, v, t):
        if isinstance(v, _Opaque):
            self.skipped[name] = str(v)
            return
        if isinstance(v, str):
            self.skipped[name] = "testo"
            return
        a = np.asarray(v)
        if a.dtype.kind not in "biuf":
            self.skipped[name] = f"tipo {a.dtype}"
            return
        a = np.squeeze(a)
        if a.ndim == 0 or a.size <= 1:
            self.skipped[name] = "scalare" if a.size == 1 else "vuota"
            return
        if t is None:
            self.skipped[name] = "nessun tempo: manca la variabile 'time' e la struct non ha un campo time"
            return
        n = len(t)
        if a.ndim == 1:
            if len(a) == n:
                self._put(name, a, t)
            else:
                self.skipped[name] = f"lunghezza {len(a)} ≠ tempo {n}"
        elif a.ndim == 2 and n in a.shape:
            cols = a if a.shape[0] == n else a.T
            for j in range(cols.shape[1]):
                self._put(f"{name}[{j + 1}]", cols[:, j], t)
        else:
            self.skipped[name] = f"dimensioni {a.shape} (tempo = {n})"

    def _put(self, name, a, t):
        self.signals[name] = a.astype(float)
        self.sig_t[name] = t

    def walk(self, name: str, v, t, depth=0):
        if depth > MAX_DEPTH:
            self.skipped[name] = "struct troppo annidata"
            return
        if isinstance(v, list):                                    # struct array / cell
            for i, x in enumerate(v):
                self.walk(f"{name}({i + 1})", x, t, depth + 1)
            return
        if not isinstance(v, dict):
            self.add(name, v, t)
            return
        if not v:
            self.skipped[name] = "struct vuota"
            return
        own_t = _time_vec(_get(v, "time"))
        t_here = own_t if own_t is not None else t
        sigs = _get(v, "signals")
        values = _get(v, "values")
        if sigs is not None:                                       # Simulink "Structure (with time)"
            sigs = [sigs] if isinstance(sigs, dict) else sigs
            if not isinstance(sigs, list):
                self.walk(f"{name}.signals", sigs, t_here, depth + 1)
                return
            labels = [_label(s) if isinstance(s, dict) else "" for s in sigs]
            unique = all(labels) and len(set(labels)) == len(labels)
            for i, s in enumerate(sigs):
                sname = name if len(sigs) == 1 else (f"{name}.{labels[i]}" if unique else f"{name}({i + 1})")
                if isinstance(s, dict) and _get(s, "values") is not None:
                    self.add(sname, _get(s, "values"), t_here)
                else:
                    self.walk(sname, s, t_here, depth + 1)
        elif values is not None and not isinstance(values, (dict, list)):   # struct time + values
            self.add(name, values, t_here)
        else:                                                      # struct di segnali
            for k, x in v.items():
                if k.lower() == "time" and own_t is not None:
                    continue
                self.walk(f"{name}.{k}", x, t_here, depth + 1)


def _same_t(a: np.ndarray, b: np.ndarray) -> bool:
    return a is b or (a.shape == b.shape and np.allclose(a, b, rtol=0, atol=1e-9 * max(1.0, abs(a[-1]))))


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

    if _has_opaque(raw):               # oggetti MATLAB (timeseries…): prova con mat-io
        try:
            dec = _load_matio(data)
        except Exception as e:  # noqa: BLE001
            dec = None
            for k, v in raw.items():
                if _has_opaque(v):
                    raw[k] = _Opaque(f"oggetto MATLAB non decodificato da mat-io: {e}")
        if dec is not None:
            raw = dec

    tkey = next((k for k in raw if k == "time"), None) or next((k for k in raw if k.lower() == "time"), None)
    global_t = _time_vec(raw[tkey]) if tkey is not None else None

    col = _Collector(global_t)
    for k, v in raw.items():
        if k == tkey and global_t is not None:
            continue
        col.walk(k, v, global_t)

    if not col.signals:
        fname = Path(label).name
        if global_t is None:
            raise MatError(f"Nel file {fname} non c'è la variabile 'time' né una struct con tempo proprio "
                           "(campi time + signals.values). Variabili trovate: " + ", ".join(sorted(raw)[:30]))
        raise MatError(f"Nessun segnale lungo quanto 'time' ({len(global_t)} campioni) in {fname}.")

    # tempo principale: `time` del file, altrimenti quello condiviso dal maggior numero di segnali
    if global_t is not None:
        main = global_t
    else:
        groups: list[np.ndarray] = []
        count: Counter = Counter()
        for t in col.sig_t.values():
            g = next((i for i, x in enumerate(groups) if _same_t(x, t)), None)
            if g is None:
                groups.append(t)
                g = len(groups) - 1
            count[g] += 1
        main = groups[max(count, key=lambda g: (count[g], len(groups[g])))]

    # segnali con tempo diverso da quello principale; tempi uguali condivisi (stesso oggetto)
    bases: list[np.ndarray] = []
    times: dict[str, np.ndarray] = {}
    for s, t in col.sig_t.items():
        if _same_t(main, t):
            continue
        b = next((x for x in bases if _same_t(x, t)), None)
        if b is None:
            bases.append(t)
            b = t
        times[s] = b

    order = sorted(col.signals, key=str.lower)
    return MatSignals(name=name or Path(label).stem, source=label, time=main,
                      signals={s: col.signals[s] for s in order}, skipped=col.skipped,
                      times={s: times[s] for s in order if s in times})


def merge(parts: list[tuple[str, MatSignals]], name: str = "") -> MatSignals:
    """Unisce più .mat della stessa manovra (es. il file completo e il _Sensify).

    Il tempo principale è quello del primo file; ogni segnale tiene il suo tempo. Se un nome c'è già,
    il segnale del file successivo diventa `<etichetta file>.<nome>` (es. `Sensify.Ax`)."""
    if not parts:
        raise MatError("Nessun file da unire.")
    if len(parts) == 1:
        tag, m = parts[0]
        return MatSignals(name=name or m.name, source=m.source, time=m.time, signals=dict(m.signals),
                          skipped=dict(m.skipped), times=dict(m.times), origin={s: tag for s in m.signals})
    main = parts[0][1].time
    signals, times, origin, skipped = {}, {}, {}, {}
    bases: list[np.ndarray] = []
    for tag, m in parts:
        for s, v in m.signals.items():
            out = s if s not in signals else f"{tag}.{s}"
            k = 2
            while out in signals:
                out, k = f"{tag}{k}.{s}", k + 1
            signals[out], origin[out] = v, tag
            t = m.t_of(s)
            if not _same_t(main, t):
                b = next((x for x in bases if _same_t(x, t)), None)
                if b is None:
                    bases.append(t)
                    b = t
                times[out] = b
        for s, why in m.skipped.items():
            skipped[f"{tag}: {s}"] = why
    return MatSignals(name=name or parts[0][1].name, source="; ".join(m.source for _, m in parts), time=main,
                      signals=signals, skipped=skipped, times=times, origin=origin)
