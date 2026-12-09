"""Confronto tra due PerfTable e suggerimenti su cluster, KPI e manovre più rappresentativi.

Metriche usate (tutte calcolate test per test, sui test presenti e validi in entrambi i file):

- Δ        = B − A
- Δ% rob.  = (B − A) / max((|A| + |B|) / 2, soglia_KPI)
  soglia_KPI = 5% del 95° percentile di |valore| di quel KPI su tutti i test: evita percentuali
  enormi quando i valori sono vicini a zero (es. 0.001 → 0.002 non è "+100%").
- per (cluster, KPI):
  * mediana Δ%         quanto cambia in modo tipico
  * coerenza segno     |#aumenti − #diminuzioni| / n  (1 = tutti i test vanno nella stessa direzione)
  * p segno            test dei segni bilaterale (indicativo: con pochi test non può essere piccolo)
  * punteggio          |mediana Δ%| × coerenza × √(min(n, 5)/5)
    → alto quando la differenza è grande, sistematica e misurata su abbastanza manovre.
- KPI "non informativo" nel cluster: costante (es. sempre 0) o mancante in entrambi i file.
- KPI ridondante: correlazione |r| ≥ 0.95 con un KPI già suggerito nello stesso cluster (n ≥ 4).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import comb, sqrt

import numpy as np
import pandas as pd

from .clusters import GROUP_COLS, LEVELS, classify_index, sort_key
from .loader import KpiInfo, PerfTable, kpi_infos

FLOOR_FRACTION = 0.05      # soglia per Δ% robusto, frazione del P95 di |valore|
NOISE_REL = 0.005          # |Δ%| sotto lo 0.5% = nessuna variazione
REDUNDANT_R = 0.95
STRONG_REL = 0.10          # |Δ%| ≥ 10% = differenza marcata
MIN_N_GOOD = 3             # sotto questo numero di test il cluster è "poco popolato"


@dataclass
class Comparison:
    a: PerfTable
    b: PerfTable
    kpis: dict[str, KpiInfo]          # codice -> info (ordine delle colonne del file A)
    tests: pd.DataFrame               # indice TestName: GROUP_COLS (cluster, subcluster, aderenza, …), in_a, in_b, paired
    long: pd.DataFrame                # una riga per (test, KPI, file): valori per i box plot
    paired: pd.DataFrame              # una riga per (test, KPI) presente in entrambi: va, vb, delta, rel
    log: list[str] = field(default_factory=list)

    @property
    def labels(self) -> tuple[str, str]:
        return self.a.name, self.b.name


def subset_kpis(cmp: Comparison, codes) -> Comparison:
    """Stesso confronto ristretto ai KPI indicati (ordine originale delle colonne)."""
    keep = [k for k in cmp.kpis if k in set(codes)]
    if len(keep) == len(cmp.kpis):
        return cmp
    s = set(keep)
    return replace(cmp, kpis={k: cmp.kpis[k] for k in keep}, long=cmp.long[cmp.long.kpi.isin(s)],
                   paired=cmp.paired[cmp.paired.kpi.isin(s)],
                   log=cmp.log + [f"Filtro KPI: {len(keep)} KPI inclusi su {len(cmp.kpis)}"])


def order_kpis(cmp: Comparison, codes) -> Comparison:
    """Stesso confronto con i KPI nell'ordine indicato (quelli non elencati in coda, nell'ordine attuale).
    L'ordine di cmp.kpis è quello di matrici, tabelle e report."""
    first = [k for k in dict.fromkeys(codes) if k in cmp.kpis]
    order = first + [k for k in cmp.kpis if k not in set(first)]
    if order == list(cmp.kpis):
        return cmp
    return replace(cmp, kpis={k: cmp.kpis[k] for k in order})


def match_kpis(cmp: Comparison, query: str) -> list[str]:
    """KPI il cui codice o nome contiene uno dei termini (separati da virgola), maiuscole indifferenti.
    Un termine che coincide esattamente con un codice seleziona solo quel codice."""
    terms = [t.strip().lower() for t in query.split(",") if t.strip()]
    out = []
    for k, info in cmp.kpis.items():
        for t in terms:
            if t == k.lower() or (t not in {c.lower() for c in cmp.kpis} and t in info.label.lower()):
                out.append(k)
                break
    return out


