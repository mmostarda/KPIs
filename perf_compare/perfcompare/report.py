"""Esportazioni: report HTML interattivo (un solo file, funziona offline) ed Excel dei risultati."""

from __future__ import annotations

import html
import io
from pathlib import Path

import pandas as pd
import plotly.io as pio

from . import analysis as an
from . import plots
from .clusters import LEVELS, sort_key


def _pct(df: pd.DataFrame, cols) -> pd.DataFrame:
    df = df.copy()
    for c in cols:
        if c in df:
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:+.1%}")
    return df


def results_tables(cmp: an.Comparison, level: str = "cluster") -> dict[str, pd.DataFrame]:
    stats = an.kpi_stats(cmp, level)
    a, b = cmp.labels
    ren = {"median_A": f"mediana {a}", "median_B": f"mediana {b}"}

    def names(df):
        return an.with_kpi_names(df, cmp, keep_code=True)

    return {
        "Suggerimenti": pd.DataFrame({"Suggerimento": [s.replace("**", "") for s in an.text_summary(cmp, level)]}),
        "Cluster": an.rank_groups(cmp, stats, level),
        "KPI consigliati": names(an.recommend_kpis(cmp, stats, level).rename(columns=ren)),
        "KPI globale": names(an.rank_kpis_global(stats)),
        "Manovre": an.rank_maneuvers(cmp),
        "Coppie manovra-KPI": names(an.top_pairs(cmp, 30)),
        "Statistiche KPI": names(stats.rename(columns=ren)),
        "Dati appaiati": names(cmp.paired.rename(columns={"va": a, "vb": b})),
        "Classificazione": cmp.tests.reset_index(),
        "Log": pd.DataFrame({"Log": cmp.log}),
    }


def to_excel_bytes(cmp: an.Comparison, level: str = "cluster") -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in results_tables(cmp, level).items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            for i, col in enumerate(df.columns, 1):
                width = min(70, max(10, len(str(col)) + 2, *(len(str(v)) for v in df[col].head(50))))
                ws.column_dimensions[ws.cell(1, i).column_letter].width = width
            ws.freeze_panes = "A2"
    return buf.getvalue()


_CSS = """
:root { --bg:#ffffff; --fg:#1d2433; --muted:#5b6475; --card:#f5f7fa; --line:#dde2ea; --acc:#2F6DB5; }
@media (prefers-color-scheme: dark) { :root { --bg:#14171c; --fg:#e6e9ee; --muted:#a2aab8; --card:#1d2128;
  --line:#2d333d; --acc:#79a7e0; } }
body { background:var(--bg); color:var(--fg); font:14px/1.5 system-ui, Segoe UI, sans-serif; margin:0; }
main { max-width:1280px; margin:0 auto; padding:16px; }
h1 { font-size:22px; margin:8px 0 2px; } h2 { font-size:18px; margin:28px 0 8px; border-bottom:1px solid var(--line);
  padding-bottom:4px; }
.muted { color:var(--muted); } .card { background:var(--card); border:1px solid var(--line); border-radius:8px;
  padding:10px 16px; }
table { border-collapse:collapse; font-size:13px; width:100%; } th, td { border-bottom:1px solid var(--line);
  padding:4px 8px; text-align:left; vertical-align:top; } th { color:var(--muted); font-weight:600; }
.tw { overflow-x:auto; } nav a { margin-right:12px; color:var(--acc); }
select { font-size:14px; padding:4px; margin:4px 0 8px; }
.fig { background:#fff; border-radius:8px; margin-bottom:8px; }
"""


def _table(df: pd.DataFrame, max_rows: int = 40) -> str:
    return '<div class="tw">' + df.head(max_rows).to_html(index=False, border=0, float_format=lambda v: f"{v:.4g}",
                                                          escape=True) + "</div>"


def _fig(fig, first: bool = False) -> str:
    return '<div class="fig">' + pio.to_html(fig, full_html=False, include_plotlyjs="inline" if first else False,
                                              config={"displaylogo": False}) + "</div>"


