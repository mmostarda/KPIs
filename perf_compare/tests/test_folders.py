"""Cartelle delle manovre: file *_Sensify.mat in una sottocartella per manovra, confronto manovra per manovra."""

import json
from pathlib import Path

import numpy as np
import pytest
import scipy.io as sio
from streamlit.testing.v1 import AppTest

from perfcompare import folders
from perfcompare.report import timeseries_report

APP = str(Path(__file__).resolve().parent.parent / "app.py")
MANS = ["MeshR0_JpMu1to02_V100kph", "MeshR0_SpMu1to02_V100kph", "MeshR100_UnMu1to1_V100kph"]


def _tree(root: Path, mans, gain=1.0, extra=None):
    t = np.linspace(0, 2, 201)
    for m in mans:
        d = root / m
        d.mkdir(parents=True)
        sio.savemat(d / f"{m}.mat", {"time": t, "big": t, "Ax": 3 * t})            # file principale
        sio.savemat(d / f"{m}_Sensify.mat", {
            "Ax": {"time": t, "signals": {"values": gain * np.sin(t)}},
            "vx": {"time": t[::2], "signals": {"values": gain * t[::2]}},
            **({extra: {"time": t, "signals": {"values": t}}} if extra and m == mans[0] else {})})
        (d / f"{m}.rep").write_text("x")
    return root


def test_scan_and_pair(tmp_path):
    a = folders.scan(_tree(tmp_path / "NN", MANS))
    b = folders.scan(_tree(tmp_path / "SS", MANS[:2] + ["CRC_R100"]))
    assert sorted(a.files) == sorted(MANS) and a.tags == ["principale", "Sensify"]
    assert a.files[MANS[0]]["Sensify"].name == f"{MANS[0]}_Sensify.mat"
    rows = folders.pair(a, b)
    assert [r["maneuver"] for r in rows] == ["CRC_R100", *MANS]                 # ordine per cluster
    r = {x["maneuver"]: x for x in rows}
    assert r["MeshR100_UnMu1to1_V100kph"]["B"] is None and r["CRC_R100"]["A"] is None
    assert r["MeshR0_JpMu1to02_V100kph"]["subcluster"] == "Longitudinale (MeshR0) · Jump negative"


def test_scan_missing(tmp_path):
    assert folders.scan(tmp_path / "nope").warnings
    (tmp_path / "empty").mkdir()
    assert not folders.scan(tmp_path / "empty").files


def test_report(tmp_path):
    from perfcompare.matfiles import read_mat
    a = folders.scan(_tree(tmp_path / "NN", MANS))
    sections = []
    for m, files in a.files.items():
        fig, errs = folders.maneuver_figure({"A": read_mat(files["Sensify"], "NN"), "B": None},
                                            [{"vars": ["Ax", "j"], "show": "both"}], "j = derivative(Ax)")
        assert not errs and len(fig.data) == 2
        sections.append({"maneuver": m, "cluster": "c", "fig": fig, "notes": []})
    html = timeseries_report(sections, "NN", "SS", ("a", "b"))
    assert html.count("plotly.js v") <= 2 and all(m in html for m in MANS)


@pytest.fixture
def env(tmp_path, monkeypatch):
    settings = tmp_path / "impostazioni.json"
    monkeypatch.setenv("PERFCOMPARE_SETTINGS", str(settings))
    from perfcompare import defaults
    monkeypatch.setattr(defaults, "SETTINGS_FILE", str(settings))
    da = _tree(tmp_path / "BL_NN", MANS, extra="onlyfirst")
    db = _tree(tmp_path / "BL_SS", MANS[:2], gain=2.0)
    return settings, da, db


def test_app_folders(env):
    settings, da, db = env
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert at.radio(key="ts_src").value == "dir"
    at.text_input(key="dir_A").set_value(str(da)).run()
    at.text_input(key="dir_B").set_value(str(db)).run()
    assert not at.exception and not at.error
    assert at.multiselect(key="ts_tags").value == ["principale", "Sensify"]
    man = at.selectbox(key="ts_man")
    assert man.options == MANS[:2]                                       # solo quelle in entrambe
    opts0 = at.multiselect(key="ts_vars_0").options
    assert {"Ax", "Sensify.Ax", "big", "vx"} <= set(opts0)                      # segnali di entrambi i file
    assert any(o.startswith("onlyfirst") for o in opts0)                        # mostrato "(solo NN)"
    at.multiselect(key="ts_vars_0").set_value(["onlyfirst", "Ax"]).run()
    next(b for b in at.button if b.key == "ts_next").click().run()       # manovra successiva
    assert at.selectbox(key="ts_man").value == MANS[1]
    assert at.multiselect(key="ts_vars_0").value == ["Ax"]               # onlyfirst assente qui
    next(b for b in at.button if b.key == "ts_prev").click().run()
    assert at.multiselect(key="ts_vars_0").value == ["onlyfirst", "Ax"]  # e torna nella manovra che lo ha
    at.checkbox(key="ts_mboth").uncheck().run()
    assert len(at.selectbox(key="ts_man").options) == 3
    next(b for b in at.button if b.key == "ts_report_btn").click().run()
    assert not at.exception and at.session_state["ts_report"][2] == 3
    last = json.loads(settings.read_text())["last"]
    assert last["dir_A"] == str(da) and last["dir_B"] == str(db)
    at2 = AppTest.from_file(APP, default_timeout=120).run()              # rilancio: cartelle ricordate
    assert at2.text_input(key="dir_A").value == str(da)


def test_merge_names_and_times(tmp_path):
    from perfcompare.matfiles import merge, read_mat
    files = \
        folders.scan(_tree(tmp_path / "NN", MANS[:1])).files[MANS[0]]
    m = merge([(t, read_mat(p, "NN")) for t, p in files.items()], "NN")
    assert set(m.signals) == {"big", "Ax", "Sensify.Ax", "vx"}
    assert m.origin["Sensify.Ax"] == "Sensify" and m.origin["big"] == "principale"
    assert len(m.t_of("vx")) == 101 and "Ax" not in m.times and "Sensify.Ax" not in m.times
    np.testing.assert_allclose(m.signals["Ax"], 3 * np.linspace(0, 2, 201))