def constant_kpis(cmp: Comparison) -> list[str]:
    """KPI costanti (o vuoti) in tutte le manovre confrontate di entrambi i file."""
    n = cmp.long.groupby("kpi").value.nunique()
    return [k for k in cmp.kpis if n.get(k, 0) <= 1]


def _unique_names(a: PerfTable, b: PerfTable) -> None:
    if a.name == b.name:
        a.name, b.name = f"{a.name} (1)", f"{b.name} (2)"


def build_comparison(a: PerfTable, b: PerfTable, mapping: dict[str, KpiInfo] | None = None,
                     only_common: bool = True) -> Comparison:
    """Allinea i due file per TestName e calcola i delta.

    only_common=True: un test scartato (rosso o assente) in un file viene tolto anche dall'altro,
    così i box plot confrontano esattamente le stesse manovre.
    """
    _unique_names(a, b)
    log: list[str] = []
    for t in (a, b):
        log.append(f"{t.name}: {len(t.data) + len(t.removed_red)} test letti, {len(t.removed_red)} scartati "
                   f"perché in rosso" + (f" ({', '.join(t.removed_red)})" if t.removed_red else ""))
        log += [f"{t.name}: {w}" for w in t.warnings]

    codes = [c for c in a.data.columns if c in b.data.columns]
    only_a = [c for c in a.data.columns if c not in b.data.columns]
    only_b = [c for c in b.data.columns if c not in a.data.columns]
    if only_a or only_b:
        log.append(f"Colonne non in comune ignorate: {only_a + only_b}")

    all_tests = list(dict.fromkeys(list(a.data.index) + list(b.data.index)))
    tests = classify_index(all_tests)
    tests["in_a"] = tests.index.isin(a.data.index)
    tests["in_b"] = tests.index.isin(b.data.index)
    tests["paired"] = tests.in_a & tests.in_b
    lone = tests.index[~tests.paired].tolist()
    if lone:
        what = "esclusi dal confronto" if only_common else "mostrati solo nei box plot"
        log.append(f"Test validi in un solo file ({what}): {', '.join(lone)}")
    if only_common:
        tests = tests[tests.paired]
    log.append(f"Test confrontati: {int(tests.paired.sum())}")

    frames = []
    for t in (a, b):
        d = t.data.loc[t.data.index.intersection(tests.index), codes]
        m = d.reset_index().melt(id_vars="TestName", var_name="kpi", value_name="value")
        m["file"] = t.name
        frames.append(m)
    long = pd.concat(frames, ignore_index=True).dropna(subset=["value"])
    long = long.join(tests[GROUP_COLS], on="TestName")

    common = tests.index[tests.paired]
    va = a.data.loc[common, codes]
    vb = b.data.loc[common, codes]
    pa = va.reset_index().melt(id_vars="TestName", var_name="kpi", value_name="va")
    pb = vb.reset_index().melt(id_vars="TestName", var_name="kpi", value_name="vb")
    paired = pa.merge(pb, on=["TestName", "kpi"]).dropna(subset=["va", "vb"])
    paired = paired.join(tests[GROUP_COLS], on="TestName")

    # soglia per KPI dal P95 dei valori assoluti di entrambi i file
    p95 = long.assign(av=long.value.abs()).groupby("kpi").av.quantile(0.95)
    floor = (p95 * FLOOR_FRACTION).reindex(paired.kpi).to_numpy()
    floor = np.where(floor > 0, floor, 1e-12)
    paired["delta"] = paired.vb - paired.va
    scale = np.maximum((paired.va.abs() + paired.vb.abs()) / 2, floor)
    paired["rel"] = np.where(paired.delta == 0, 0.0, paired.delta / scale)

    return Comparison(a=a, b=b, kpis=kpi_infos(codes, mapping or {}), tests=tests, long=long,
                      paired=paired, log=log)


