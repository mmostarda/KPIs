"""Cartelle con i log delle manovre: una sottocartella per manovra, con dentro il file `<manovra>_Sensify.mat`.

    BL18_1_NN_mu02/
        MeshR0_JpMu1to02_V100kph/
            MeshR0_JpMu1to02_V100kph.mat            <- ignorato
            MeshR0_JpMu1to02_V100kph_Sensify.mat    <- segnali usati
            ...
        MeshR100_SpMu1to02_V65kph/
            ...

Le manovre delle due cartelle (opzione A e B) vengono appaiate per nome.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .clusters import classify, sort_key  # noqa: F401 (classify usato anche dall'app)

SUFFIX = "_Sensify"


@dataclass
class ManeuverFolder:
    root: str
    files: dict[str, Path] = field(default_factory=dict)     # manovra -> file _Sensify.mat
    warnings: list[str] = field(default_factory=list)


def maneuver_name(p: Path) -> str:
    """'MeshR0_JpMu1to02_V100kph_Sensify.mat' -> 'MeshR0_JpMu1to02_V100kph'."""
    stem = p.stem
    return stem[: -len(SUFFIX)] if stem.lower().endswith(SUFFIX.lower()) else stem


def scan(root: str | Path, max_depth: int = 3) -> ManeuverFolder:
    """Trova i file *_Sensify.mat nella cartella e nelle sottocartelle (fino a `max_depth` livelli)."""
    root = Path(str(root).strip().strip('"'))
    out = ManeuverFolder(str(root))
    if not root.is_dir():
        out.warnings.append(f"Cartella non trovata: {root}")
        return out
    found: list[Path] = []
    level = [root]
    for _ in range(max_depth + 1):
        nxt = []
        for d in level:
            try:
                entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
            except OSError as e:
                out.warnings.append(f"Cartella non leggibile: {d} ({e})")
                continue
            for p in entries:
                if p.is_dir():
                    nxt.append(p)
                elif p.suffix.lower() == ".mat" and p.stem.lower().endswith(SUFFIX.lower()):
                    found.append(p)
        level = nxt
    for p in found:
        name = maneuver_name(p)
        if name in out.files:
            out.warnings.append(f"Manovra '{name}' trovata due volte: uso {out.files[name]}, ignoro {p}")
            continue
        out.files[name] = p
    if not out.files:
        out.warnings.append(f"Nessun file *{SUFFIX}.mat in {root} (né nelle sottocartelle).")
    return out


def pair(a: ManeuverFolder | None, b: ManeuverFolder | None) -> list[dict]:
    """Elenco delle manovre (unione delle due cartelle) ordinate per cluster, con dove sono presenti."""
    fa = a.files if a else {}
    fb = b.files if b else {}
    rows = []
    for name in set(fa) | set(fb):
        cl, sub = classify(name)
        rows.append({"maneuver": name, "cluster": cl, "subcluster": sub,
                     "A": fa.get(name), "B": fb.get(name)})
    rows.sort(key=lambda r: (sort_key(r["subcluster"]), r["maneuver"].lower()))
    return rows


def maneuver_figure(mats: dict, panels: list[dict], calc_text: str = "", **plot_kw):
    """Grafico di confronto di una manovra con le impostazioni correnti (calcoli compresi).

    `mats` = {"A": MatSignals | None, "B": MatSignals | None}. Restituisce (figura, errori dei calcoli)."""
    from . import calc, plots
    defs = calc.parse(calc_text)
    errors: list[str] = []
    out = {}
    for k, m in mats.items():
        if m is None:
            out[k] = None
            continue
        r = calc.evaluate(defs, m)
        errors += [f"riga {ln} ({m.name}): {msg}" for ln, msg in r.errors.items()]
        out[k] = calc.with_derived(m, r)
    return plots.timeseries(out, panels, **plot_kw), errors
