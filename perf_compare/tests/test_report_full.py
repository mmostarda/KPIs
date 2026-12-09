"""Report completo dal tab 📄 Report: matrici, box plot, matrice KPI e time series per manovra."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from perfcompare import analysis as an
from perfcompare.loader import read_perftable
from perfcompare.report import REPORT_SECTIONS, full_report, maneuver_matrix_html
from tests.test_folders import _tree

APP = str(Path(__file__).resolve().parent.parent / "app.py")
DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture(scope="module")
def cmp():
    return an.build_comparison(read_perftable(DATA / "Res_PerfTable_NN.xlsx"),
                               read_perftable(DATA / "Res_PerfTable_SS.xlsx"))


def test_maneuver_table(cmp):
    test = cmp.tests[cmp.tests.paired].index[0]
    t = an.maneuver_kpi_table(cmp, test)
    assert len(t) and not ((t.va == 0) & (t.vb == 0)).any()
    assert list(t.kpi) == [k for k in cmp.kpis if k in set(t.kpi)]               # ordine del mapping
    assert len(an.maneuver_kpi_table(cmp, test, hide_zero=False)) >= len(t)
    html = maneuver_matrix_html(cmp, test)
    assert html.count("<tr>") == len(t) + 1


def test_full_report_sections(cmp):
    mans = list(cmp.tests[cmp.tests.paired].index[:2])
    calls = []
    html = full_report(cmp, ["cluster", "aderenza", "manovra"], list(REPORT_SECTIONS), maneuvers=mans,
                       ts={mans[0]: {"fig": None, "notes": ["nota di prova"]}},
                       progress=lambda f, t: calls.append(f))
    assert all(f"id='lv-{lv}'" in html for lv in ("cluster", "aderenza", "manovra"))
    assert "id='trend_mu'" in html and "id='maneuvers'" in html
    assert html.count("<section class='man'") == 2 and "nota di prova" in html
    assert html.count("plotly.js v") <= 2 and calls[-1] == 1.0
    only = full_report(cmp, "cluster", ["maneuvers"], maneuvers=mans[:1])
    assert "id='lv-cluster'" not in only and only.count("<section class='man'") == 1


def test_app_report_with_timeseries(tmp_path, monkeypatch, cmp):
    settings = tmp_path / "impostazioni.json"
    monkeypatch.setenv("PERFCOMPARE_SETTINGS", str(settings))
    from perfcompare import defaults
    monkeypatch.setattr(defaults, "SETTINGS_FILE", str(settings))
    mans = sorted(cmp.tests[cmp.tests.paired].index)[:2]
    da, db = _tree(tmp_path / "NN", mans), _tree(tmp_path / "SS", mans, gain=2.0)
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert at.checkbox(key="rep_ts_off").disabled                            # senza cartelle: niente time series
    at.text_input(key="dir_A").set_value(str(da)).run()
    at.text_input(key="dir_B").set_value(str(db)).run()
    at.multiselect(key="rep_mans").set_value(mans).run()
    assert not at.exception and at.checkbox(key="rep_ts").value
    next(b for b in at.button if b.key == "rep_btn").click().run()
    assert not at.exception
    html = at.session_state["rep_html"].decode()
    assert html.count("<section class='man'") == 2 and all(m in html for m in mans)
    assert html.count("class=\"plotly-graph-div\"") >= 2 + 2                  # matrici + time series


def test_report_follows_kpi_order(cmp):
    first = list(cmp.kpis)[-1]
    c2 = an.order_kpis(cmp, [first])
    test = c2.tests[c2.tests.paired].index[0]
    assert an.maneuver_kpi_table(c2, test, hide_zero=False).kpi.iloc[0] == first
    html = full_report(c2, "cluster", ["box_kpi"])
    assert html.index(f">{c2.kpis[first].label}</option>") < html.index(f">{c2.kpis[list(cmp.kpis)[0]].label}</option>")