# --------------------------------------------------------------------------------------------
# Statistiche
# --------------------------------------------------------------------------------------------

def sign_test_p(pos: int, neg: int) -> float:
    """p bilaterale del test dei segni (esatto, binomiale con p = 0.5)."""
    n = pos + neg
    if n == 0:
        return 1.0
    k = min(pos, neg)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def _verdict(med: float, info: KpiInfo, b_name: str) -> str:
    if abs(med) < NOISE_REL or not info.better:
        return ""
    lower_is_better = info.better == "basso"
    improves = (med < 0) == lower_is_better
    return f"{b_name} migliore" if improves else f"{b_name} peggiore"


def kpi_stats(cmp: Comparison, level: str = "cluster") -> pd.DataFrame:
    """Statistiche per (gruppo, KPI). level = una chiave di clusters.LEVELS (cluster, subcluster, aderenza…)."""
    rows = []
    vals = cmp.long
    for (grp, kpi), g in cmp.paired.groupby([level, "kpi"], sort=False):
        n = len(g)
        allv = vals[(vals[level] == grp) & (vals.kpi == kpi)].value
        informative = n > 0 and allv.nunique() > 1
        rel = g.rel.to_numpy()
        pos = int((rel > NOISE_REL).sum())
        neg = int((rel < -NOISE_REL).sum())
        med = float(np.median(rel)) if n else np.nan
        cons = abs(pos - neg) / n if n else 0.0
        score = abs(med) * cons * sqrt(min(n, 5) / 5) if informative else 0.0
        info = cmp.kpis[kpi]
        rows.append(dict(group=grp, kpi=kpi, kpi_label=info.label, n=n, informative=informative,
                         median_A=float(g.va.median()), median_B=float(g.vb.median()),
                         median_delta=float(g.delta.median()), median_rel=med,
                         max_abs_rel=float(np.abs(rel).max()) if n else np.nan,
                         n_up=pos, n_down=neg, consistency=cons, p_sign=sign_test_p(pos, neg),
                         score=score, verdict=_verdict(med, info, cmp.b.name)))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["_o"] = df.group.map(sort_key)
    return df.sort_values(["_o", "score"], ascending=[True, False]).drop(columns="_o").reset_index(drop=True)


def _corr_redundant(cmp: Comparison, level: str, grp: str, chosen: list[str], cand: str) -> str | None:
    """KPI già scelto con cui `cand` è fortemente correlato nel gruppo (valori di entrambi i file)."""
    sub = cmp.long[cmp.long[level] == grp]
    if sub.TestName.nunique() < 4:
        return None
    wide = sub.pivot_table(index=["TestName", "file"], columns="kpi", values="value")
    if cand not in wide:
        return None
    for c in chosen:
        if c in wide:
            pair = wide[[c, cand]].dropna()
            if len(pair) >= 4 and pair[c].std() > 0 and pair[cand].std() > 0:
                r = pair[c].corr(pair[cand])
                if abs(r) >= REDUNDANT_R:
                    return c
    return None


def recommend_kpis(cmp: Comparison, stats: pd.DataFrame, level: str = "cluster", top: int = 5) -> pd.DataFrame:
    """Per ogni gruppo i `top` KPI con punteggio più alto, saltando quelli ridondanti."""
    out = []
    for grp, g in stats[stats.informative].groupby("group", sort=False):
        chosen: list[str] = []
        for _, r in g.sort_values("score", ascending=False).iterrows():
            if r.score <= 0:
                break
            red = _corr_redundant(cmp, level, grp, chosen, r.kpi)
            if red:
                continue
            chosen.append(r.kpi)
            out.append(r.to_dict() | {"rank": len(chosen)})
            if len(chosen) >= top:
                break
    return pd.DataFrame(out)


