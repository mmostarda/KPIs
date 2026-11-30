"""GUI per confrontare due PerfTable.

Avvio (dalla cartella perf_compare/):   streamlit run app.py      oppure   python compare.py --gui
"""

from __future__ import annotations

import copy
import io
import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from perfcompare import analysis as an  # noqa: E402
from perfcompare import defaults, plots  # noqa: E402
from perfcompare.clusters import sort_key  # noqa: E402
from perfcompare.loader import read_mapping, read_perftable, short_name, write_mapping_template  # noqa: E402
from perfcompare.report import build_html, to_excel_bytes  # noqa: E402

st.set_page_config(page_title="Confronto PerfTable", page_icon="📦", layout="wide")
PLOT_CFG = {"displaylogo": False, "toImageButtonOptions": {"format": "png", "scale": 2}}


# --------------------------------------------------------------------------------------------
# Lettura (con cache: si rilegge solo se cambia il file)
# --------------------------------------------------------------------------------------------

@st.cache_data(show_spinner="Lettura Excel…")
def load_table(data: bytes, label: str, name: str):
    return read_perftable(io.BytesIO(data), name=name, source_label=label)


@st.cache_data
def load_mapping(data: bytes | None, label: str):
    if data is None:
        return {}
    return read_mapping(io.BytesIO(data), is_csv=label.lower().endswith(".csv"))