def build_html(cmp: an.Comparison, level: str = "cluster") -> str:
    a, b = cmp.labels
    stats = an.kpi_stats(cmp, level)
    groups = an.rank_groups(cmp, stats, level)
    rec = an.recommend_kpis(cmp, stats, level)
    glob = an.rank_kpis_global(stats)
    man = an.rank_maneuvers(cmp)
    pairs = an.top_pairs(cmp, 15)
    summary = "".join(f"<li>{html.escape(s).replace('**', '')}</li>" for s in an.text_summary(cmp, level))

    parts = [f"<!doctype html><html lang='it'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>Confronto {html.escape(a)} vs {html.escape(b)}</title><style>{_CSS}</style></head><body><main>",
             f"<h1>Confronto PerfTable: {html.escape(a)} vs {html.escape(b)}</h1>",
             f"<p class='muted'>{html.escape(cmp.a.source)}<br>{html.escape(cmp.b.source)}</p>",
             "<nav><a href='#sugg'>Suggerimenti</a><a href='#heat'>Mappa Δ%</a><a href='#kpi'>Box plot per KPI</a>"
             "<a href='#cluster'>Box plot per cluster</a><a href='#man'>Manovre</a><a href='#log'>Log</a></nav>",
             f"<h2 id='sugg'>Suggerimenti</h2><div class='card'><ul>{summary}</ul></div>",
             "<h3>Cluster (dal più rappresentativo)</h3>",
             _table(_pct(groups, ["mediana_abs_rel"]).drop(columns=[], errors="ignore")),
             "<h3>KPI consigliati per cluster</h3>",
             _table(_pct(an.with_kpi_names(rec[["group", "rank", "kpi", "n", "median_rel", "n_up", "n_down", "consistency",
                              "p_sign", "score", "verdict"]], cmp) if len(rec) else rec, ["median_rel"]), 60),
             "<h3>KPI più rappresentativi in generale</h3>", _table(an.with_kpi_names(glob, cmp), 15),
             "<h3>Manovre con le differenze maggiori</h3>", _table(_pct(man, ["mediana_abs_rel"]), 15),
             "<h3>Coppie manovra × KPI più diverse</h3>", _table(_pct(an.with_kpi_names(pairs, cmp), ["rel"]), 15),
             "<h2 id='heat'>Mappa Δ% cluster × KPI</h2>",
             _fig(plots.delta_heatmap(cmp, level, stats=stats), first=True),
             "<h3>Run per run</h3>", _fig(plots.delta_heatmap_runs(cmp, level, stats=stats))]

    # box plot per KPI: un menu a tendina per scegliere quale mostrare
    inf_kpis = [k for k in glob.kpi] + [k for k in cmp.kpis if k not in set(glob.kpi)]
    parts.append("<h2 id='kpi'>Box plot per KPI (tutti i cluster)</h2>"
                 "<p class='muted'>KPI ordinati dal più rappresentativo. Passa sui punti per vedere la manovra.</p>"
                 "<select id='kpisel' onchange=\"document.querySelectorAll('.kfig').forEach(e=>e.style.display="
                 "e.id==='k-'+this.value?'block':'none');window.dispatchEvent(new Event('resize'))\">"
                 + "".join(f"<option value='{i}'>{html.escape(cmp.kpis[k].label)}</option>"
                           for i, k in enumerate(inf_kpis)) + "</select>")
    for i, k in enumerate(inf_kpis):
        parts.append(f"<div class='kfig' id='k-{i}' style='display:{'block' if i == 0 else 'none'}'>"
                     + _fig(plots.box_kpi_by_group(cmp, k, level=level)) + "</div>")

    parts.append("<h2 id='cluster'>Box plot per cluster (KPI informativi, dal più rappresentativo)</h2>")
    for grp in sorted(stats.group.unique(), key=sort_key):
        s = stats[(stats.group == grp) & stats.informative].sort_values("score", ascending=False)
        if len(s):
            parts.append(_fig(plots.box_group_kpis(cmp, grp, s.kpi.tolist(), level=level)))

    parts.append("<h2 id='man'>Singole manovre (Δ% per KPI)</h2>"
                 "<select onchange=\"document.querySelectorAll('.mfig').forEach(e=>e.style.display="
                 "e.id==='m-'+this.value?'block':'none');window.dispatchEvent(new Event('resize'))\">"
                 + "".join(f"<option value='{i}'>{html.escape(t)}</option>" for i, t in enumerate(man.TestName))
                 + "</select>")
    for i, t in enumerate(man.TestName):
        parts.append(f"<div class='mfig' id='m-{i}' style='display:{'block' if i == 0 else 'none'}'>"
                     + _fig(plots.maneuver_delta(cmp, t)) + "</div>")

    parts.append("<h2 id='log'>Log</h2><div class='card'><ul>"
                 + "".join(f"<li>{html.escape(x)}</li>" for x in cmp.log) + "</ul></div>")
    parts.append("<h3>Classificazione delle manovre</h3>" + _table(cmp.tests.reset_index(), 500))
    parts.append("</main></body></html>")
    return "\n".join(parts)