def rank_groups(cmp: Comparison, stats: pd.DataFrame, level: str = "cluster") -> pd.DataFrame:
    """Classifica dei cluster: quanto e quanto sistematicamente differiscono i due file."""
    rows = []
    for grp, g in stats.groupby("group", sort=False):
        inf = g[g.informative]
        n = int(cmp.tests[cmp.tests[level] == grp].paired.sum())
        top5 = inf.score.nlargest(5)
        strong = inf[(inf.median_rel.abs() >= STRONG_REL) & (inf.consistency >= 0.6)]
        rows.append(dict(group=grp, n_tests=n, kpi_informativi=len(inf), kpi_non_informativi=len(g) - len(inf),
                         kpi_differenza_marcata=len(strong),
                         mediana_abs_rel=float(inf.median_rel.abs().median()) if len(inf) else np.nan,
                         score=float(top5.mean()) if len(top5) else 0.0,
                         note="pochi test: guarda le singole manovre" if n < MIN_N_GOOD else ""))
    df = pd.DataFrame(rows)
    # prima i cluster con abbastanza manovre, poi per punteggio
    df["_ok"] = df.n_tests >= MIN_N_GOOD
    return df.sort_values(["_ok", "score"], ascending=False).drop(columns="_ok").reset_index(drop=True)


def rank_kpis_global(stats: pd.DataFrame) -> pd.DataFrame:
    """KPI più rappresentativi in generale: punteggio medio pesato sui test, e in quanti cluster spiccano."""
    inf = stats[stats.informative]
    rows = []
    for kpi, g in inf.groupby("kpi", sort=False):
        w = g.n.clip(upper=5)
        # penalizza i KPI misurati su poche manovre in tutto (es. presenti in un solo cluster da 2 test)
        coverage = min(int(g.n.sum()), 10) / 10
        rows.append(dict(kpi=kpi, kpi_label=g.kpi_label.iloc[0], manovre=int(g.n.sum()), cluster_informativi=len(g),
                         cluster_differenza_marcata=int(((g.median_rel.abs() >= STRONG_REL)
                                                         & (g.consistency >= 0.6)).sum()),
                         score=float((g.score * w).sum() / w.sum()) * coverage,
                         miglior_cluster=g.loc[g.score.idxmax(), "group"]))
    return pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)


def informative_pairs(cmp: Comparison, level: str = "cluster") -> pd.DataFrame:
    """Righe di `paired` solo per i KPI informativi nel loro gruppo."""
    stats = kpi_stats(cmp, level)
    ok = set(map(tuple, stats.loc[stats.informative, ["group", "kpi"]].to_numpy()))
    p = cmp.paired
    return p[[(g, k) in ok for g, k in zip(p[level], p.kpi)]]


def rank_maneuvers(cmp: Comparison) -> pd.DataFrame:
    """Manovre in cui i due file differiscono di più (su tutti i KPI informativi del loro cluster)."""
    p = informative_pairs(cmp)
    rows = []
    for test, g in p.groupby("TestName", sort=False):
        a = g.rel.abs()
        top = g.loc[a.nlargest(3).index]
        rows.append(dict(TestName=test, cluster=g.cluster.iloc[0], subcluster=g.subcluster.iloc[0],
                         kpi_valutati=len(g), mediana_abs_rel=float(a.median()),
                         kpi_differenza_marcata=int((a >= STRONG_REL).sum()),
                         kpi_principali=", ".join(f"{cmp.kpis[k].label} ({r:+.0%})"
                                                  for k, r in zip(top.kpi, top.rel))))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # anomalia: la manovra differisce molto più delle altre del suo cluster
    med_cluster = df.groupby("cluster").mediana_abs_rel.transform("median")
    df["rispetto_al_cluster"] = df.mediana_abs_rel / med_cluster.replace(0, np.nan)
    return df.sort_values("mediana_abs_rel", ascending=False).reset_index(drop=True)


def top_pairs(cmp: Comparison, top: int = 15) -> pd.DataFrame:
    """Coppie manovra × KPI con la differenza relativa più grande."""
    p = informative_pairs(cmp).copy()
    p["abs_rel"] = p.rel.abs()
    p = p.nlargest(top, "abs_rel")
    p["kpi_label"] = p.kpi.map(lambda k: cmp.kpis[k].label)
    return p[["TestName", "cluster", "kpi", "kpi_label", "va", "vb", "delta", "rel"]].reset_index(drop=True)


