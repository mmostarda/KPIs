"""Cartelle con i log delle manovre: una sottocartella per manovra con i suoi file .mat.

    BL18_1_NN_mu02/
        MeshR0_JpMu1to02_V100kph/
            MeshR0_JpMu1to02_V100kph.mat            <- file "principale"
            MeshR0_JpMu1to02_V100kph_Sensify.mat    <- file "Sensify"
            ...
        MeshR100_SpMu1to02_V65kph/
            ...

I .mat della stessa manovra vengono uniti: i segnali di tutti i file sono disponibili insieme.
Ogni file ha un'etichetta presa da quello che segue il nome della manovra (`_Sensify` -> "Sensify";
nessun suffisso -> "principale"). Le manovre delle due cartelle (opzione A e B) vengono appaiate per nome.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .clusters import classify, sort_key  # noqa: F401 (classify usato anche dall'app)

SUFFIX = "_Sensify"
MAIN_TAG = "principale"


@dataclass
class ManeuverFolder:
    root: str
    files: dict[str, dict[str, Path]] = field(default_factory=dict)   # manovra -> {etichetta: file .mat}
    warnings: list[str] = field(default_factory=list)

    @property
    def tags(self) -> list[str]:
        return sort_tags({t for f in self.files.values() for t in f})


def sort_tags(tags) -> list[str]:
    """Prima il file principale, poi Sensify, poi gli altri in ordine alfabetico."""
    return sorted(tags, key=lambda t: (t != MAIN_TAG, t.lower() != SUFFIX.strip("_").lower(), t.lower()))


def maneuver_name(p: Path) -> str:
    """'MeshR0_JpMu1to02_V100kph_Sensify.mat' -> 'MeshR0_JpMu1to02_V100kph'."""
    stem = p.stem
    return stem[: -len(SUFFIX)] if stem.lower().endswith(SUFFIX.lower()) else stem


def file_tag(p: Path, maneuver: str) -> str:
    """Etichetta del file nella manovra: 'Sensify' per <manovra>_Sensify.mat, 'principale' per <manovra>.mat."""
    stem = p.stem
    if stem.lower().startswith(maneuver.lower()):
        rest = stem[len(maneuver):].strip("_ -")
        return rest or MAIN_TAG
    return stem


def scan(root: str | Path, max_depth: int = 3) -> ManeuverFolder:
    """Trova le manovre: ogni cartella (fino a `max_depth` livelli) che contiene file .mat è una manovra, con il
    nome della cartella. I .mat messi direttamente nella cartella scelta sono raggruppati per nome del file."""
    root = Path(str(root).strip().strip('"'))
    out = ManeuverFolder(str(root))
    if not root.is_dir():
        out.warnings.append(f"Cartella non trovata: {root}")
        return out
    level = [root]
    for _ in range(max_depth + 1):
        nxt = []
        for d in level:
            try:
                entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
            except OSError as e:
                out.warnings.append(f"Cartella non leggibile: {d} ({e})")
                continue
            mats = [p for p in entries if p.is_file() and p.suffix.lower() == ".mat"]
            nxt += [p for p in entries if p.is_dir()]
            groups: dict[str, list[Path]] = {}
            for p in mats:
                groups.setdefault(d.name if d != root else maneuver_name(p), []).append(p)
            for man, ps in groups.items():
                if man in out.files:
                    out.warnings.append(f"Manovra '{man}' trovata due volte: uso {next(iter(out.files[man].values())).parent}, "
                                        f"ignoro {d}")
                    continue
                tags = {file_tag(p, man): p for p in ps}
                out.files[man] = {t: tags[t] for t in sort_tags(tags)}
        level = nxt
    if not out.files:
        out.warnings.append(f"Nessun file .mat in {root} (né nelle sottocartelle).")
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
