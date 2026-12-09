"""Grafici plotly per il confronto (usati sia dalla GUI sia dal report HTML)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .analysis import Comparison
from .clusters import LEVELS, sort_key

# due colori ben distinguibili anche per daltonici (blu / arancio)
COLORS = ("#2F6DB5", "#E07B26")
GRID = "rgba(128,128,128,0.25)"
# colori "semantici" del Δ (gli stessi estremi della scala RdBu della heatmap)
WORSE, BETTER = "#B2182B", "#2166AC"


def direction_sign(info) -> int:
    """+1 se un aumento è peggiorativo o la direzione non è definita (rosso = +, blu = −),
    −1 se un aumento è migliorativo (Migliore = alto): così il blu indica sempre un miglioramento."""
    return -1 if info.better == "alto" else 1


def _arrow(info) -> str:
    return {"basso": " ↓", "alto": " ↑"}.get(info.better, "")


def _layout(fig: go.Figure, title: str, height: int) -> go.Figure:
    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=16)), height=height,
                      template="plotly_white", boxmode="overlay", legend=dict(orientation="h", y=1.08, x=1,
                                                                            xanchor="right"),
                      margin=dict(l=60, r=20, t=80, b=40), font=dict(size=12))
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID)
    return fig


def _boxes(fig, d: pd.DataFrame, names: tuple[str, str], row=None, col=None, x=None, legend=True):
    # linee grigie che uniscono la stessa manovra nei due file (si vede se cambia sempre nello stesso verso)
    w = d.pivot_table(index="TestName", columns="file", values="value")
    if x is not None and all(n in w for n in names):
        w = w.dropna(subset=list(names))
        xs, ys, tx = [], [], []
        for t, r in w.iterrows():
            xs += [names[0], names[1], None]
            ys += [r[names[0]], r[names[1]], None]
            tx += [t, t, None]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="rgba(120,120,120,0.45)", width=1),
                                 text=tx, hoverinfo="text", showlegend=False), row=row, col=col)
    for i, name in enumerate(names):
        s = d[d.file == name]
        fig.add_trace(go.Box(
            y=s.value, x=x(s) if x else None, name=name, legendgroup=name, showlegend=legend,
            marker=dict(color=COLORS[i], size=6, opacity=0.8), line=dict(color=COLORS[i]),
            fillcolor=_alpha(COLORS[i], 0.25), boxpoints="all", jitter=0 if x else 0.35, pointpos=0,
            customdata=s[["TestName"]].to_numpy(),
            hovertemplate="%{customdata[0]}<br>" + name + ": %{y:.4g}<extra></extra>"),
            row=row, col=col)


def _alpha(hex_color: str, a: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"


def _short(label: str) -> str:
    return label.replace("Longitudinale (MeshR0)", "Longit.").replace("Laterale (MeshRxx)", "Laterale")


def box_kpi_by_group(cmp: Comparison, kpi: str, groups: list[str] | None = None, level: str = "cluster",
                     tests: list[str] | None = None) -> go.Figure:
    """Un KPI: un riquadro per cluster, con i box dei due file affiancati (assi y indipendenti)."""
    d = cmp.long[cmp.long.kpi == kpi]
    if tests is not None:
        d = d[d.TestName.isin(tests)]
    groups = sorted(groups or d[level].unique().tolist(), key=sort_key)
    groups = [g for g in groups if (d[level] == g).any()]
    if not groups:
        return _empty(f"Nessun dato per {cmp.kpis[kpi].label}")
    ncols = min(4, len(groups))
    nrows = math.ceil(len(groups) / ncols)
    titles = [f"{_short(g)} (n={d[(d[level] == g)].TestName.nunique()})" for g in groups]
    fig = make_subplots(rows=nrows, cols=ncols, subplot_titles=titles, horizontal_spacing=0.07,
                        vertical_spacing=0.16 if nrows > 1 else 0.1)
    for i, g in enumerate(groups):
        r, c = divmod(i, ncols)
        _boxes(fig, d[d[level] == g], cmp.labels, row=r + 1, col=c + 1,
               x=lambda s: s.file, legend=(i == 0))
    fig.update_xaxes(showticklabels=False)
    for a in fig.layout.annotations:
        a.font.size = 12
    return _layout(fig, f"{cmp.kpis[kpi].label} — {cmp.a.name} vs {cmp.b.name}", 280 * nrows + 90)


def box_group_kpis(cmp: Comparison, group: str, kpis: list[str], level: str = "cluster",
                   tests: list[str] | None = None, ncols: int = 4) -> go.Figure:
    """Un cluster: un riquadro per KPI (small multiples)."""
    d = cmp.long[(cmp.long[level] == group) & (cmp.long.kpi.isin(kpis))]
    if tests is not None:
        d = d[d.TestName.isin(tests)]
    kpis = [k for k in kpis if (d.kpi == k).any()]
    if not kpis:
        return _empty(f"Nessun dato per {group}")
    ncols = min(ncols, len(kpis))
    nrows = math.ceil(len(kpis) / ncols)
    fig = make_subplots(rows=nrows, cols=ncols, subplot_titles=[_trim(cmp.kpis[k].label) for k in kpis],
                        horizontal_spacing=0.07, vertical_spacing=min(0.12, 0.6 / nrows))
    for i, k in enumerate(kpis):
        r, c = divmod(i, ncols)
        _boxes(fig, d[d.kpi == k], cmp.labels, row=r + 1, col=c + 1, x=lambda s: s.file, legend=(i == 0))
    fig.update_xaxes(showticklabels=False)
    for a in fig.layout.annotations:
        a.font.size = 11
    n = d.TestName.nunique()
    return _layout(fig, f"{group} — {n} manovre — {cmp.a.name} vs {cmp.b.name}", 250 * nrows + 90)


def _trim(s: str, n: int = 38) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def delta_heatmap(cmp: Comparison, level: str = "cluster", kpis: list[str] | None = None,
                  stats: pd.DataFrame | None = None) -> go.Figure:
    """Mappa cluster × KPI della mediana Δ% (grigio = KPI non informativo nel cluster)."""
    from .analysis import kpi_stats
    s = stats if stats is not None else kpi_stats(cmp, level)
    if kpis:
        s = s[s.kpi.isin(kpis)]
    groups = sorted(s.group.unique(), key=sort_key)
    cols = [k for k in cmp.kpis if k in set(s.kpi)]
    # z = valore per il colore (segno girato per i KPI "Migliore = alto": blu = migliora sempre)
    # il testo e il tooltip mostrano invece il Δ% vero, col suo segno
    z = np.full((len(groups), len(cols)), np.nan)
    txt = np.full(z.shape, "", dtype=object)
    hover = np.full(z.shape, "", dtype=object)
    for r in s.itertuples():
        i, j = groups.index(r.group), cols.index(r.kpi)
        info = cmp.kpis[r.kpi]
        if r.informative:
            z[i, j] = r.median_rel * 100 * direction_sign(info)
            txt[i, j] = f"{r.median_rel:+.0%}"
            meaning = {"basso": "più basso è meglio", "alto": "più alto è meglio"}.get(info.better,
                                                                                       "direzione non definita")
            verdict = f" → {r.verdict}" if getattr(r, "verdict", "") else ""
            hover[i, j] = f"mediana Δ%: {r.median_rel:+.1%} ({meaning}){verdict}"
    lim = max(5.0, float(np.nanpercentile(np.abs(z), 95)) if np.isfinite(z).any() else 5.0)
    any_dir = any(cmp.kpis[k].better for k in cols)
    bar_title = ("rosso = peggiora<br>blu = migliora<br>(senza direzione:<br>rosso +, blu −)" if any_dir
                 else "mediana<br>Δ% B vs A")
    fig = go.Figure(go.Heatmap(
        z=z, x=[_trim(cmp.kpis[k].label, 28) + _arrow(cmp.kpis[k]) for k in cols], y=[_short(g) for g in groups],
        text=txt, texttemplate="%{text}", customdata=hover,
        colorscale="RdBu_r", zmid=0, zmin=-lim, zmax=lim, xgap=2, ygap=2,
        colorbar=dict(title=bar_title, ticksuffix="%" if not any_dir else "", showticklabels=not any_dir),
        hovertemplate="%{y}<br>KPI %{x}<br>%{customdata}<extra></extra>"))
    fig.update_layout(plot_bgcolor="rgba(128,128,128,0.12)")
    named = any(cmp.kpis[k].name != k for k in cols)
    # con i nomi lunghi le etichette ruotate vanno sotto, altrimenti coprono il titolo
    fig.update_xaxes(side="bottom" if named else "top", tickangle=-45 if named else 0, automargin=True)
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, f"Mediana Δ% per {LEVELS.get(level, level).lower()} e KPI ({cmp.b.name} rispetto a "
                        f"{cmp.a.name}; vuoto = KPI costante/assente" + ("; ↓/↑ = più basso/alto è meglio" if any_dir else "") + ")", (260 if named else 120) + 42 * len(groups))


def delta_heatmap_runs(cmp: Comparison, level: str = "cluster", groups: list[str] | None = None,
                       kpis: list[str] | None = None, stats: pd.DataFrame | None = None,
                       only_informative: bool = True, show_text: bool = True) -> go.Figure:
    """Mappa run × KPI: Δ% di ogni manovra (righe raggruppate per cluster), stessi colori della mappa
    per cluster (blu = migliora secondo 'Migliore', altrimenti blu = diminuisce)."""
    from .analysis import _verdict, kpi_stats
    p = cmp.paired
    if kpis:
        p = p[p.kpi.isin(kpis)]
    if groups:
        p = p[p[level].isin(groups)]
    if only_informative:
        s = stats if stats is not None else kpi_stats(cmp, level)
        ok = set(map(tuple, s.loc[s.informative, ["group", "kpi"]].to_numpy()))
        p = p[[(g, k) in ok for g, k in zip(p[level], p.kpi)]]
    if p.empty:
        return _empty("Nessun dato con i filtri scelti")
    cols = [k for k in cmp.kpis if k in set(p.kpi)]
    rows = sorted(p[[level, "TestName"]].drop_duplicates().itertuples(index=False),
                  key=lambda r: (sort_key(r[0]), r[1]))
    pos = {(g, t): i for i, (g, t) in enumerate(rows)}
    z = np.full((len(rows), len(cols)), np.nan)
    txt = np.full(z.shape, "", dtype=object)
    hover = np.full(z.shape, "", dtype=object)
    a, b = cmp.labels
    for r in p.itertuples():
        i, j = pos[(getattr(r, level), r.TestName)], cols.index(r.kpi)
        info = cmp.kpis[r.kpi]
        z[i, j] = r.rel * 100 * direction_sign(info)
        txt[i, j] = f"{r.rel:+.0%}"
        v = _verdict(r.rel, info, b)
        hover[i, j] = (f"{a}: {r.va:.4g}<br>{b}: {r.vb:.4g}<br>Δ%: {r.rel:+.1%}"
                       + (f" → {v}" if v else ""))
    lim = max(5.0, float(np.nanpercentile(np.abs(z), 95)) if np.isfinite(z).any() else 5.0)
    any_dir = any(cmp.kpis[k].better for k in cols)
    fig = go.Figure(go.Heatmap(
        z=z, x=[_trim(cmp.kpis[k].label, 28) + _arrow(cmp.kpis[k]) for k in cols],
        y=[[_short(g) for g, _ in rows], [t for _, t in rows]],     # asse a due livelli: cluster / run
        text=txt, texttemplate="%{text}" if show_text else None, textfont=dict(size=10), customdata=hover,
        colorscale="RdBu_r", zmid=0, zmin=-lim, zmax=lim, xgap=1, ygap=1,
        colorbar=dict(title=("rosso = peggiora<br>blu = migliora<br>(senza direzione:<br>rosso +, blu −)"
                             if any_dir else "Δ% B vs A"), ticksuffix="" if any_dir else "%",
                      showticklabels=not any_dir),
        hovertemplate="%{y}<br>KPI %{x}<br>%{customdata}<extra></extra>"))
    fig.update_layout(plot_bgcolor="rgba(128,128,128,0.12)")
    named = any(cmp.kpis[k].name != k for k in cols)
    fig.update_xaxes(side="bottom" if named else "top", tickangle=-45 if named else 0, automargin=True)
    fig.update_yaxes(autorange="reversed", automargin=True, tickfont=dict(size=11))
    return _layout(fig, f"Δ% run per run, righe per {LEVELS.get(level, level).lower()} ({b} rispetto a {a}; "
                        "vuoto = KPI costante nel gruppo)",
                   (260 if named else 130) + 24 * len(rows))


def maneuver_delta(cmp: Comparison, test: str, kpis: list[str] | None = None, by_kpi_order: bool = False
                   ) -> go.Figure:
    """Singola manovra: Δ% di ogni KPI (barre orizzontali) con i valori nei tooltip.
    by_kpi_order: barre nell'ordine dei KPI (cmp.kpis) invece che dalla differenza più grande."""
    p = cmp.paired[cmp.paired.TestName == test]
    if kpis:
        p = p[p.kpi.isin(kpis)]
    p = p[(p.va != 0) | (p.vb != 0)].copy()
    if p.empty:
        return _empty(f"Nessun KPI non nullo per {test}")
    if by_kpi_order:
        pos = {k: i for i, k in enumerate(cmp.kpis)}
        p = p.sort_values("kpi", key=lambda c: c.map(pos), ascending=False)   # il primo KPI in alto
    else:
        p = p.sort_values("rel", key=np.abs)
    p["label"] = p.kpi.map(lambda k: _trim(cmp.kpis[k].label, 45) + _arrow(cmp.kpis[k]))
    # blu = miglioramento (o diminuzione se la direzione non è definita), rosso = peggioramento / aumento
    colors = [WORSE if r * direction_sign(cmp.kpis[k]) > 0 else BETTER for k, r in zip(p.kpi, p.rel)]
    a, b = cmp.labels
    fig = go.Figure(go.Bar(
        x=p.rel * 100, y=p.label, orientation="h", marker_color=colors,
        customdata=np.c_[p.va, p.vb, p.delta],
        hovertemplate="%{y}<br>" + a + ": %{customdata[0]:.4g}<br>" + b + ": %{customdata[1]:.4g}"
                      "<br>Δ: %{customdata[2]:.4g}<br>Δ%: %{x:+.1f}%<extra></extra>"))
    fig.add_vline(x=0, line_color="gray", line_width=1)
    fig.update_xaxes(ticksuffix="%", title=f"Δ% {b} rispetto a {a}", gridcolor=GRID)
    cl = cmp.tests.loc[test, "subcluster"]
    return _layout(fig, f"{test} — {cl}", 120 + 24 * len(p))