def with_kpi_names(df: pd.DataFrame, cmp: Comparison, keep_code: bool = False) -> pd.DataFrame:
    """Per le tabelle da mostrare: colonna 'KPI' con il nome dal mapping (o il codice se manca)
    al posto delle colonne kpi / kpi_label. keep_code=True tiene anche il codice come 'Colonna'."""
    if "kpi" not in df:
        return df
    df = df.drop(columns=["kpi_label"], errors="ignore").copy()
    df.insert(df.columns.get_loc("kpi"), "KPI", df.kpi.map(lambda k: cmp.kpis[k].label))
    return df.rename(columns={"kpi": "Colonna"}) if keep_code else df.drop(columns="kpi")


def text_summary(cmp: Comparison, level: str = "cluster") -> list[str]:
    """Suggerimenti in italiano, pronti da leggere."""
    a, b = cmp.labels
    stats = kpi_stats(cmp, level)
    groups = rank_groups(cmp, stats, level)
    rec = recommend_kpis(cmp, stats, level, top=3)
    glob = rank_kpis_global(stats)
    man = rank_maneuvers(cmp)
    pairs = top_pairs(cmp, 5)
    lines: list[str] = []

    allrel = informative_pairs(cmp, level).rel.abs()
    if len(allrel):
        lines.append(f"In generale {b} differisce da {a} di una mediana di {allrel.median():.1%} per KPI "
                     f"(il 90% delle differenze è sotto {allrel.quantile(0.9):.1%}).")
    good = groups[(groups.n_tests >= MIN_N_GOOD) & (groups.score > 0)]
    if len(good):
        g0 = good.iloc[0]
        marked = (f"{g0.kpi_differenza_marcata} KPI con differenza ≥10% e coerente" if g0.kpi_differenza_marcata
                  else "differenze contenute ma sistematiche")
        lines.append(f"Cluster più rappresentativo per il confronto {a} vs {b}: **{g0.group}** "
                     f"({g0.n_tests} manovre, {marked}).")
        if len(good) > 1:
            others = ", ".join(f"{r.group} ({r.n_tests} manovre)" for r in good.iloc[1:3].itertuples())
            lines.append(f"Poi: {others}.")
    thin = groups[groups.n_tests < MIN_N_GOOD]
    if len(thin) and level != "manovra":
        lines.append("Cluster con meno di 3 manovre (box plot poco significativi, meglio la vista per manovra): "
                     + ", ".join(f"{r.group} ({r.n_tests})" for r in thin.itertuples()) + ".")
    for grp in good.group.tolist()[:3]:
        r = rec[rec.group == grp] if len(rec) else rec
        if len(r):
            kp = "; ".join(f"{x.kpi_label} (mediana {x.median_rel:+.1%}, {x.n_up}↑/{x.n_down}↓"
                           + (f", {x.verdict}" if x.verdict else "") + ")" for x in r.itertuples())
            lines.append(f"KPI da guardare in {grp}: {kp}.")
    if level == "cluster":
        # un cluster con KPI poco coerenti ma sotto-cluster coerenti: meglio separarli
        sub = rank_groups(cmp, kpi_stats(cmp, "subcluster"), "subcluster")
        for grp in good.group:
            parts = sub[sub.group.str.startswith(grp + " · ")]
            if len(parts) > 1 and parts.score.max() > 1.5 * good.set_index("group").score[grp]:
                best = parts.iloc[0]
                lines.append(f"{grp}: i sotto-cluster si comportano in modo diverso, conviene confrontarli "
                             f"separatamente (il più diverso è {best.group.split(' · ')[1]}, "
                             f"{best.n_tests} manovre).")
    if len(glob):
        lines.append("KPI più rappresentativi in generale: "
                     + ", ".join(f"{r.kpi_label}" for r in glob.head(5).itertuples()) + ".")
    non_inf = stats.groupby("kpi").informative.any()
    dead = [cmp.kpis[k].label for k, v in non_inf.items() if not v]
    if dead:
        lines.append("KPI sempre costanti/vuoti (si possono ignorare): " + ", ".join(dead) + ".")
    if len(man):
        lines.append("Manovre con le differenze maggiori: "
                     + "; ".join(f"{r.TestName} (mediana |Δ%| {r.mediana_abs_rel:.1%}, "
                                 f"{r.kpi_differenza_marcata} KPI oltre il 10%)" for r in man.head(3).itertuples())
                     + ".")
    if len(pairs):
        lines.append("Coppie manovra × KPI più diverse: "
                     + "; ".join(f"{r.TestName} · {r.kpi_label}: {r.va:.4g} → {r.vb:.4g} ({r.rel:+.0%})"
                                 for r in pairs.head(3).itertuples()) + ".")
    return lines


