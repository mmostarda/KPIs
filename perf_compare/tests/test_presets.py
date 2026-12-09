"""Preset salvati: sopravvivono al riavvio dell'app (nuova sessione AppTest = app rilanciata)."""

import json
from pathlib import Path

import numpy as np
import pytest
import scipy.io as sio
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def env(tmp_path, monkeypatch):
    settings = tmp_path / "impostazioni.json"
    monkeypatch.setenv("PERFCOMPARE_SETTINGS", str(settings))
    from perfcompare import defaults
    monkeypatch.setattr(defaults, "SETTINGS_FILE", str(settings))
    t = np.linspace(0, 2, 201)
    mats = {}
    for k in ("A", "B"):
        mats[k] = tmp_path / f"m_{k}.mat"
        sio.savemat(mats[k], {"time": t, "vx": t, "ay": np.sin(t), "yaw": np.cos(t)})
    return settings, mats


def _start(mats=None):
    at = AppTest.from_file(APP, default_timeout=90).run()
    if mats:
        at.radio(key="ts_src").set_value("file").run()
        at.text_input(key="mat_A").set_value(str(mats["A"])).run()
        at.text_input(key="mat_B").set_value(str(mats["B"])).run()
    assert not at.exception
    return at


def _button(at, key):
    return next(b for b in at.button if b.key == key)


def test_kpi_filter_preset_survives_restart(env):
    settings, _ = env
    at = _start()
    at.multiselect(key="kpi_sel").set_value(["D", "I", "O"]).run()
    at.text_input(key="pname_kpi_filter").set_value("Laterali").run()
    _button(at, "psave_kpi_filter").click().run()
    assert json.loads(settings.read_text())["kpi_filter"]["startup"] == "Laterali"
    at2 = _start()                                                  # "rilancio" dell'app
    assert at2.multiselect(key="kpi_sel").value == ["D", "I", "O"]


def test_kpi_preset_saves_order(env):
    settings, _ = env
    at = _start()
    at.multiselect(key="kpi_sel").set_value(["D", "I", "O", "M"]).run()
    at.radio(key="kpi_ord_base").set_value("nome").run()
    at.multiselect(key="kpi_ord_top").set_value(["O", "D"]).run()
    at.text_input(key="pname_kpi_filter").set_value("Ordinati").run()
    _button(at, "psave_kpi_filter").click().run()
    saved = json.loads(settings.read_text())["kpi_filter"]["presets"]["Ordinati"]
    assert saved["ordine"] == {"base": "nome", "top": ["O", "D"]}
    at.radio(key="kpi_ord_base").set_value("file").run()               # cambio l'ordine…
    at.multiselect(key="kpi_ord_top").set_value([]).run()
    _button(at, "pload_kpi_filter").click().run()                      # …e il preset lo ripristina
    assert at.radio(key="kpi_ord_base").value == "nome"
    assert at.multiselect(key="kpi_ord_top").value == ["O", "D"]
    at2 = _start()                                                     # anche al riavvio
    assert at2.multiselect(key="kpi_ord_top").value == ["O", "D"]
    at2.checkbox(key="kpi_save_order").uncheck().run()                 # preset senza ordine
    at2.text_input(key="pname_kpi_filter").set_value("Senza ordine").run()
    _button(at2, "psave_kpi_filter").click().run()
    assert "ordine" not in json.loads(settings.read_text())["kpi_filter"]["presets"]["Senza ordine"]


def test_time_series_preset_survives_restart(env):
    settings, mats = env
    at = _start(mats)
    at.number_input(key="ts_cols").set_value(2).run()
    at.multiselect(key="ts_vars_1").set_value(["ay", "yaw"]).run()
    at.radio(key="ts_show_2").set_value("B").run()
    at.text_area(key="ts_calc").set_value("stdAx = std(ay, 0.5, 1.5)\nJerk = derivative(ay)").run()
    at.multiselect(key="ts_vars_0").set_value(["ay", "stdAx"]).run()
    at.text_input(key="pname_time_series").set_value("Dinamica").run()
    _button(at, "psave_time_series").click().run()
    saved = json.loads(settings.read_text())["time_series"]["presets"]["Dinamica"]
    assert saved["cols"] == 2 and saved["panels"][1]["vars"] == ["ay", "yaw"]

    at2 = _start(mats)
    assert at2.number_input(key="ts_cols").value == 2
    assert at2.multiselect(key="ts_vars_1").value == ["ay", "yaw"]
    assert at2.radio(key="ts_show_2").value == "B"
    assert at2.text_area(key="ts_calc").value.startswith("stdAx = std(ay")
    assert at2.multiselect(key="ts_vars_0").value == ["ay", "stdAx"]      # il segnale calcolato resta nel subplot

    # "Avvio senza preset": al rilancio si torna ai valori di default
    _button(at2, "pnostart_time_series").click().run()
    at3 = _start(mats)
    assert at3.number_input(key="ts_cols").value == 1