def maneuver_values(cmp: Comparison, test: str, kpi: str, siblings: bool = True) -> go.Figure:
    """Un KPI per una manovra, messa a confronto con le altre manovre dello stesso sotto-cluster."""
    sub = cmp.tests.loc[test, "subcluster"]
    tests = cmp.tests.index[cmp.tests.subcluster == sub] if siblings else [test]
    p = cmp.paired[(cmp.paired.kpi == kpi) & (cmp.paired.TestName.isin(tests))]
    a, b = cmp.labels
    fig = go.Figure()
    for i, (name, col) in enumerate(((a, "va"), (b, "vb"))):
        fig.add_trace(go.Bar(x=p.TestName, y=p[col], name=name, marker_color=COLORS[i],
                             marker_line=dict(width=[3 if t == test else 0 for t in p.TestName], color="black"),
                             hovertemplate="%{x}<br>" + name + ": %{y:.4g}<extra></extra>"))
    fig.update_layout(barmode="group")
    return _layout(fig, f"{cmp.kpis[kpi].label} — manovre di {sub} (bordo nero = {test})", 380)


def kpi_vs_mu(cmp: Comparison, kpi: str, x: str = "mu2", tests=None, y: str = "values") -> go.Figure:
    """Un KPI in funzione dell'aderenza: punti di ogni manovra (A blu, B arancio) e linea delle mediane
    per livello di aderenza. y="rel": Δ% di B rispetto ad A invece dei valori."""
    from .analysis import MU_X, mu_values
    d = mu_values(cmp, x, tests)
    d = d[d.kpi == kpi]
    info = cmp.kpis[kpi]
    if d.empty:
        return _empty(f"Nessuna manovra con l'aderenza nel nome per {info.label}")
    a, b = cmp.labels
    levels = np.sort(d.x.unique())
    span = float(levels.max() - levels.min()) if len(levels) > 1 else 1.0
    jit = 0.012 * span
    fig = go.Figure()
    series = [(a, "va", COLORS[0], -jit), (b, "vb", COLORS[1], jit)] if y == "values" else \
        [("Δ%", "rel", "#555555", 0.0)]
    for name, col, color, dx in series:
        vals = d[col] * (100 if col == "rel" else 1)
        fig.add_trace(go.Scatter(
            x=d.x + dx, y=vals, mode="markers", name=name, legendgroup=name,
            marker=dict(color=color, size=8, opacity=0.75, line=dict(width=0.5, color="white")),
            customdata=np.c_[d.TestName, d.subcluster],
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>" + MU_X[x] + ": %{x:.2f}<br>" + name
                          + ": %{y:.4g}" + ("%" if col == "rel" else "") + "<extra></extra>"))
        med = vals.groupby(d.x).median()
        fig.add_trace(go.Scatter(x=med.index, y=med.values, mode="lines+markers", name=f"mediana {name}",
                                 legendgroup=name, line=dict(color=color, width=2.5),
                                 marker=dict(symbol="diamond", size=10, color=color),
                                 hovertemplate=MU_X[x] + ": %{x:.2f}<br>mediana " + name + ": %{y:.4g}<extra></extra>"))
    if y != "values":
        fig.add_hline(y=0, line_color="gray", line_width=1)
        fig.update_yaxes(ticksuffix="%", title=f"Δ% {b} rispetto a {a}")
    else:
        fig.update_yaxes(title=_trim(info.label, 40) + _arrow(info))
    fig.update_xaxes(title=MU_X[x], tickvals=levels, gridcolor=GRID)
    n = d.TestName.nunique()
    return _layout(fig, f"{info.label}{_arrow(info)} rispetto all'aderenza — {n} manovre", 420)