def maneuver_kpi_table(cmp: Comparison, test: str, hide_zero: bool = True) -> pd.DataFrame:
    """Matrice KPI di una manovra: valore A, B, Δ, Δ% ed esito (secondo 'Migliore' del mapping).

    hide_zero: toglie i KPI che valgono 0 in entrambi i file."""
    p = cmp.paired[cmp.paired.TestName == test]
    if hide_zero:
        p = p[(p.va != 0) | (p.vb != 0)]
    order = {k: i for i, k in enumerate(cmp.kpis)}
    p = p.assign(_o=p.kpi.map(order)).sort_values("_o")
    a, b = cmp.labels
    return pd.DataFrame({
        "kpi": p.kpi.to_numpy(),
        "KPI": [cmp.kpis[k].label for k in p.kpi],
        "va": p.va.to_numpy(), "vb": p.vb.to_numpy(), "delta": p.delta.to_numpy(), "rel": p.rel.to_numpy(),
        "esito": [_verdict(r, cmp.kpis[k], b) for k, r in zip(p.kpi, p.rel)],
    })


# --------------------------------------------------------------------------------------------
# Trend con l'aderenza
# --------------------------------------------------------------------------------------------

MU_X = {
    "mu1": "µ1 (prima aderenza)",
    "mu2": "µ2 (seconda aderenza)",
    "mu_mean": "µ medio",
    "dmu": "Δµ = µ2 − µ1",
}


def mu_values(cmp: Comparison, x: str = "mu2", tests=None) -> pd.DataFrame:
    """Una riga per (test, KPI) appaiato con l'aderenza x, i valori A/B e il Δ%; solo test con aderenza nel nome."""
    p = cmp.paired.dropna(subset=["mu1", "mu2"])
    if tests is not None:
        p = p[p.TestName.isin(set(tests))]
    xv = {"mu1": p.mu1, "mu2": p.mu2, "mu_mean": (p.mu1 + p.mu2) / 2, "dmu": p.mu2 - p.mu1}[x]
    return p.assign(x=xv.round(4))


def _spearman(x: pd.Series, y: pd.Series) -> float:
    ok = x.notna() & y.notna()
    x, y = x[ok], y[ok]
    if len(x) < 3 or x.nunique() < 2 or y.nunique() < 2:
        return float("nan")
    return float(x.rank().corr(y.rank()))


def trend_table(cmp: Comparison, x: str = "mu2", tests=None) -> pd.DataFrame:
    """Per ogni KPI: correlazione di rango (Spearman) tra l'aderenza x e il valore di A, di B e il Δ%.
    ρ vicino a ±1 = il KPI cresce/cala in modo monotono con l'aderenza; trend = max |ρ| tra A e B."""
    d = mu_values(cmp, x, tests)
    rows = []
    for k in cmp.kpis:
        g = d[d.kpi == k]
        if g.empty:
            continue
        ra, rb, rr = _spearman(g.x, g.va), _spearman(g.x, g.vb), _spearman(g.x, g.rel)
        rows.append({"kpi": k, "n": int(g.TestName.nunique()), "livelli_mu": int(g.x.nunique()),
                     "rho_A": ra, "rho_B": rb, "rho_delta": rr,
                     "trend": np.nanmax(np.abs([ra, rb])) if np.isfinite([ra, rb]).any() else np.nan})
    return pd.DataFrame(rows, columns=["kpi", "n", "livelli_mu", "rho_A", "rho_B", "rho_delta", "trend"])