def _browse(key: str, title: str):
    """Pulsante 'Sfoglia…' con la finestra di Windows (solo se tkinter è disponibile)."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        return
    def pick():
        # callback: gira prima che la casella di testo venga ricreata, quindi può cambiarne il valore
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        p = filedialog.askopenfilename(title=title, filetypes=[("Excel", "*.xlsx *.xlsm"), ("CSV", "*.csv")])
        root.destroy()
        if p:
            st.session_state[key] = p

    st.button("Sfoglia…", key=f"b_{key}", on_click=pick)


def file_input(key: str, title: str, default: str | None, optional: bool = False):
    """Percorso (precompilato dal default) oppure upload. Restituisce (bytes, etichetta) o (None, '')."""
    if key not in st.session_state:
        p = defaults.resolve(default)
        st.session_state[key] = str(p) if p else ""
    st.text_input(title, key=key, placeholder="percorso del file" + (" (facoltativo)" if optional else ""))
    _browse(key, title)
    with st.expander("…oppure carica il file"):
        up = st.file_uploader(title, type=["xlsx", "xlsm"] + (["csv"] if optional else []),
                              key=f"u_{key}", label_visibility="collapsed")
    if up is not None:
        return up.getvalue(), up.name
    path = st.session_state[key].strip().strip('"')
    if path:
        p = Path(path)
        if p.exists():
            return p.read_bytes(), str(p)
        st.error(f"File non trovato: {path}")
    return None, ""


# --------------------------------------------------------------------------------------------
# Barra laterale: file, mapping, opzioni
# --------------------------------------------------------------------------------------------

with st.sidebar:
    st.header("1 · File da confrontare")
    da, la = file_input("file_a", "File A (riferimento)", defaults.FILE_A)
    db, lb = file_input("file_b", "File B (confrontato con A)", defaults.FILE_B)
    c1, c2 = st.columns(2)
    name_a = c1.text_input("Etichetta A", value=short_name(la) if la else "A")
    name_b = c2.text_input("Etichetta B", value=short_name(lb) if lb else "B")

    st.header("2 · Mapping KPI")
    dm, lm = file_input("mapping", "Excel colonna → nome KPI", defaults.MAPPING, optional=True)
    st.caption("Colonne: Colonna | KPI | Unità (facolt.) | Migliore = basso/alto (facolt.). "
               "Senza mapping si usano i codici (A, B, C…).")

    st.header("3 · Opzioni")
    level = st.radio("Raggruppa per", ["cluster", "subcluster"],
                     format_func={"cluster": "Cluster", "subcluster": "Sotto-cluster (Jump/Split/Uniform)"}.get)
    only_common = st.checkbox("Solo manovre valide in entrambi i file", value=True,
                              help="Se un test è rosso (o manca) in un file, viene tolto anche dall'altro.")

if da is None or db is None:
    st.title("Confronto PerfTable")
    st.info("Scegli i due file Excel nella barra laterale.")
    st.stop()

try:
    ta = load_table(da, la, name_a)
    tb = load_table(db, lb, name_b)
    mapping = load_mapping(dm, lm)
except Exception as e:  # noqa: BLE001 - errore di lettura mostrato all'utente
    st.error(f"Errore nella lettura: {e}")
    st.stop()

# copie: build_comparison può rinominare le etichette uguali (e gli oggetti in cache non vanno toccati)
cmp = an.build_comparison(copy.deepcopy(ta), copy.deepcopy(tb), mapping, only_common=only_common)
A, B = cmp.labels
stats = an.kpi_stats(cmp, level)
groups_rank = an.rank_groups(cmp, stats, level)
glob = an.rank_kpis_global(stats)
rec = an.recommend_kpis(cmp, stats, level)
man_rank = an.rank_maneuvers(cmp)

with st.sidebar:
    if not mapping:
        tpl = io.BytesIO()
        write_mapping_template(list(cmp.kpis), tpl)
        st.download_button("Scarica template mapping", data=tpl.getvalue(), file_name="mapping_KPI_template.xlsx")
    st.header("4 · Esporta")
    st.download_button("Risultati Excel", data=to_excel_bytes(cmp, level),
                       file_name=f"confronto_{A}_vs_{B}.xlsx")
    if st.button("Prepara report HTML"):
        st.session_state["html"] = build_html(cmp, level)
    if "html" in st.session_state:
        st.download_button("Scarica report HTML", data=st.session_state["html"],
                           file_name=f"confronto_{A}_vs_{B}.html", mime="text/html")

st.title(f"Confronto PerfTable: {A} vs {B}")
n_removed = len(set(cmp.a.removed_red) | set(cmp.b.removed_red))
m1, m2, m3, m4 = st.columns(4)
m1.metric("Manovre confrontate", int(cmp.tests.paired.sum()))
m2.metric("Scartate (rosse)", n_removed)
m3.metric("Cluster" if level == "cluster" else "Sotto-cluster", cmp.tests[level].nunique())
m4.metric("KPI", len(cmp.kpis), help=f"{len(glob)} informativi in almeno un cluster")

# --------------------------------------------------------------------------------------------
# Helper di selezione "intelligente"
# --------------------------------------------------------------------------------------------

score_of = dict(zip(glob.kpi, glob.score))
recommended_global = set(glob.kpi.head(5))
kpis_sorted = sorted(cmp.kpis, key=lambda k: -score_of.get(k, -1))


def kpi_fmt(k: str) -> str:
    star = "⭐ " if k in recommended_global else ""
    tail = "" if k in score_of else "  (costante)"
    return f"{star}{cmp.kpis[k].label}{tail}"


def groups_sorted() -> list[str]:
    return groups_rank.group.tolist()


def group_fmt(g: str) -> str:
    r = groups_rank.set_index("group").loc[g]
    return f"{g}  ({int(r.n_tests)} manovre)"


tab_s, tab_k, tab_c, tab_m, tab_d = st.tabs(
    ["💡 Suggerimenti", "📦 Per KPI", "🗂️ Per cluster", "🎯 Singola manovra", "📋 Dati e log"])

# --------------------------------------------------------------------------------------------
with tab_s:
    st.subheader("Cosa guardare")
    for line in an.text_summary(cmp, level):
        st.markdown(f"- {line}")
    st.plotly_chart(plots.delta_heatmap(cmp, level, stats=stats), width="stretch", config=PLOT_CFG)
    st.caption("Mediana di Δ% robusto = (B − A) / max(media |A|,|B| ; 5% del P95 del KPI). "
               "Blu = B migliore di A per i KPI con 'Migliore' nel mapping (↓ più basso è meglio, ↑ più alto è "
               "meglio); per gli altri rosso = B più alto, blu = B più basso. Il numero è sempre il Δ% col suo segno. "
               "Celle vuote: KPI costante o assente nel cluster.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Cluster, dal più rappresentativo**")
        st.dataframe(groups_rank, hide_index=True, width="stretch",
                     column_config={"mediana_abs_rel": st.column_config.NumberColumn("mediana |Δ%|", format="percent"),
                                    "score": st.column_config.ProgressColumn("punteggio", format="%.3f", min_value=0,
                                                                             max_value=float(groups_rank.score.max()
                                                                                             or 1))})
        st.markdown("**KPI più rappresentativi in generale**")
        st.dataframe(an.with_kpi_names(glob, cmp), hide_index=True, width="stretch",
                     column_config={"score": st.column_config.ProgressColumn(
                         "punteggio", format="%.3f", min_value=0, max_value=float(glob.score.max() or 1))})
    with c2:
        st.markdown("**KPI consigliati per cluster** (senza i ridondanti, |r| ≥ 0.95)")
        if len(rec):
            st.dataframe(an.with_kpi_names(rec[["group", "rank", "kpi", "n", "median_rel", "n_up", "n_down",
                                                "p_sign", "score", "verdict"]], cmp), hide_index=True, width="stretch",
                         column_config={"median_rel": st.column_config.NumberColumn("mediana Δ%", format="percent"),
                                        "p_sign": st.column_config.NumberColumn("p segno", format="%.2f")})
        st.markdown("**Manovre con le differenze maggiori**")
        st.dataframe(man_rank, hide_index=True, width="stretch",
                     column_config={"mediana_abs_rel": st.column_config.NumberColumn("mediana |Δ%|", format="percent"),
                                    "rispetto_al_cluster": st.column_config.NumberColumn("× cluster",
                                                                                         format="%.1f")})
    st.markdown("**Coppie manovra × KPI più diverse**")
    st.dataframe(an.with_kpi_names(an.top_pairs(cmp, 15), cmp), hide_index=True, width="stretch",
                 column_config={"rel": st.column_config.NumberColumn("Δ%", format="percent"),
                                "va": A, "vb": B})

# --------------------------------------------------------------------------------------------
with tab_k:
    c1, c2 = st.columns([2, 3])
    q = c1.text_input("Cerca KPI", placeholder="codice o parte del nome", key="kq")
    pool = [k for k in kpis_sorted if q.lower() in cmp.kpis[k].label.lower()] or kpis_sorted
    kpi = c1.selectbox("KPI (ordinati dal più rappresentativo, ⭐ = consigliati)", pool, format_func=kpi_fmt)
    avail = [g for g in groups_sorted()
             if not stats[(stats.group == g) & (stats.kpi == kpi) & stats.informative].empty]
    sel_g = c2.multiselect("Cluster (preselezionati quelli dove il KPI varia)", sorted(cmp.tests[level].unique(),
                           key=sort_key), default=sorted(avail, key=sort_key), format_func=group_fmt)
    st.plotly_chart(plots.box_kpi_by_group(cmp, kpi, sel_g, level), width="stretch", config=PLOT_CFG)
    s = stats[(stats.kpi == kpi) & stats.group.isin(sel_g)]
    st.dataframe(s[["group", "n", "informative", "median_A", "median_B", "median_rel", "n_up", "n_down",
                    "p_sign", "score", "verdict"]].rename(columns={"median_A": f"mediana {A}",
                                                                    "median_B": f"mediana {B}"}),
                 hide_index=True, width="stretch",
                 column_config={"median_rel": st.column_config.NumberColumn("mediana Δ%", format="percent")})

# --------------------------------------------------------------------------------------------
with tab_c:
    c1, c2, c3 = st.columns([2, 3, 1])
    grp = c1.selectbox("Cluster (dal più rappresentativo)", groups_sorted(), format_func=group_fmt)
    gs = stats[stats.group == grp].sort_values("score", ascending=False)
    inf = gs[gs.informative].kpi.tolist()
    top = rec[rec.group == grp].kpi.tolist() if len(rec) else []
    preset = c1.radio("KPI da mostrare", ["Consigliati", "Tutti gli informativi", "Scelgo io"], horizontal=True)
    if preset == "Consigliati":
        chosen = top or inf[:5]
    elif preset == "Tutti gli informativi":
        chosen = inf
    else:
        chosen = c2.multiselect("KPI", kpis_sorted, default=top or inf[:5], format_func=kpi_fmt)
    tests_in = cmp.tests.index[cmp.tests[level] == grp].tolist()
    sel_t = c2.multiselect("Manovre del cluster", tests_in, default=tests_in, key=f"tsel_{grp}")
    ncols = c3.slider("Colonne", 2, 6, 4)
    if len(tests_in) < an.MIN_N_GOOD:
        st.warning(f"Solo {len(tests_in)} manovre: il box plot è poco significativo, guarda anche la vista "
                   "'Singola manovra'.")
    st.plotly_chart(plots.box_group_kpis(cmp, grp, chosen, level, tests=sel_t, ncols=ncols),
                    width="stretch", config=PLOT_CFG)
    hidden = len(gs) - len(inf)
    if hidden:
        st.caption(f"{hidden} KPI costanti/vuoti in questo cluster non sono proposti: "
                   + ", ".join(cmp.kpis[k].label for k in gs[~gs.informative].kpi))

# --------------------------------------------------------------------------------------------
with tab_m:
    c1, c2 = st.columns(2)
    flt = c1.selectbox("Filtra per cluster", ["(tutti)"] + groups_sorted())
    order = man_rank.TestName.tolist() + [t for t in cmp.tests.index if t not in set(man_rank.TestName)]
    cand = [t for t in order if flt == "(tutti)" or cmp.tests.loc[t, level] == flt]
    mr = man_rank.set_index("TestName")
    test = c2.selectbox("Manovra (dalla più diversa)", cand, format_func=lambda t: (
        f"{t}  (mediana |Δ%| {mr.loc[t, 'mediana_abs_rel']:.1%})" if t in mr.index else t))
    only_inf = st.checkbox("Solo KPI informativi per questo cluster", value=True)
    gstats = stats[(stats.group == cmp.tests.loc[test, level]) & stats.informative]
    kp = gstats.kpi.tolist() if only_inf else None
    st.plotly_chart(plots.maneuver_delta(cmp, test, kp), width="stretch", config=PLOT_CFG)
    p = cmp.paired[cmp.paired.TestName == test]
    if kp:
        p = p[p.kpi.isin(kp)]
    p = p.assign(KPI=p.kpi.map(lambda k: cmp.kpis[k].label)).sort_values("rel", key=abs, ascending=False)
    k_det = st.selectbox("Dettaglio KPI: confronto con le altre manovre dello stesso sotto-cluster", p.kpi.tolist(),
                         format_func=lambda k: cmp.kpis[k].label)
    if k_det:
        st.plotly_chart(plots.maneuver_values(cmp, test, k_det), width="stretch", config=PLOT_CFG)
    st.dataframe(p[["KPI", "va", "vb", "delta", "rel"]], hide_index=True, width="stretch",
                 column_config={"va": A, "vb": B, "rel": st.column_config.NumberColumn("Δ%", format="percent")})

# --------------------------------------------------------------------------------------------
with tab_d:
    st.markdown("**Log**")
    for line in cmp.log:
        st.markdown(f"- {line}")
    st.markdown("**Classificazione delle manovre**")
    st.dataframe(cmp.tests.reset_index(), hide_index=True, width="stretch")
    st.markdown("**Dati appaiati (una riga per manovra × KPI)**")
    st.dataframe(an.with_kpi_names(cmp.paired.rename(columns={"va": A, "vb": B}), cmp), hide_index=True, width="stretch")