def trend_bars(cmp: Comparison, table: pd.DataFrame, x: str = "mu2", min_levels: int = 2) -> go.Figure:
    """Correlazione di rango (Spearman) tra aderenza e KPI: una barra per A, B e Δ%, KPI nell'ordine scelto."""
    from .analysis import MU_X
    t = table[table.livelli_mu >= min_levels]
    if t.empty:
        return _empty("Servono manovre con almeno due aderenze diverse")
    pos = {k: i for i, k in enumerate(cmp.kpis)}
    t = t.sort_values("kpi", key=lambda c: c.map(pos))
    labels = [_trim(cmp.kpis[k].label, 28) + _arrow(cmp.kpis[k]) for k in t.kpi]
    a, b = cmp.labels
    fig = go.Figure()
    for name, col, color in ((a, "rho_A", COLORS[0]), (b, "rho_B", COLORS[1]), ("Δ%", "rho_delta", "#888888")):
        fig.add_trace(go.Bar(x=labels, y=t[col], name=f"ρ {name}", marker_color=color,
                             customdata=t[["n", "livelli_mu"]].to_numpy(),
                             hovertemplate="%{x}<br>ρ " + name + ": %{y:+.2f}<br>%{customdata[0]} manovre, "
                                           "%{customdata[1]} livelli di µ<extra></extra>"))
    fig.update_layout(barmode="group")
    for yv in (-0.7, 0.7):
        fig.add_hline(y=yv, line_dash="dot", line_color="gray", line_width=1)
    fig.update_yaxes(range=[-1.05, 1.05], title="ρ di Spearman")
    named = any(cmp.kpis[k].name != k for k in t.kpi)
    fig.update_xaxes(tickangle=-45 if named else 0, automargin=True)
    return _layout(fig, f"Trend dei KPI con {MU_X[x]} (ρ = +1 cresce sempre con µ, −1 cala sempre; "
                        "linee a ±0.7 = trend marcato)", 460 if named else 380)