def write_outputs(cmp: an.Comparison, out_dir: str | Path, level: str = "cluster") -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"confronto_{cmp.a.name}_vs_{cmp.b.name}".replace(" ", "_")
    html_path = out / f"{stem}.html"
    xlsx_path = out / f"{stem}.xlsx"
    html_path.write_text(build_html(cmp, level), encoding="utf-8")
    xlsx_path.write_bytes(to_excel_bytes(cmp, level))
    return {"html": html_path, "xlsx": xlsx_path}


def timeseries_report(sections: list[dict], a: str, b: str, sources: tuple[str, str], settings: str = "") -> str:
    """Report HTML con un grafico di confronto per manovra.

    sections: [{"maneuver", "cluster", "fig" (o None), "notes": [str]}]; funziona offline (plotly incluso una volta).
    """
    clusters: dict[str, list[dict]] = {}
    for s in sections:
        clusters.setdefault(s["cluster"], []).append(s)
    nav = "".join(f"<li><b>{html.escape(c)}</b>: " + ", ".join(
        f"<a href='#m{i}'>{html.escape(s['maneuver'])}</a>" for i, s in enumerate(sections) if s["cluster"] == c)
        + "</li>" for c in clusters)
    parts = [f"<!doctype html><html lang='it'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>Time series {html.escape(a)} vs {html.escape(b)}</title><style>{_CSS}</style></head><body><main>",
             f"<h1>Time series: {html.escape(a)} vs {html.escape(b)}</h1>",
             f"<p class='muted'>{html.escape(a)}: {html.escape(sources[0])}<br>{html.escape(b)}: "
             f"{html.escape(sources[1])}" + (f"<br>{html.escape(settings)}" if settings else "") + "</p>",
             f"<div class='card'><ul>{nav}</ul></div>"]
    first = True
    for i, s in enumerate(sections):
        parts.append(f"<h2 id='m{i}'>{html.escape(s['maneuver'])} <span class='muted'>· "
                     f"{html.escape(s['cluster'])}</span></h2>")
        for n in s.get("notes", []):
            parts.append(f"<p class='muted'>{html.escape(n)}</p>")
        if s.get("fig") is not None:
            parts.append(_fig(s["fig"], first=first))
            first = False
    parts.append("</main></body></html>")
    return "".join(parts)


# --------------------------------------------------------------------------------------------
# Report completo dalla GUI: matrici, box plot, singole manovre (matrice KPI + time series)
# --------------------------------------------------------------------------------------------

