"""GUI per confrontare due PerfTable.

Avvio (dalla cartella perf_compare/):   streamlit run app.py      oppure   python compare.py --gui
"""

from __future__ import annotations

import copy
import io
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from perfcompare import analysis as an  # noqa: E402
from perfcompare import defaults, plots  # noqa: E402
from perfcompare import calc, folders  # noqa: E402
from perfcompare import settings_store as store  # noqa: E402
from perfcompare.clusters import LEVELS, sort_key  # noqa: E402
from perfcompare.matfiles import MatError, merge as merge_mats, read_mat  # noqa: E402
from perfcompare.loader import read_mapping, read_perftable, short_name, write_mapping_template  # noqa: E402
from perfcompare.report import REPORT_SECTIONS, build_html, full_report, timeseries_report, to_excel_bytes  # noqa: E402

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


@st.cache_data(show_spinner="Lettura .mat…", max_entries=8)
def load_mat(data: bytes, label: str, name: str):
    return read_mat(data, name=name, source_label=label)


@st.cache_data(show_spinner="Lettura .mat…", max_entries=8)
def load_mat_path(path: str, mtime: float, name: str):
    """.mat da percorso (cartelle manovre); mtime nella chiave: si rilegge se il file cambia."""
    return read_mat(path, name=name)


def load_maneuver(files: dict | None, name: str, tags: list[str]):
    """Unisce i .mat selezionati (per etichetta) di una manovra. Restituisce (MatSignals | None, errori)."""
    if not files:
        return None, []
    parts, errs = [], []
    for tag in [t for t in files if t in tags]:
        p = files[tag]
        try:
            parts.append((tag, load_mat_path(str(p), p.stat().st_mtime, name)))
        except (MatError, OSError) as e:
            errs.append(f"{name} · {p.name}: {e}")
    return (merge_mats(parts, name) if parts else None), errs


@st.cache_data(show_spinner="Ricerca dei file .mat…", ttl=60)
def scan_folder(path: str):
    return folders.scan(path)


EXCEL_DIALOG = [("Excel", "*.xlsx *.xlsm"), ("CSV", "*.csv")]
MAT_DIALOG = [("MATLAB", "*.mat"), ("Tutti i file", "*.*")]


def _browse(key: str, title: str, filetypes=EXCEL_DIALOG, folder: bool = False):
    """Pulsante 'Sfoglia…' con la finestra di Windows (solo se tkinter è disponibile).
    folder=True: scelta di una cartella."""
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
        if folder:
            p = filedialog.askdirectory(title=title, initialdir=st.session_state.get(key) or None)
        else:
            p = filedialog.askopenfilename(title=title, filetypes=filetypes)
        root.destroy()
        if p:
            st.session_state[key] = p

    st.button("Sfoglia…", key=f"b_{key}", on_click=pick)


