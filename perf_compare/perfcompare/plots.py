"""Grafici plotly per il confronto (usati sia dalla GUI sia dal report HTML)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .analysis import Comparison
from .clusters import sort_key

# due colori ben distinguibili anche per daltonici (blu / arancio)
COLORS = ("#2F6DB5", "#E07B26")
GRID = "rgba(128,128,128,0.25)"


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
    z = np.full((len(groups), len(cols)), np.nan)
    txt = np.full(z.shape, "", dtype=object)
    for r in s.itertuples():
        i, j = groups.index(r.group), cols.index(r.kpi)
        if r.informative:
            z[i, j] = r.median_rel * 100
            txt[i, j] = f"{r.median_rel:+.0%}"
    lim = max(5.0, float(np.nanpercentile(np.abs(z), 95)) if np.isfinite(z).any() else 5.0)
    fig = go.Figure(go.Heatmap(
        z=z, x=[_trim(cmp.kpis[k].label, 28) for k in cols], y=[_short(g) for g in groups], text=txt, texttemplate="%{text}",
        colorscale="RdBu_r", zmid=0, zmin=-lim, zmax=lim, xgap=2, ygap=2,
        colorbar=dict(title="mediana<br>Δ% B vs A", ticksuffix="%"),
        hovertemplate="%{y}<br>KPI %{x}<br>mediana Δ%: %{z:.1f}%<extra></extra>"))
    fig.update_layout(plot_bgcolor="rgba(128,128,128,0.12)")
    named = any(cmp.kpis[k].name != k for k in cols)
    # con i nomi lunghi le etichette ruotate vanno sotto, altrimenti coprono il titolo
    fig.update_xaxes(side="bottom" if named else "top", tickangle=-45 if named else 0, automargin=True)
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, f"Mediana Δ% per cluster e KPI ({cmp.b.name} rispetto a {cmp.a.name}; "
                        "vuoto = KPI costante/assente)", (260 if named else 120) + 42 * len(groups))


def maneuver_delta(cmp: Comparison, test: str, kpis: list[str] | None = None) -> go.Figure:
    """Singola manovra: Δ% di ogni KPI (barre orizzontali ordinate) con i valori nei tooltip."""
    p = cmp.paired[cmp.paired.TestName == test]
    if kpis:
        p = p[p.kpi.isin(kpis)]
    p = p[(p.va != 0) | (p.vb != 0)].copy()
    if p.empty:
        return _empty(f"Nessun KPI non nullo per {test}")
    p = p.sort_values("rel", key=np.abs)
    p["label"] = p.kpi.map(lambda k: _trim(cmp.kpis[k].label, 45))
    colors = [COLORS[1] if r > 0 else COLORS[0] for r in p.rel]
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


def _empty(msg: str) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, "", 200)
