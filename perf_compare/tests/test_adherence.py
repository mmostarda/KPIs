"""Aderenze dal nome del test, Jump positive/negative, raggruppamenti, ordine KPI e trend con µ."""

from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from perfcompare import analysis as an
from perfcompare import plots
from perfcompare.clusters import LEVELS, adherence, classify_index, mu_label, sort_key
from perfcompare.loader import read_perftable

APP = str(Path(__file__).resolve().parent.parent / "app.py")
DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.mark.parametrize("name, mu", [
    ("MeshR0_JpMu02to04_V100kph", (0.2, 0.4)),
    ("MeshR0_JpMu1to01_V100kph", (1.0, 0.1)),
    ("DLCFlatR0_UnMu1to1_V100kph", (1.0, 1.0)),
    ("MeshR0_UnMu08to08_V50kph", (0.8, 0.8)),
    ("X_Mu04_V50kph", (0.4, 0.4)),
    ("SWDFlatR90_500_S0to0deg", None),
])
def test_adherence(name, mu):
    assert adherence(name) == mu


def test_groups_and_sort():
    t = classify_index(["MeshR0_JpMu02to04_V100kph", "MeshR0_JpMu04to02_V100kph", "SWDFlatR90_500_S0to0deg"])
    assert list(t.subcluster) == ["Longitudinale (MeshR0) · Jump positive", "Longitudinale (MeshR0) · Jump negative",
                                  "Sine With Dwell"]
    assert list(t.aderenza) == ["µ 0.2 → 0.4", "µ 0.4 → 0.2", "µ n.d."]
    assert t.manovra.tolist() == t.index.tolist() and np.isnan(t.mu1.iloc[2])
    assert sorted(["µ 1", "µ 0.4 → 1", "µ 0.1", "µ n.d."], key=sort_key) == ["µ 0.1", "µ 0.4 → 1", "µ 1", "µ n.d."]
    assert mu_label((1.0, 1.0)) == "µ 1"


@pytest.fixture(scope="module")
def cmp():
    return an.build_comparison(read_perftable(DATA / "Res_PerfTable_NN.xlsx"),
                               read_perftable(DATA / "Res_PerfTable_SS.xlsx"))


def test_levels_work_everywhere(cmp):
    for lv in LEVELS:
        st = an.kpi_stats(cmp, lv)
        assert set(st.group) <= set(cmp.tests[lv])
        plots.delta_heatmap(cmp, lv, stats=st)
        plots.delta_heatmap_runs(cmp, lv, stats=st)
        an.text_summary(cmp, lv)


def test_order_kpis(cmp):
    k = list(cmp.kpis)
    c2 = an.order_kpis(cmp, [k[3], k[1]])
    assert list(c2.kpis)[:3] == [k[3], k[1], k[0]] and len(c2.kpis) == len(k)
    assert an.order_kpis(cmp, []) is cmp
    fig = plots.delta_heatmap(c2, "cluster")
    assert fig.data[0].x[0].startswith(c2.kpis[k[3]].label)


def test_trend(cmp):
    tt = an.trend_table(cmp, "mu2")
    assert {"rho_A", "rho_B", "rho_delta"} <= set(tt.columns)
    assert tt.dropna(subset=["trend"]).trend.between(0, 1).all()
    # KPI che cresce con µ per costruzione
    d = an.mu_values(cmp, "dmu")
    assert set(d.x.round(2)) >= {0.0, 0.3, -0.9}
    fig = plots.kpi_vs_mu(cmp, tt.kpi.iloc[0], "mu2")
    assert len(fig.data) == 4
    plots.trend_bars(cmp, tt)


def test_app_levels_order_trend(tmp_path, monkeypatch):
    settings = tmp_path / "impostazioni.json"
    monkeypatch.setenv("PERFCOMPARE_SETTINGS", str(settings))
    from perfcompare import defaults
    monkeypatch.setattr(defaults, "SETTINGS_FILE", str(settings))
    at = AppTest.from_file(APP, default_timeout=180).run()
    for lv in LEVELS:
        at.radio(key="level").set_value(lv).run()
        assert not at.exception, lv
    at.multiselect(key="kpi_ord_top").set_value(["M", "E"]).run()
    at.multiselect(key="tr_groups").set_value(["Longitudinale (MeshR0) · Uniform"]).run()
    at.multiselect(key="rep_sections").set_value(["heat_group", "trend_mu", "maneuvers"]).run()
    at.multiselect(key="rep_levels").set_value(["aderenza", "cluster"]).run()
    next(b for b in at.button if b.key == "rep_btn").click().run()
    assert not at.exception
    html = at.session_state["rep_html"].decode()
    assert "id='lv-aderenza'" in html and "id='trend_mu'" in html and "Uniform" in html
    import json
    assert json.loads(settings.read_text())["last"]["kpi_order"]["top"] == ["M", "E"]