REPORT_SECTIONS = {
    "heat_group": "Matrice KPI per gruppo (mediana Δ%)",
    "heat_runs": "Matrice KPI run per run (Δ% di ogni manovra)",
    "box_kpi": "Box plot per KPI (tutti i gruppi)",
    "box_group": "Box plot per gruppo (KPI informativi)",
    "trend_mu": "Trend dei KPI con l'aderenza",
    "maneuvers": "Singole manovre: matrice KPI",
}
# sezioni ripetute per ogni raggruppamento scelto (per "manovra" solo la matrice: i box di un solo punto
# non dicono nulla)
LEVEL_SECTIONS = ("heat_group", "heat_runs", "box_kpi", "box_group")


def _rgba(hex_color: str, a: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a:.2f})"


def maneuver_matrix_html(cmp: an.Comparison, test: str, hide_zero: bool = True, full_scale: float = 0.2) -> str:
    """Tabella HTML della matrice KPI di una manovra; la cella Δ% è colorata come nelle heatmap
    (blu = migliora secondo 'Migliore', rosso = peggiora; senza direzione blu = diminuisce, rosso = aumenta)."""
    t = an.maneuver_kpi_table(cmp, test, hide_zero)
    if t.empty:
        return "<p class='muted'>Nessun KPI per questa manovra.</p>"
    a, b = cmp.labels
    rows = []
    for r in t.itertuples():
        info = cmp.kpis[r.kpi]
        sgn = r.rel * plots.direction_sign(info)
        alpha = 0.0 if abs(r.rel) < an.NOISE_REL else min(abs(r.rel) / full_scale, 1.0) * 0.85
        bg = _rgba(plots.WORSE if sgn > 0 else plots.BETTER, alpha) if alpha else "transparent"
        fg = "#fff" if alpha > 0.5 else "inherit"
        arrow = plots._arrow(info)
        rows.append(f"<tr><td>{html.escape(r.KPI + arrow)}</td><td class='n'>{r.va:.4g}</td><td class='n'>{r.vb:.4g}</td>"
                    f"<td class='n'>{r.delta:+.4g}</td>"
                    f"<td class='n' style='background:{bg};color:{fg}'>{r.rel:+.1%}</td>"
                    f"<td>{html.escape(r.esito)}</td></tr>")
    return ("<div class='tw'><table class='mx'><thead><tr><th>KPI</th>"
            f"<th class='n'>{html.escape(a)}</th><th class='n'>{html.escape(b)}</th><th class='n'>Δ</th>"
            "<th class='n'>Δ%</th><th>esito</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")


_CSS_EXTRA = """
td.n, th.n { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
table.mx { width:auto; min-width:min(100%, 720px); } table.mx td { padding:3px 10px; } .man { margin-top:36px; }
.toc li { margin:2px 0; } .toc a { color:var(--acc); }
"""


def _dropdown(prefix: str, options: list[str], bodies: list[str]) -> str:
    """Menu a tendina che mostra un blocco alla volta (blocchi con id <prefix>-<i>)."""
    sel = (f"<select onchange=\"document.querySelectorAll('.{prefix}').forEach(e=>e.style.display="
           f"e.id==='{prefix}-'+this.value?'block':'none');window.dispatchEvent(new Event('resize'))\">"
           + "".join(f"<option value='{i}'>{html.escape(o)}</option>" for i, o in enumerate(options)) + "</select>")
    return sel + "".join(f"<div class='{prefix}' id='{prefix}-{i}' style='display:{'block' if i == 0 else 'none'}'>"
                         f"{b}</div>" for i, b in enumerate(bodies))