def _empty(msg: str) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, "", 200)


# --------------------------------------------------------------------------------------------
# Time series da .mat
# --------------------------------------------------------------------------------------------

# colori per variabile quando in un subplot ci sono più segnali (A linea continua, B tratteggiata)
VAR_COLORS = ("#2F6DB5", "#E07B26", "#2A9D8F", "#C1447E", "#7B61C9", "#8C6D1F", "#5B8C2A", "#D1495B")
GL_THRESHOLD = 20000   # oltre questi punti si usa WebGL (molto più veloce)


def timeseries(mats: dict[str, object], panels: list[dict], shared_x: bool = True,
               panel_height: int = 230, cols: int = 1) -> go.Figure:
    """Segnali nel tempo su una griglia di subplot (righe × colonne, riempita per righe).

    mats:   {"A": MatSignals | None, "B": MatSignals | None}
    panels: [{"vars": [...], "show": "both" | "A" | "B"}, ...]  uno per subplot
    Ogni subplot ha sempre l'asse tempo con i valori. Con un solo segnale nel subplot i colori sono
    quelli dei file (blu A, arancio B); con più segnali ogni segnale ha il suo colore e B è tratteggiato.
    """
    panels = panels or [{"vars": [], "show": "both"}]
    cols = max(1, min(cols, len(panels)))
    rows = math.ceil(len(panels) / cols)
    height = panel_height * rows + 95 * (rows - 1) + 110
    titles = [_trim(", ".join(p["vars"]) or "(nessuna variabile)", 90 // cols + 10) for p in panels]
    # spazio tra le righe per i valori e il titolo dell'asse tempo (~95 px)
    vsp = min(95 / height, 0.9 / max(rows - 1, 1)) if rows > 1 else 0.0
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=titles, vertical_spacing=vsp,
                        horizontal_spacing=0.07 if cols > 1 else 0.02)
    missing = []
    for i, p in enumerate(panels):
        r, c = divmod(i, cols)
        keys = ["A", "B"] if p["show"] == "both" else [p["show"]]
        keys = [k for k in keys if mats.get(k) is not None]
        legend = "legend" if i == 0 else f"legend{i + 1}"
        for vi, var in enumerate(p["vars"]):
            for k in keys:
                m = mats[k]
                if var not in m.signals:
                    missing.append(f"{var} ({m.name})")
                    continue
                y, x = m.signals[var], m.t_of(var)        # ogni segnale con il suo tempo
                if len(y) > 2 and np.all(y == y[0]):       # costante (es. statistica): bastano 2 punti
                    x, y = np.array([x[0], x[-1]]), np.array([y[0], y[0]])
                if len(p["vars"]) == 1:
                    color, dash = COLORS[0 if k == "A" else 1], "solid"
                else:
                    color, dash = VAR_COLORS[vi % len(VAR_COLORS)], ("solid" if k == "A" else "dash")
                trace = go.Scattergl if len(y) > GL_THRESHOLD else go.Scatter
                fig.add_trace(trace(x=x, y=y, mode="lines", name=f"{var} · {m.name}" if len(p["vars"]) > 1
                                    else m.name, line=dict(color=color, dash=dash, width=1.5),
                                    legend=legend,
                                    hovertemplate=f"{var} · {m.name}<br>t=%{{x:.4g}}<br>%{{y:.5g}}<extra></extra>"),
                              row=r + 1, col=c + 1)
        if len(p["vars"]) == 1:
            fig.update_yaxes(title_text=_trim(p["vars"][0], 30), row=r + 1, col=c + 1)
    # asse tempo su ogni subplot, sempre con i valori; zoom in comune se richiesto
    fig.update_xaxes(gridcolor=GRID, showticklabels=True, title_text="time", title_standoff=14, automargin=True,
                     title_font=dict(size=11), tickfont=dict(size=10))
    if shared_x:
        fig.update_xaxes(matches="x")
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID)
    # una legenda per subplot: a destra se c'è una sola colonna, dentro il riquadro (in alto a destra) se più
    for i in range(len(panels)):
        sfx = "" if i == 0 else str(i + 1)
        xd, yd = fig.layout[f"xaxis{sfx}"].domain, fig.layout[f"yaxis{sfx}"].domain
        pos = (dict(x=1.01, xanchor="left", y=yd[1], yanchor="top") if cols == 1 else
               dict(x=xd[1], xanchor="right", y=yd[1], yanchor="top", bgcolor="rgba(255,255,255,0.75)"))
        fig.update_layout({("legend" if i == 0 else f"legend{i + 1}"): dict(
            font=dict(size=10 if cols > 1 else 11), **({"bgcolor": "rgba(0,0,0,0)"} | pos))})
    for a in fig.layout.annotations:
        a.font.size = 12
    fig.update_layout(template="plotly_white", height=height, hovermode="closest",
                      margin=dict(l=70, r=20, t=50, b=40),
                      title=dict(text="Time series" + (f" — mancano: {', '.join(missing[:6])}" if missing else ""),
                                 x=0.01, font=dict(size=14)))
    return fig