def file_input(key: str, title: str, default: str | None, optional: bool = False, types: list[str] | None = None,
               dialog=EXCEL_DIALOG):
    """Percorso (precompilato dal default) oppure upload. Restituisce (bytes, etichetta) o (None, '')."""
    if key not in st.session_state:
        p = defaults.resolve(default)
        st.session_state[key] = str(p) if p else ""
    st.text_input(title, key=key, placeholder="percorso del file" + (" (facoltativo)" if optional else ""))
    _browse(key, title, dialog)
    with st.expander("…oppure carica il file"):
        up = st.file_uploader(title, type=types or (["xlsx", "xlsm"] + (["csv"] if optional else [])),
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


def preset_ui(section: str, what: str, collect, apply, describe=None, can_save: bool = True,
              save_hint: str = ""):
    """Salva / carica / elimina preset con nome. collect() -> dict dei valori correnti;
    apply(values) -> messaggio (gira in un callback, prima che i widget vengano ricreati)."""
    data = store.load_all()[section]
    saved, start = data["presets"], data["startup"]
    msg_key = f"pmsg_{section}"

    def do_save():
        name = st.session_state.get(f"pname_{section}", "").strip()
        if not name:
            st.session_state[msg_key] = ("warning", "Scrivi un nome per il preset.")
            return
        store.save_preset(section, name, collect())
        st.session_state[msg_key] = ("success", f"Salvato «{name}». Verrà riapplicato quando rilanci l'app.")

    def do_load(name):
        note = apply(store.presets(section)[name])
        store.set_startup(section, name)
        st.session_state[msg_key] = ("success", f"Caricato «{name}» (riapplicato anche all'avvio)."
                                     + (f" {note}" if note else ""))

    def do_delete(name):
        store.delete_preset(section, name)
        st.session_state[msg_key] = ("info", f"Eliminato «{name}».")

    def no_startup():
        store.set_startup(section, None)
        st.session_state[msg_key] = ("info", "All'avvio non verrà applicato nessun preset.")

    title = f"💾 Salva / carica {what}" + (f" · all'avvio: {start}" if start else "")
    with st.expander(title):
        st.text_input("Nome del preset", key=f"pname_{section}", placeholder="es. Laterale standard")
        st.button("Salva impostazioni correnti", on_click=do_save, key=f"psave_{section}", width="stretch",
                  disabled=not can_save, help=save_hint or None)
        if saved:
            sel = st.selectbox(f"Preset salvati ({len(saved)})", list(saved), key=f"psel_{section}",
                               index=list(saved).index(start) if start in saved else 0)
            if describe:
                st.caption(describe(saved[sel]))
            c1, c2 = st.columns(2)
            c1.button("Carica", on_click=do_load, args=(sel,), key=f"pload_{section}", width="stretch")
            c2.button("Elimina", on_click=do_delete, args=(sel,), key=f"pdel_{section}", width="stretch")
        else:
            st.caption("Nessun preset salvato finora.")
        if start:
            st.button("Avvio senza preset", on_click=no_startup, key=f"pnostart_{section}", width="stretch",
                      help=f"Al prossimo avvio non riapplicare «{start}»")
        st.caption(f"Salvati in {store.settings_path().name}, nella cartella dell'app.")
    if msg_key in st.session_state:      # notifica visibile anche se il riquadro si richiude
        kind, text = st.session_state.pop(msg_key)
        st.toast(text, icon={"success": "✅", "warning": "⚠️", "info": "ℹ️"}[kind])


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
    level = st.radio("Raggruppa per", list(LEVELS), format_func=LEVELS.get, key="level",
                     help="Aderenza = numeri nel nome del test (es. Mu02to04 → µ 0.2 → 0.4). "
                          "Jump positive = la seconda aderenza è maggiore della prima, Jump negative il contrario.")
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
cmp_full = an.build_comparison(copy.deepcopy(ta), copy.deepcopy(tb), mapping, only_common=only_common)

# --------------------------------------------------------------------------------------------
# Filtro KPI (vale per tutte le viste, i suggerimenti e le esportazioni)
# --------------------------------------------------------------------------------------------

all_codes = list(cmp_full.kpis)
ORDER_BASES = {"file": "Come nel file (o nel mapping)", "rappr": "Dal più rappresentativo", "nome": "Alfabetico"}
const = an.constant_kpis(cmp_full)
no_const = [k for k in all_codes if k not in const]
if st.session_state.get("kpi_sig") != tuple(all_codes):
    # primo avvio o nuovi file: il preset di avvio salvato, altrimenti "tutti tranne i costanti"
    st.session_state["kpi_sig"] = tuple(all_codes)
    _start = store.startup("kpi_filter")
    _codes = [k for k in all_codes if _start and k in set(_start[1].get("kpis", []))]
    st.session_state["kpi_sel"] = _codes or no_const or all_codes
    _ord = (_start[1].get("ordine") if _start else None) or store.last("kpi_order") or {}
    st.session_state["kpi_ord_base"] = _ord.get("base", "file") if _ord.get("base") in ORDER_BASES else "file"
    st.session_state["kpi_ord_top"] = [k for k in _ord.get("top", []) if k in set(all_codes)]


def _order_state() -> dict:
    return {"base": st.session_state.get("kpi_ord_base", "file"), "top": list(st.session_state.get("kpi_ord_top", []))}


def _set_sel(codes):
    st.session_state["kpi_sel"] = [k for k in all_codes if k in set(codes)]


def _add_sel(codes):
    _set_sel(set(st.session_state["kpi_sel"]) | set(codes))


def _del_sel(codes):
    _set_sel(set(st.session_state["kpi_sel"]) - set(codes))


with st.sidebar:
    st.header("4 · Filtro KPI")
    q = st.text_input("Cerca KPI", key="kpi_q", placeholder="es. D, I, accel",
                      help="Codici o parti del nome, separati da virgola. Poi scegli cosa fare con i KPI trovati.")
    found = an.match_kpis(cmp_full, q) if q.strip() else []
    if q.strip():
        st.caption(f"Trovati {len(found)}: " + (", ".join(cmp_full.kpis[k].label for k in found[:8])
                                                + (" …" if len(found) > 8 else "") if found else "nessuno"))
    c1, c2 = st.columns(2)
    c1.button("Solo questi", on_click=_set_sel, args=(found,), disabled=not found, width="stretch",
              help="Tieni solo i KPI trovati")
    c2.button("Aggiungi", on_click=_add_sel, args=(found,), disabled=not found, width="stretch",
              help="Aggiungi i KPI trovati a quelli già inclusi")
    c1.button("Togli", on_click=_del_sel, args=(found,), disabled=not found, width="stretch",
              help="Togli i KPI trovati da quelli inclusi")
    c2.button("Tutti", on_click=_set_sel, args=(all_codes,), width="stretch")
    st.button("Tutti tranne i costanti", on_click=_set_sel, args=(no_const,), width="stretch",
              help="KPI sempre uguali in tutte le manovre: " + (", ".join(const) or "nessuno"))
    with st.expander(f"KPI inclusi: {len(st.session_state['kpi_sel'])} di {len(all_codes)}"):
        st.multiselect("KPI inclusi", all_codes, key="kpi_sel", label_visibility="collapsed",
                       format_func=lambda k: cmp_full.kpis[k].label)

    def _apply_kpi_preset(values):
        wanted = values.get("kpis", [])
        codes = [k for k in all_codes if k in set(wanted)]
        missing = [k for k in wanted if k not in set(all_codes)]
        st.session_state["kpi_sel"] = codes or st.session_state["kpi_sel"]
        if values.get("ordine"):
            base = values["ordine"].get("base", "file")
            st.session_state["kpi_ord_base"] = base if base in ORDER_BASES else "file"
            st.session_state["kpi_ord_top"] = [k for k in values["ordine"].get("top", []) if k in set(all_codes)]
        return (f"KPI non presenti in questi file: {', '.join(missing)}." if missing else "") + \
            ("" if codes else " Nessun KPI del preset è presente: filtro invariato.")

    st.header("5 · Ordine dei KPI")
    st.caption("Vale per matrici, tabelle, box plot del report ed Excel.")
    st.radio("Ordine di base", list(ORDER_BASES), format_func=ORDER_BASES.get, key="kpi_ord_base")
    st.multiselect("In cima, in quest'ordine", all_codes, key="kpi_ord_top",
                   format_func=lambda k: cmp_full.kpis[k].label, placeholder="scegli i KPI nell'ordine voluto",
                   help="I KPI scelti vanno per primi, nell'ordine in cui li selezioni; gli altri seguono "
                        "l'ordine di base. Per un ordine completo selezionali tutti.")
    store.set_last("kpi_order", _order_state())

    def _order_text(o):
        top = [cmp_full.kpis[k].label if k in cmp_full.kpis else k for k in o.get("top", [])]
        return ORDER_BASES.get(o.get("base", "file"), "?") + (" con in cima: " + ", ".join(top[:8])
                                                              + (" …" if len(top) > 8 else "") if top else "")

    def _kpi_describe(v):
        names = v.get("nomi") or v.get("kpis", [])
        txt = f"{len(v.get('kpis', []))} KPI: " + ", ".join(names[:12]) + (" …" if len(names) > 12 else "")
        return txt + (f" · Ordine: {_order_text(v['ordine'])}" if v.get("ordine") else " · Ordine non salvato")

    st.checkbox("Salva anche l'ordine dei KPI nel preset", value=True, key="kpi_save_order",
                help="Caricando il preset tornano sia i KPI inclusi sia il loro ordine")
    preset_ui("kpi_filter", "set di KPI e ordine", describe=_kpi_describe,
              collect=lambda: {"kpis": list(st.session_state["kpi_sel"]),
                               "nomi": [cmp_full.kpis[k].label for k in st.session_state["kpi_sel"]],
                               **({"ordine": _order_state()} if st.session_state.get("kpi_save_order", True)
                                  else {})},
              apply=_apply_kpi_preset)

if not st.session_state["kpi_sel"]:
    st.warning("Nessun KPI selezionato: scegline almeno uno nel filtro della barra laterale.")
    st.stop()
cmp = an.subset_kpis(cmp_full, st.session_state["kpi_sel"])
A, B = cmp.labels
stats = an.kpi_stats(cmp, level)
groups_rank = an.rank_groups(cmp, stats, level)
glob = an.rank_kpis_global(stats)
_base = {"file": list(cmp.kpis), "rappr": list(glob.kpi) + [k for k in cmp.kpis if k not in set(glob.kpi)],
         "nome": sorted(cmp.kpis, key=lambda k: cmp.kpis[k].label.lower())}[st.session_state.get("kpi_ord_base",
                                                                                                 "file")]
cmp = an.order_kpis(cmp, list(st.session_state.get("kpi_ord_top", [])) + _base)
rec = an.recommend_kpis(cmp, stats, level)
man_rank = an.rank_maneuvers(cmp)

with st.sidebar:
    if not mapping:
        tpl = io.BytesIO()
        write_mapping_template(list(cmp.kpis), tpl)
        st.download_button("Scarica template mapping", data=tpl.getvalue(), file_name="mapping_KPI_template.xlsx")
    st.header("6 · Esporta")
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
m3.metric(LEVELS[level], cmp.tests[level].nunique())
m4.metric("KPI", f"{len(cmp.kpis)} / {len(cmp_full.kpis)}",
          help=f"KPI inclusi dal filtro / totali; {len(glob)} informativi in almeno un cluster")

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


GL = LEVELS[level]
tab_s, tab_k, tab_c, tab_m, tab_mu, tab_t, tab_r, tab_d = st.tabs(
    ["💡 Suggerimenti", "📦 Per KPI", f"🗂️ Per {GL.lower()}", "🎯 Singola manovra", "📉 Trend aderenza",
     "📈 Time series", "📄 Report", "📋 Dati e log"])
TREND_CTX: dict = {"x": "mu2", "tests": None, "scope": "tutte le manovre con l'aderenza nel nome"}
TS_CTX: dict = {}     # impostazioni correnti del grafico time series (cartelle), per il tab Report

# --------------------------------------------------------------------------------------------
with tab_s:
    st.subheader("Cosa guardare")
    for line in an.text_summary(cmp, level):
        st.markdown(f"- {line}")
    hm_mode = st.radio("Heatmap", ["Per gruppo", "Run per run"], horizontal=True, key="hm_mode",
                       format_func=lambda m: f"Per {GL.lower()}" if m == "Per gruppo" else m)
    if hm_mode == "Per gruppo":
        st.plotly_chart(plots.delta_heatmap(cmp, level, stats=stats), width="stretch", config=PLOT_CFG)
    else:
        h1, h2, h3 = st.columns([3, 1, 1])
        hm_groups = h1.multiselect(f"{GL} da mostrare", sorted(cmp.tests[level].unique(), key=sort_key),
                                   default=sorted(cmp.tests[level].unique(), key=sort_key), key=f"hm_g_{level}")
        hm_inf = h2.checkbox("Solo KPI che variano", value=True,
                             help="Lascia vuote le celle dei KPI costanti in quel cluster")
        hm_txt = h3.checkbox("Valori nelle celle", value=True)
        st.plotly_chart(plots.delta_heatmap_runs(cmp, level, groups=hm_groups, stats=stats,
                                                 only_informative=hm_inf, show_text=hm_txt),
                        width="stretch", config=PLOT_CFG)
    st.caption("Mediana di Δ% robusto = (B − A) / max(media |A|,|B| ; 5% del P95 del KPI). "
               "Blu = B migliore di A per i KPI con 'Migliore' nel mapping (↓ più basso è meglio, ↑ più alto è "
               "meglio); per gli altri rosso = B più alto, blu = B più basso. Il numero è sempre il Δ% col suo segno. "
               "Celle vuote: KPI costante o assente nel cluster.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"**{GL}: dal più rappresentativo**")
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
        st.markdown(f"**KPI consigliati per {GL.lower()}** (senza i ridondanti, |r| ≥ 0.95)")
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
    sel_g = c2.multiselect(f"{GL} (preselezionati quelli dove il KPI varia)", sorted(cmp.tests[level].unique(),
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
    grp = c1.selectbox(f"{GL} (dal più rappresentativo)", groups_sorted(), format_func=group_fmt)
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
    sel_t = c2.multiselect("Manovre del gruppo", tests_in, default=tests_in, key=f"tsel_{grp}")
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
    flt = c1.selectbox(f"Filtra per {GL.lower()}", ["(tutti)"] + groups_sorted())
    order = man_rank.TestName.tolist() + [t for t in cmp.tests.index if t not in set(man_rank.TestName)]
    cand = [t for t in order if flt == "(tutti)" or cmp.tests.loc[t, level] == flt]
    mr = man_rank.set_index("TestName")
    test = c2.selectbox("Manovra (dalla più diversa)", cand, format_func=lambda t: (
        f"{t}  (mediana |Δ%| {mr.loc[t, 'mediana_abs_rel']:.1%})" if t in mr.index else t))
    o1, o2 = st.columns(2)
    only_inf = o1.checkbox("Solo KPI informativi per questo gruppo", value=True)
    by_order = o2.radio("Ordine", ["Ordine dei KPI scelto", "Dalla differenza più grande"], horizontal=True,
                        key="m_order") == "Ordine dei KPI scelto"
    gstats = stats[(stats.group == cmp.tests.loc[test, level]) & stats.informative]
    kp = gstats.kpi.tolist() if only_inf else None
    st.caption(f"{cmp.tests.loc[test, 'subcluster']} · {cmp.tests.loc[test, 'aderenza']}")
    st.plotly_chart(plots.maneuver_delta(cmp, test, kp, by_kpi_order=by_order), width="stretch", config=PLOT_CFG)
    p = cmp.paired[cmp.paired.TestName == test]
    if kp:
        p = p[p.kpi.isin(kp)]
    _pos = {k: i for i, k in enumerate(cmp.kpis)}
    p = p.assign(KPI=p.kpi.map(lambda k: cmp.kpis[k].label))
    p = p.sort_values("kpi", key=lambda c: c.map(_pos)) if by_order else p.sort_values("rel", key=abs, ascending=False)
    k_det = st.selectbox("Dettaglio KPI: confronto con le altre manovre dello stesso sotto-cluster", p.kpi.tolist(),
                         format_func=lambda k: cmp.kpis[k].label)
    if k_det:
        st.plotly_chart(plots.maneuver_values(cmp, test, k_det), width="stretch", config=PLOT_CFG)
    st.dataframe(p[["KPI", "va", "vb", "delta", "rel"]], hide_index=True, width="stretch",
                 column_config={"va": A, "vb": B, "rel": st.column_config.NumberColumn("Δ%", format="percent")})

# --------------------------------------------------------------------------------------------
with tab_mu:
    mu_tests = cmp.tests[cmp.tests.paired & cmp.tests.mu1.notna()]
    if mu_tests.empty:
        st.info("Nessuna manovra con le aderenze nel nome (es. ..._Mu02to04_...).")
    else:
        st.markdown("Come cambiano i KPI con l'aderenza (numeri nel nome: `Mu02to04` → µ1 = 0.2, µ2 = 0.4). "
                    "Conviene restringere a un tipo di manovra, perché manovre diverse hanno valori diversi.")
        subs = sorted(mu_tests.subcluster.unique(), key=sort_key)
        t1, t2, t3 = st.columns([3, 1.3, 1.3])
        st.session_state.setdefault("tr_groups", [])
        st.session_state["tr_groups"] = [g for g in st.session_state["tr_groups"] if g in subs]
        tr_groups = t1.multiselect("Manovre (sotto-cluster)", subs, key="tr_groups", placeholder="tutte",
                                   format_func=lambda g: f"{g} ({int((mu_tests.subcluster == g).sum())})")
        tr_x = t2.radio("Asse x", list(an.MU_X), format_func=an.MU_X.get, key="tr_x")
        tr_min = t3.number_input("Livelli di µ minimi", 2, 6, 3, key="tr_min",
                                 help="KPI mostrati nel grafico dei trend solo se le manovre coprono almeno "
                                      "questi valori diversi di aderenza")
        tr_tests = mu_tests.index[mu_tests.subcluster.isin(tr_groups)].tolist() if tr_groups else None
        TREND_CTX.update(x=tr_x, tests=tr_tests, scope=", ".join(tr_groups) if tr_groups else
                         "tutte le manovre con l'aderenza nel nome")
        tt = an.trend_table(cmp, tr_x, tr_tests)
        st.plotly_chart(plots.trend_bars(cmp, tt, tr_x, min_levels=tr_min), width="stretch", config=PLOT_CFG)
        st.caption("ρ = correlazione di rango di Spearman tra aderenza e KPI (+1 il KPI cresce sempre con µ, −1 "
                   "cala sempre). ρ Δ% dice se la differenza tra " + B + " e " + A + " dipende dall'aderenza. "
                   "Con poche manovre ρ è indicativo.")
        tts = tt.sort_values("trend", ascending=False, na_position="last")
        if len(tts):
            k_tr = st.selectbox("KPI (dal trend più marcato)", tts.kpi.tolist(), key="tr_kpi",
                                format_func=lambda k: f"{cmp.kpis[k].label}  (ρ max {tts.set_index('kpi').trend[k]:.2f})"
                                if pd.notna(tts.set_index('kpi').trend[k]) else cmp.kpis[k].label)
            g1, g2 = st.columns(2)
            g1.plotly_chart(plots.kpi_vs_mu(cmp, k_tr, tr_x, tr_tests), width="stretch", config=PLOT_CFG)
            g2.plotly_chart(plots.kpi_vs_mu(cmp, k_tr, tr_x, tr_tests, y="rel"), width="stretch", config=PLOT_CFG)
            st.dataframe(an.with_kpi_names(tt, cmp), hide_index=True, width="stretch",
                         column_config={c: st.column_config.NumberColumn(c.replace("rho_", "ρ "), format="%.2f")
                                        for c in ("rho_A", "rho_B", "rho_delta", "trend")})

# --------------------------------------------------------------------------------------------
with tab_t:
    TS_DEFAULTS = {"ts_rows": 2, "ts_cols": 1, "ts_h": 260, "ts_shared": True}
    if "ts_started" not in st.session_state:          # primo avvio: preset di avvio salvato, se c'è
        st.session_state["ts_started"] = True
        _start = store.startup("time_series")
        if _start:
            st.session_state["ts_pending"] = _start[1]

    def _ts_collect() -> dict:
        n = int(st.session_state.get("ts_rows", 2)) * int(st.session_state.get("ts_cols", 1))
        return {"rows": int(st.session_state.get("ts_rows", 2)), "cols": int(st.session_state.get("ts_cols", 1)),
                "height": int(st.session_state.get("ts_h", 260)), "shared": bool(st.session_state.get("ts_shared", True)),
                "panels": [{"vars": list(st.session_state.get(f"ts_vars_{i}", [])),
                            "show": st.session_state.get(f"ts_show_{i}", "both")} for i in range(n)],
                "calc": st.session_state.get("ts_calc", st.session_state.get("ts_calc_saved", ""))}

    def _ts_describe(v) -> str:
        pans = v.get("panels", [])
        show = {"both": "entrambi", "A": f"solo {A}", "B": f"solo {B}"}
        parts = [f"Griglia {v.get('rows', '?')} × {v.get('cols', '?')}"]
        parts += [f"{i + 1}: {', '.join(p.get('vars', [])) or '—'} ({show.get(p.get('show'), '')})"
                  for i, p in enumerate(pans)]
        n_calc = len([ln for ln in v.get("calc", "").splitlines() if ln.split("#")[0].strip()])
        if n_calc:
            parts.append(f"{n_calc} calcoli")
        return " · ".join(parts)

    def _ts_apply(values) -> str:
        # applicato al prossimo disegno dei controlli (i widget esistono solo con un .mat caricato)
        st.session_state["ts_pending"] = values
        return ""
    def _mat_info(m):
        lo, hi = m.t_range
        nb = m.n_time_bases
        st.caption(f"{m.name}: {len(m.signals)} segnali · "
                   + (f"{len(m.time)} campioni" if nb == 1 else
                      f"{nb} basi tempo diverse ({len(m.times)} segnali non sul tempo principale)")
                   + f" · t = {lo:.4g} … {hi:.4g}")
        with st.expander(f"Segnali letti ({len(m.signals)})"):
            st.dataframe([{"segnale": v, **({"file": m.origin.get(v, "")} if m.origin else {}),
                           "campioni": len(m.t_of(v)),
                           "t inizio": float(m.t_of(v)[0]), "t fine": float(m.t_of(v)[-1]),
                           "tempo": "principale" if v not in m.times else "proprio"}
                          for v in m.signals], hide_index=True, width="stretch")
        if m.skipped:
            with st.expander(f"{len(m.skipped)} variabili non plottabili"):
                st.dataframe([{"variabile": v, "motivo": r} for v, r in m.skipped.items()],
                             hide_index=True, width="stretch")

    SRC_OPTS = {"dir": "📁 Cartelle delle manovre (*_Sensify.mat)", "file": "📄 Due file .mat"}
    if st.session_state.get("ts_src") not in SRC_OPTS:
        st.session_state["ts_src"] = store.last("ts_src", "dir") if store.last("ts_src") in SRC_OPTS else "dir"
    ts_src = st.radio("Sorgente dei segnali", list(SRC_OPTS), format_func=SRC_OPTS.get, key="ts_src",
                      horizontal=True, on_change=lambda: store.set_last("ts_src", st.session_state["ts_src"]))
    st.caption("Segnali letti dai .mat: array con il tempo nella variabile `time`, struct con tempo proprio "
               "(`X.time` + `X.signals.values`, formato Simulink, oppure `X.time` + `X.values`) e struct "
               "di array (`veh.Ax`, …). Ogni segnale usa il suo tempo.")
    mats: dict[str, object] = {"A": None, "B": None}
    man_rows: list[dict] = []          # manovre da cartella (per il report di tutte le manovre)
    mat_tags: list[str] = []
    man_sel = ""
    if ts_src == "file":
        st.markdown(f"Scegli il file **.mat** della stessa manovra per le due opzioni ({A} e {B}).")
        ca, cb = st.columns(2)
        for col, k, lab in ((ca, "A", A), (cb, "B", B)):
            with col:
                data, label = file_input(f"mat_{k}", f"File .mat {lab}", None, optional=True, types=["mat"],
                                         dialog=MAT_DIALOG)
                if data is not None:
                    try:
                        mats[k] = load_mat(data, label, lab)
                        _mat_info(mats[k])
                    except MatError as e:
                        st.error(str(e))
    else:
        st.markdown(f"Scegli le due cartelle con i log delle manovre ({A} e {B}): una sottocartella per manovra "
                    "con i suoi file .mat (es. `<manovra>.mat` e `<manovra>_Sensify.mat`). I .mat della stessa "
                    "manovra vengono uniti, così hai a disposizione i segnali di tutti i file. Le manovre vengono "
                    "appaiate per nome e confrontate una alla volta con le impostazioni del grafico qui sotto.")
        ca, cb = st.columns(2)
        scans = {}
        for col, k, lab in ((ca, "A", A), (cb, "B", B)):
            with col:
                key = f"dir_{k}"
                if key not in st.session_state:
                    st.session_state[key] = store.last(key, "") or ""
                st.text_input(f"Cartella {lab}", key=key, placeholder="es. C:\\…\\BL18_1_NN_mu02")
                _browse(key, f"Cartella delle manovre {lab}", folder=True)
                path = st.session_state[key].strip().strip('"')
                if path:
                    sc = scan_folder(path)
                    for w in sc.warnings:
                        st.warning(w)
                    if sc.files:
                        scans[k] = sc
                        st.caption(f"{len(sc.files)} manovre · file: {', '.join(sc.tags)}")
                        store.set_last(key, path)          # riproposta al prossimo avvio
        if scans:
            st.button("↻ Rileggi le cartelle", key="dir_refresh", on_click=scan_folder.clear,
                      help="Se nel frattempo sono state aggiunte manovre")
        rows = folders.pair(scans.get("A"), scans.get("B"))
        all_tags = folders.sort_tags({t for sc in scans.values() for t in sc.tags})
        mat_tags = all_tags
        if len(all_tags) > 1:
            if "ts_tags" not in st.session_state:
                saved_tags = store.last("mat_tags")
                st.session_state["ts_tags"] = [t for t in (saved_tags or all_tags) if t in all_tags] or all_tags
            st.session_state["ts_tags"] = [t for t in st.session_state["ts_tags"] if t in all_tags]
            mat_tags = st.multiselect(
                "File .mat da unire per ogni manovra", all_tags, key="ts_tags",
                help=f"«{folders.MAIN_TAG}» = <manovra>.mat; le altre etichette sono il suffisso del nome "
                     "(es. Sensify = <manovra>_Sensify.mat). Se un segnale ha lo stesso nome in due file, quello "
                     "del file che segue in questo elenco diventa <etichetta>.<nome> (es. Sensify.Ax).")
            store.set_last("mat_tags", mat_tags)
            if not mat_tags:
                st.warning("Scegli almeno un file da unire.")
        if rows and mat_tags:
            n_both = sum(1 for r in rows if r["A"] and r["B"])
            only_a = [r["maneuver"] for r in rows if r["A"] and not r["B"]]
            only_b = [r["maneuver"] for r in rows if r["B"] and not r["A"]]
            msg = f"{n_both} manovre in entrambe le cartelle"
            if only_a:
                msg += f" · {len(only_a)} solo in {A}"
            if only_b:
                msg += f" · {len(only_b)} solo in {B}"
            st.caption(msg)
            groups_m: list[str] = []
            for r in rows:
                for g in (r["cluster"], r["subcluster"]):
                    if g not in groups_m:
                        groups_m.append(g)
            f1, f2 = st.columns([2, 1])
            g_sel = f1.selectbox("Tipologia di manovra", ["(tutte)"] + groups_m, key="ts_mgroup",
                                 format_func=lambda g: g if " · " not in g else "    └ " + g.split(" · ", 1)[1])
            only_both = f2.checkbox("Solo manovre presenti in entrambe", value=True, key="ts_mboth",
                                    disabled=not (only_a or only_b))
            man_rows = [r for r in rows if (g_sel == "(tutte)" or g_sel in (r["cluster"], r["subcluster"]))
                        and (not only_both or (r["A"] and r["B"]))]
            opts = [r["maneuver"] for r in man_rows]
            info = {r["maneuver"]: r for r in man_rows}
            if not opts:
                st.info("Nessuna manovra con questi filtri.")
            else:
                if st.session_state.get("ts_man") not in opts:
                    st.session_state["ts_man"] = opts[0]

                def _step(d, opts=opts):
                    i = opts.index(st.session_state["ts_man"]) if st.session_state["ts_man"] in opts else 0
                    st.session_state["ts_man"] = opts[(i + d) % len(opts)]

                def man_fmt(n):
                    r = info[n]
                    miss = "" if r["A"] and r["B"] else f"   (solo {A if r['A'] else B})"
                    return f"{n}{miss}"
                m1, m2, m3 = st.columns([0.6, 5, 0.6], vertical_alignment="bottom")
                m1.button("◀", key="ts_prev", on_click=_step, args=(-1,), width="stretch", help="Manovra precedente")
                man_sel = m2.selectbox(f"Manovra ({opts.index(st.session_state['ts_man']) + 1} di {len(opts)})",
                                       opts, key="ts_man", format_func=man_fmt)
                m3.button("▶", key="ts_next", on_click=_step, args=(1,), width="stretch", help="Manovra successiva")
                r = info[man_sel]
                for k, lab in (("A", A), ("B", B)):
                    mats[k], errs_k = load_maneuver(r[k], lab, mat_tags)
                    for e in errs_k:
                        st.error(e)
                for col, k, lab in zip(st.columns(2), ("A", "B"), (A, B)):
                    with col:
                        if r[k] is None:
                            st.caption(f"{lab}: manovra assente in questa cartella")
                        elif mats[k] is not None:
                            used = [p for t, p in r[k].items() if t in mat_tags]
                            st.caption(f"{lab}: {r[k][next(iter(r[k]))].parent.name} · "
                                       + " + ".join(p.name for p in used), help="\n".join(map(str, used)))
                            _mat_info(mats[k])
                        else:
                            st.caption(f"{lab}: nessuno dei file scelti in questa manovra")
    loaded = {k: m for k, m in mats.items() if m is not None}
    # sempre visibile: i preset si possono caricare anche prima di aprire i .mat (vengono applicati appena
    # carichi un file); per salvare serve un .mat aperto, perché i controlli del grafico esistono solo allora
    preset_ui("time_series", "impostazioni del grafico e calcoli", collect=_ts_collect, apply=_ts_apply,
              describe=_ts_describe, can_save=bool(loaded),
              save_hint="" if loaded else "Carica almeno un .mat per impostare e salvare il grafico")
    if not loaded:
        st.info("Carica almeno un file .mat." if ts_src == "file" else
                "Scegli almeno una cartella con le manovre (sottocartelle con i file _Sensify.mat).")
    else:
        pend = st.session_state.pop("ts_pending", None)
        if pend and "calc" in pend:
            st.session_state["ts_calc"] = pend["calc"]
        # il testo dei calcoli sopravvive anche se per un attimo nessun .mat è caricato
        st.session_state.setdefault("ts_calc", st.session_state.get("ts_calc_saved", ""))
        for k, v in TS_DEFAULTS.items():
            st.session_state.setdefault(k, v)

        # ---------------- Calcoli: statistiche e nuovi segnali ----------------
        base_names = sorted(set().union(*(m.signals for m in loaded.values())), key=str.lower)
        t_lo = float(min(m.t_range[0] for m in loaded.values()))
        t_hi = float(max(m.t_range[1] for m in loaded.values()))
        CALC_FUNCS = {"std": "deviazione standard", "mean": "media", "rms": "RMS", "min": "minimo",
                      "max": "massimo", "p2p": "picco-picco", "derivative": "derivata", "integral": "integrale",
                      "lowpass": "filtro passa-basso", "movmean": "media mobile"}

        def _add_calc_line():
            f = st.session_state["cb_func"]
            sig = st.session_state["cb_sig"]
            arg = calc.ident(sig) if sig not in st.session_state.get("ts_derived", []) else sig
            if f in calc.STAT_FUNCS:
                a, b = st.session_state["cb_range"]
                expr = f"{f}({arg})" if (a, b) == (t_lo, t_hi) else f"{f}({arg}, {a:g}, {b:g})"
            elif f == "lowpass":
                expr = f"lowpass({arg}, {st.session_state['cb_fc']:g})"
            elif f == "movmean":
                expr = f"movmean({arg}, {st.session_state['cb_win']:g})"
            else:
                expr = f"{f}({arg})"
            name = st.session_state.get("cb_name", "").strip() or f"{f}{calc.ident(sig)}"
            cur = st.session_state.get("ts_calc", "").rstrip("\n")
            st.session_state["ts_calc"] = (cur + "\n" if cur else "") + f"{name} = {expr}"
            st.session_state["cb_name"] = ""

        with st.expander("🧮 Calcoli: statistiche e nuovi segnali", expanded=True):
            st.caption("Costruisci una riga qui sotto oppure scrivila direttamente nelle definizioni. "
                       "Ogni riga viene calcolata su entrambi i file; i risultati si plottano come gli altri segnali.")
            b1, b2, b3, b4, b5 = st.columns([1.3, 1.6, 2.4, 1.3, 0.9])
            f_sel = b1.selectbox("Funzione", list(CALC_FUNCS), key="cb_func",
                                 format_func=lambda f: f"{f} · {CALC_FUNCS[f]}")
            sig_opts = base_names + [d for d in st.session_state.get("ts_derived", []) if d not in base_names]
            b2.selectbox("Segnale", sig_opts, key="cb_sig")
            if f_sel in calc.STAT_FUNCS:
                if "cb_range" not in st.session_state or not (
                        t_lo <= st.session_state["cb_range"][0] <= st.session_state["cb_range"][1] <= t_hi):
                    st.session_state["cb_range"] = (t_lo, t_hi)
                b3.slider("Intervallo di tempo (t1, t2)", t_lo, t_hi, key="cb_range",
                          step=max((t_hi - t_lo) / 1000, 1e-6))
            elif f_sel == "lowpass":
                b3.number_input("Frequenza di taglio (Hz)", min_value=0.0, value=10.0, key="cb_fc", format="%g")
            elif f_sel == "movmean":
                b3.number_input("Finestra (s)", min_value=0.0, value=0.1, key="cb_win", format="%g")
            else:
                b3.caption("Nessun parametro: vale su tutto il segnale.")
            b4.text_input("Nome", key="cb_name", placeholder=f"{f_sel}{calc.ident(st.session_state['cb_sig'])}"
                          if st.session_state.get("cb_sig") else "nome")
            b5.button("Aggiungi", on_click=_add_calc_line, width="stretch", key="cb_add")
            st.text_area("Definizioni (una per riga: nome = espressione)", key="ts_calc", height=150,
                         placeholder="stdAx = std(Ax, 10, 50)\nJerkAx = derivative(Ax)\n"
                                     "JerkAxF = derivative(lowpass(Ax, 10))",
                         help="Ctrl+Invio per applicare")
            st.session_state["ts_calc_saved"] = st.session_state["ts_calc"]
            with st.popover("Funzioni disponibili"):
                st.markdown(calc.help_text())

            defs = calc.parse(st.session_state["ts_calc"])
            results = {k: calc.evaluate(defs, m) for k, m in loaded.items()}
            # errori: una riga per messaggio (uguale nei due file = mostrato una volta)
            errs: dict[tuple[int, str], list[str]] = {}
            for k, r in results.items():
                for ln, msg in r.errors.items():
                    errs.setdefault((ln, msg), []).append(loaded[k].name)
            for (ln, msg), who in sorted(errs.items()):
                src = "" if len(who) == len(loaded) else f" ({', '.join(who)})"
                st.error(f"Riga {ln}{src}: {msg}")
            notes: dict[tuple[int, str], list[str]] = {}
            for k, r in results.items():
                for ln, msg in r.notes.items():
                    notes.setdefault((ln, msg), []).append(loaded[k].name)
            for (ln, msg), who in sorted(notes.items()):
                src = "" if len(who) == len(loaded) else f" ({', '.join(who)})"
                st.info(f"Riga {ln}{src}: {msg}")
            stat_rows = []
            for d in defs:
                vals = {k: r.stats.get(d.name) for k, r in results.items()}
                if any(v is not None for v in vals.values()):
                    va, vb = vals.get("A"), vals.get("B")
                    row = {"nome": d.name, "espressione": d.expr, A: va, B: vb}
                    if va is not None and vb is not None:
                        row[f"Δ ({B} − {A})"] = vb - va
                        row["Δ%"] = (vb - va) / abs(va) if va else None
                    stat_rows.append(row)
            if stat_rows:
                st.markdown("**Valori statistici**")
                st.dataframe(stat_rows, hide_index=True, width="stretch",
                             column_config={"Δ%": st.column_config.NumberColumn("Δ%", format="percent")})
            derived = [d.name for d in defs if any(d.name in r.signals for r in results.values())]
            st.session_state["ts_derived"] = derived
            if derived:
                st.caption("Segnali calcolati, disponibili nei subplot (ƒ): " + ", ".join(derived))

        mats = {k: (calc.with_derived(m, results[k]) if m is not None else None) for k, m in mats.items()}
        loaded = {k: m for k, m in mats.items() if m is not None}

        # variabili: prima i segnali calcolati, poi quelli presenti in entrambi i file
        names = {k: set(m.signals) for k, m in loaded.items()}
        common = set.intersection(*names.values())
        allv = sorted(set.union(*names.values()), key=lambda v: (v not in derived, v not in common, v.lower()))

        def var_fmt(v: str) -> str:
            tag = "ƒ " if v in derived else ""
            if v in common or len(loaded) == 1:
                return tag + v
            return f"{tag}{v}  (solo {loaded[next(k for k in loaded if v in names[k])].name})"

        ts_note = ""
        if pend:                                         # preset da applicare prima di creare i widget
            st.session_state["ts_rows"] = int(min(8, max(1, pend.get("rows", 2))))
            st.session_state["ts_cols"] = int(min(4, max(1, pend.get("cols", 1))))
            st.session_state["ts_h"] = int(min(500, max(150, pend.get("height", 260))))
            st.session_state["ts_shared"] = bool(pend.get("shared", True))
            lost = []
            for i, p in enumerate(pend.get("panels", [])):
                st.session_state[f"ts_vars_{i}"] = [v for v in p.get("vars", []) if v in allv]
                st.session_state[f"ts_want_{i}"] = list(p.get("vars", []))
                lost += [v for v in p.get("vars", []) if v not in allv]
                st.session_state[f"ts_show_{i}"] = p.get("show", "both") if p.get("show") in ("both", "A", "B") \
                    else "both"
            if lost:
                ts_note = "Variabili del preset non presenti in questi .mat: " + ", ".join(dict.fromkeys(lost))
        if ts_note:
            st.warning(ts_note)
        o1, o2, o3, o4 = st.columns([1, 1, 1.4, 1.4])
        n_rows = int(o1.number_input("Righe", 1, 8, key="ts_rows"))
        n_cols = int(o2.number_input("Colonne", 1, 4, key="ts_cols"))
        h_pan = o3.slider("Altezza di ogni subplot (px)", 150, 500, step=10, key="ts_h")
        shared = o4.checkbox("Asse tempo condiviso (zoom insieme)", key="ts_shared")
        show_opts = {"both": f"Entrambi ({A} e {B})", "A": f"Solo {A}", "B": f"Solo {B}"}
        panels = []
        st.caption(f"Griglia {n_rows} × {n_cols}: i subplot sono numerati per righe "
                   "(riga 1: colonna 1, 2, …; poi riga 2).")
        prev_allv = set(st.session_state.get("ts_allv_prev", allv))
        st.session_state["ts_allv_prev"] = list(allv)
        for i in range(n_rows * n_cols):
            r, c = divmod(i, n_cols)
            tag = f"Subplot {i + 1} (riga {r + 1}, col. {c + 1})" if n_cols > 1 else f"Subplot {i + 1}"
            c1, c2 = st.columns([4, 2])
            vkey = f"ts_vars_{i}"
            wkey = f"ts_want_{i}"     # selezione voluta: comprende i segnali assenti nella manovra corrente
            if vkey not in st.session_state:
                st.session_state[vkey] = list(st.session_state.get(wkey, allv[i:i + 1]))
            cur = [v for v in st.session_state[vkey] if v in allv]           # dopo un cambio file/manovra
            want = st.session_state.get(wkey, [])
            # ritornano i segnali voluti che mancavano nella manovra precedente (nell'ordine scelto)
            back = [v for v in want if v in allv and v not in prev_allv and v not in cur]
            if back and [v for v in want if v in cur] == cur:
                st.session_state[vkey] = [v for v in want if v in cur or v in back]
            else:                                      # selezione appena cambiata dall'utente: vale la sua
                st.session_state[vkey] = cur + back
            vars_i = c1.multiselect(f"{tag}: variabili", allv, key=vkey, format_func=var_fmt,
                                    placeholder="scrivi per cercare…")
            show_i = c2.radio(f"{tag}: mostra", list(show_opts), format_func=show_opts.get,
                              key=f"ts_show_{i}", horizontal=True)
            old_want = st.session_state.get(wkey, [])
            if all(v in allv for v in old_want):
                st.session_state[wkey] = list(vars_i)
            else:                    # tieni al loro posto i segnali voluti che mancano in questa manovra
                queue = [v for v in vars_i if v in old_want]
                new_want = [v for v in old_want if v not in allv or v in vars_i]
                new_want = [v if v not in allv else queue.pop(0) for v in new_want]
                st.session_state[wkey] = new_want + [v for v in vars_i if v not in old_want]
            panels.append({"vars": vars_i, "show": show_i})
        if ts_src == "dir" and rows and mat_tags:
            TS_CTX.update(rows=rows, tags=mat_tags, panels=panels, shared=shared, h=h_pan, cols=n_cols,
                          calc=st.session_state.get("ts_calc", ""), describe=_ts_describe(_ts_collect()))
        if man_sel:
            st.markdown(f"#### {man_sel}  ·  {folders.classify(man_sel)[1]}")
        st.plotly_chart(plots.timeseries(mats, panels, shared_x=shared, panel_height=h_pan, cols=n_cols),
                        width="stretch",
                        config=PLOT_CFG)
        st.caption("Con una sola variabile nel subplot: blu = " + A + ", arancio = " + B
                   + ". Con più variabili: un colore per variabile, linea continua = " + A + ", tratteggiata = "
                   + B + ". Trascina per zoomare, doppio click per tornare alla vista intera.")

        # ---------------- Report con tutte le manovre ----------------
        if ts_src == "dir" and man_rows:
            st.markdown("**📄 Report di tutte le manovre**")
            st.caption(f"Un grafico per manovra, con le impostazioni e i calcoli correnti, per le {len(man_rows)} "
                       "manovre del filtro qui sopra. Il file HTML funziona offline.")
            if st.button(f"Crea report HTML ({len(man_rows)} manovre)", key="ts_report_btn"):
                bar = st.progress(0.0, text="Preparazione…")
                sections = []
                for j, r in enumerate(man_rows):
                    bar.progress(j / len(man_rows), text=f"{r['maneuver']} ({j + 1}/{len(man_rows)})")
                    notes, mm = [], {}
                    for k, lab in (("A", A), ("B", B)):
                        mm[k] = None
                        if r[k] is None:
                            notes.append(f"Manovra assente in {lab}.")
                            continue
                        mm[k], errs_k = load_maneuver(r[k], lab, mat_tags)
                        notes += errs_k
                    fig = None
                    if any(mm.values()):
                        fig, errs = folders.maneuver_figure(mm, panels, st.session_state.get("ts_calc", ""),
                                                            shared_x=shared, panel_height=h_pan, cols=n_cols)
                        notes += [f"Calcoli: {e}" for e in errs]
                    sections.append({"maneuver": r["maneuver"], "cluster": r["subcluster"], "fig": fig,
                                     "notes": notes})
                bar.progress(1.0, text="Scrittura del report…")
                html_doc = timeseries_report(sections, A, B, (st.session_state.get("dir_A", ""),
                                                              st.session_state.get("dir_B", "")),
                                             settings=_ts_describe(_ts_collect()))
                st.session_state["ts_report"] = (html_doc.encode("utf-8"), f"timeseries_{A}_vs_{B}.html",
                                                 len(sections))
                bar.empty()
            if st.session_state.get("ts_report"):
                data_r, fname, n_r = st.session_state["ts_report"]
                st.download_button(f"⬇️ Scarica report ({n_r} manovre, {len(data_r) / 1e6:.1f} MB)", data_r,
                                   file_name=fname, mime="text/html", key="ts_report_dl")

# --------------------------------------------------------------------------------------------
with tab_d:
    st.markdown("**Log**")
    for line in cmp.log:
        st.markdown(f"- {line}")
    st.markdown("**Classificazione delle manovre**")
    st.dataframe(cmp.tests.reset_index(), hide_index=True, width="stretch")
    st.markdown("**Dati appaiati (una riga per manovra × KPI)**")
    st.dataframe(an.with_kpi_names(cmp.paired.rename(columns={"va": A, "vb": B}), cmp), hide_index=True, width="stretch")


# --------------------------------------------------------------------------------------------
def _norm_name(n: str) -> str:
    return "".join("_" if ch in " -." else ch for ch in str(n).strip().lower())


with tab_r:
    st.markdown("Report HTML (funziona offline) con le sezioni scelte qui sotto. Valgono il filtro e l'ordine "
                "dei KPI della barra laterale.")
    st.session_state.setdefault("rep_sections", [s for s in REPORT_SECTIONS if s != "box_group"])
    st.session_state.setdefault("rep_levels", [level])
    r1, r2 = st.columns(2)
    sec = r1.multiselect("Sezioni", list(REPORT_SECTIONS), key="rep_sections", format_func=REPORT_SECTIONS.get)
    rep_levels = r2.multiselect("Raggruppamenti (matrici e box plot ripetuti per ognuno)", list(LEVELS),
                                key="rep_levels", format_func=LEVELS.get, placeholder="scegline almeno uno")
    if "trend_mu" in sec:
        st.caption(f"Trend con l'aderenza: asse x {an.MU_X[TREND_CTX['x']]}, manovre: {TREND_CTX['scope']} "
                   "(si cambiano nel tab 📉 Trend aderenza).")
    tests_p = cmp.tests[cmp.tests.paired]
    all_man = sorted(tests_p.index, key=lambda t: (sort_key(tests_p.loc[t, "subcluster"]), t))
    man_list: list[str] = []
    ts_on = False
    if "maneuvers" in sec:
        st.markdown("**Singole manovre**")
        grp_opts = sorted(tests_p[level].unique(), key=sort_key)
        g1, g2 = st.columns([2, 1])
        rep_groups = g1.multiselect(GL, grp_opts,
                                    key="rep_groups", placeholder="tutti")
        hide_zero = g2.checkbox("Nascondi KPI nulli in entrambi", value=True, key="rep_hide0")
        pool = [m for m in all_man if not rep_groups or tests_p.loc[m, level] in rep_groups]
        st.session_state["rep_mans"] = [m for m in st.session_state.get("rep_mans", []) if m in pool]
        picked = st.multiselect(f"Manovre ({len(pool)} nel filtro)", pool, key="rep_mans",
                                placeholder="tutte quelle del filtro")
        man_list = picked or pool
        # time series: manovre delle cartelle appaiate per nome alle manovre della PerfTable
        if TS_CTX:
            by_name = {r["maneuver"]: r for r in TS_CTX["rows"]}
            by_norm = {_norm_name(n): r for n, r in by_name.items()}
            found = {m: by_name.get(m) or by_norm.get(_norm_name(m)) for m in man_list}
            found = {m: r for m, r in found.items() if r}
            ts_on = st.checkbox(f"Aggiungi le time series di ogni manovra ({len(found)} di {len(man_list)} "
                                "trovate nelle cartelle)", value=bool(found), key="rep_ts", disabled=not found,
                                help="Grafico con le impostazioni e i calcoli correnti del tab Time series.")
            if ts_on:
                st.caption("Grafico: " + TS_CTX["describe"])
        else:
            st.checkbox("Aggiungi le time series di ogni manovra", value=False, key="rep_ts_off", disabled=True)
            st.caption("Per aggiungere le time series: nel tab 📈 Time series scegli «Cartelle delle manovre», "
                       "indica le due cartelle e imposta il grafico.")
    if not sec:
        st.info("Scegli almeno una sezione.")
    elif st.button("Crea report", type="primary", key="rep_btn"):
        bar = st.progress(0.0, text="Preparazione…")
        ts_figs: dict[str, dict] = {}
        if ts_on:
            for j, (m, r) in enumerate(found.items()):
                bar.progress(0.6 * j / len(found), text=f"Time series: {m} ({j + 1}/{len(found)})")
                notes, mm = [], {}
                for k, lab in (("A", A), ("B", B)):
                    mm[k] = None
                    if r[k] is None:
                        notes.append(f"Log della manovra assente in {lab}.")
                        continue
                    mm[k], errs_k = load_maneuver(r[k], lab, TS_CTX["tags"])
                    notes += errs_k
                fig = None
                if any(mm.values()):
                    fig, errs = folders.maneuver_figure(mm, TS_CTX["panels"], TS_CTX["calc"],
                                                        shared_x=TS_CTX["shared"], panel_height=TS_CTX["h"],
                                                        cols=TS_CTX["cols"])
                    notes += [f"Calcoli: {e}" for e in errs]
                ts_figs[m] = {"fig": fig, "notes": notes}
            for m in man_list:
                ts_figs.setdefault(m, {"fig": None, "notes": ["Log della manovra non trovato nelle cartelle."]})
        base = 0.6 if ts_on else 0.0
        settings = (f"Raggruppamenti: {', '.join(LEVELS[x] for x in rep_levels or [level])} · KPI inclusi: "
                    f"{len(cmp.kpis)} di {len(cmp_full.kpis)}, ordine: "
                    f"{ORDER_BASES[st.session_state.get('kpi_ord_base', 'file')]}"
                    + (" con in cima " + ", ".join(cmp.kpis[k].label for k in st.session_state.get('kpi_ord_top', [])
                                                   if k in cmp.kpis) if st.session_state.get('kpi_ord_top') else ""))
        if ts_on:
            settings += " · Time series: " + TS_CTX["describe"]
        html_doc = full_report(cmp, rep_levels or [level], sec, maneuvers=man_list, ts=ts_figs or None,
                               trend=dict(TREND_CTX),
                               hide_zero=st.session_state.get("rep_hide0", True), settings=settings,
                               progress=lambda f, t: bar.progress(min(base + (1 - base) * f, 1.0), text=t))
        st.session_state["rep_html"] = html_doc.encode("utf-8")
        bar.empty()
    if st.session_state.get("rep_html"):
        data_r = st.session_state["rep_html"]
        st.download_button(f"⬇️ Scarica report ({len(data_r) / 1e6:.1f} MB)", data_r,
                           file_name=f"report_{A}_vs_{B}.html", mime="text/html", key="rep_dl")