def full_report(cmp: an.Comparison, level="cluster", sections=("heat_group", "heat_runs", "box_kpi", "maneuvers"),
                maneuvers: list[str] | None = None, ts: dict[str, dict] | None = None, hide_zero: bool = True,
                settings: str = "", progress=None, trend: dict | None = None) -> str:
    """Report HTML (offline) con le sezioni scelte, KPI nell'ordine di cmp.kpis.

    level: un raggruppamento o una lista (cluster, subcluster, aderenza, sub_mu, manovra): le sezioni di
    LEVEL_SECTIONS sono ripetute per ognuno.
    maneuvers: manovre della sezione "Singole manovre" (default: tutte quelle confrontate).
    ts: per manovra {"fig": figura time series o None, "notes": [testo]} (facoltativo).
    trend: {"x": "mu1"|"mu2"|"mu_mean"|"dmu", "tests": [manovre] | None, "scope": testo} per la sezione trend.
    progress: funzione (frazione, testo) chiamata durante la costruzione."""
    a, b = cmp.labels
    levels = [level] if isinstance(level, str) else list(level) or ["cluster"]
    sections = [s for s in REPORT_SECTIONS if s in set(sections)]
    tests = cmp.tests[cmp.tests.paired]
    if maneuvers is None:
        maneuvers = sorted(tests.index, key=lambda t: (sort_key(tests.loc[t, "subcluster"]), t))
    maneuvers = [m for m in maneuvers if m in tests.index]
    ts = ts or {}
    trend = {"x": "mu2", "tests": None, "scope": "tutte le manovre con l'aderenza nel nome"} | (trend or {})

    def step(f, txt):
        if progress:
            progress(f, txt)

    lv_secs = [s for s in sections if s in LEVEL_SECTIONS]
    nav = [(f"lv-{lv}", f"Per {LEVELS.get(lv, lv).lower()}") for lv in levels if lv_secs]
    nav += [(s, REPORT_SECTIONS[s].split(":")[0]) for s in sections if s not in LEVEL_SECTIONS]
    parts = [f"<!doctype html><html lang='it'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>Report {html.escape(a)} vs {html.escape(b)}</title><style>{_CSS}{_CSS_EXTRA}</style></head>"
             "<body><main>",
             f"<h1>Report: {html.escape(a)} vs {html.escape(b)}</h1>",
             f"<p class='muted'>{html.escape(cmp.a.source)}<br>{html.escape(cmp.b.source)}<br>"
             f"{int(cmp.tests.paired.sum())} manovre confrontate · {len(cmp.kpis)} KPI"
             + (f"<br>{html.escape(settings)}" if settings else "") + "</p>",
             "<nav>" + "".join(f"<a href='#{i}'>{html.escape(t)}</a>" for i, t in nav) + "</nav>"]
    first = True

    def fig(f):
        nonlocal first
        out = _fig(f, first=first)
        first = False
        return out

    n_steps = max(1, len(levels) * len(lv_secs) + ("trend_mu" in sections))
    done = 0
    for lv in levels if lv_secs else []:
        name = LEVELS.get(lv, lv)
        stats = an.kpi_stats(cmp, lv)
        parts.append(f"<h2 id='lv-{lv}'>Per {html.escape(name.lower())}</h2>")
        for sec in lv_secs:
            step(0.3 * done / n_steps, f"{name}: {REPORT_SECTIONS[sec]}")
            done += 1
            if lv == "manovra" and sec != "heat_group":
                continue
            if sec == "heat_group":
                parts += [f"<h3>Matrice KPI per {html.escape(name.lower())}</h3>",
                          fig(plots.delta_heatmap(cmp, lv, stats=stats))]
            elif sec == "heat_runs":
                parts += ["<h3>Matrice run per run</h3>", fig(plots.delta_heatmap_runs(cmp, lv, stats=stats))]
            elif sec == "box_kpi":
                parts.append(f"<h3>Box plot per KPI</h3><p class='muted'>Un riquadro per gruppo; passa sui punti "
                             "per vedere la manovra.</p>")
                parts.append(_dropdown(f"bk-{lv}", [cmp.kpis[k].label for k in cmp.kpis],
                                       [fig(plots.box_kpi_by_group(cmp, k, level=lv)) for k in cmp.kpis]))
            elif sec == "box_group":
                parts.append("<h3>Box plot per gruppo (KPI informativi)</h3>")
                grps = sorted(stats.group.unique(), key=sort_key)
                opts, bodies = [], []
                for grp in grps:
                    ks = [k for k in cmp.kpis if k in set(stats[(stats.group == grp) & stats.informative].kpi)]
                    if ks:
                        opts.append(grp)
                        bodies.append(fig(plots.box_group_kpis(cmp, grp, ks, level=lv)))
                parts.append(_dropdown(f"bg-{lv}", opts, bodies) if opts else
                             "<p class='muted'>Nessun KPI informativo.</p>")
    if "trend_mu" in sections:
        step(0.3 * done / n_steps, "Trend con l'aderenza")
        x = trend["x"]
        tt = an.trend_table(cmp, x, trend["tests"])
        parts.append(f"<h2 id='trend_mu'>Trend dei KPI con l'aderenza</h2>"
                     f"<p class='muted'>Asse x: {html.escape(an.MU_X[x])} · manovre: {html.escape(trend['scope'])}. "
                     "ρ = correlazione di rango di Spearman tra aderenza e KPI: +1 il KPI cresce sempre con µ, −1 "
                     "cala sempre, 0 nessun trend monotono. ρ Δ% dice se la differenza tra B e A dipende "
                     "dall'aderenza.</p>")
        parts.append(fig(plots.trend_bars(cmp, tt, x)))
        if len(tt):
            show = tt.assign(KPI=tt.kpi.map(lambda k: cmp.kpis[k].label))[
                ["KPI", "n", "livelli_mu", "rho_A", "rho_B", "rho_delta"]].rename(
                columns={"livelli_mu": "livelli µ", "rho_A": f"ρ {a}", "rho_B": f"ρ {b}", "rho_delta": "ρ Δ%"})
            parts.append(_table(show.round(2), 200))
            ks = list(tt.kpi)
            parts.append("<h3>KPI rispetto all'aderenza</h3>")
            parts.append(_dropdown("tr", [cmp.kpis[k].label for k in ks],
                                   [fig(plots.kpi_vs_mu(cmp, k, x, trend["tests"]))
                                    + fig(plots.kpi_vs_mu(cmp, k, x, trend["tests"], y="rel")) for k in ks]))
        done += 1
    if "maneuvers" in sections and maneuvers:
        parts.append(f"<h2 id='maneuvers'>Singole manovre</h2>"
                     "<p class='muted'>Per ogni manovra: matrice KPI (Δ% colorato: blu = migliora, rosso = "
                     "peggiora secondo il mapping; senza direzione blu = diminuisce, rosso = aumenta)"
                     + (" e time series" if ts else "") + ".</p>")
        by_cl: dict[str, list[tuple[int, str]]] = {}
        for i, m in enumerate(maneuvers):
            by_cl.setdefault(tests.loc[m, "subcluster"], []).append((i, m))
        parts.append("<div class='card'><ul class='toc'>" + "".join(
            f"<li><b>{html.escape(c)}</b>: " + ", ".join(f"<a href='#man{i}'>{html.escape(m)}</a>" for i, m in ms)
            + "</li>" for c, ms in by_cl.items()) + "</ul></div>")
        for i, m in enumerate(maneuvers):
            step(0.3 + 0.7 * i / len(maneuvers), m)
            parts.append(f"<section class='man' id='man{i}'><h3>{html.escape(m)} "
                         f"<span class='muted'>· {html.escape(tests.loc[m, 'subcluster'])} · "
                         f"{html.escape(tests.loc[m, 'aderenza'])}</span></h3>")
            parts.append(maneuver_matrix_html(cmp, m, hide_zero))
            entry = ts.get(m)
            if entry:
                for n in entry.get("notes", []):
                    parts.append(f"<p class='muted'>{html.escape(n)}</p>")
                if entry.get("fig") is not None:
                    parts.append(fig(entry["fig"]))
            parts.append("<p><a href='#maneuvers'>↑ indice manovre</a></p></section>")
    parts.append("</main></body></html>")
    step(1.0, "Fatto")
    return "\n".join(parts)
