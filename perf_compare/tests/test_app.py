"""La GUI parte e il pulsante 'Sfoglia…' aggiorna il percorso senza errori (finta finestra di scelta)."""

import sys
import types
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")
TEMPLATE = Path(__file__).resolve().parent.parent / "mapping_KPI_template.xlsx"


def _fake_tk(monkeypatch, chosen: Path):
    tk = types.ModuleType("tkinter")
    fd = types.ModuleType("tkinter.filedialog")

    class Tk:
        def withdraw(self): ...
        def attributes(self, *a): ...
        def destroy(self): ...

    tk.Tk = Tk
    fd.askopenfilename = lambda **k: str(chosen)
    tk.filedialog = fd
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.filedialog", fd)


def test_browse_mapping(tmp_path, monkeypatch):
    m = pd.read_excel(TEMPLATE, dtype=str)
    m["KPI"] = ["Nome " + c for c in m.Colonna]
    mp = tmp_path / "mapping.xlsx"
    m.to_excel(mp, index=False)
    _fake_tk(monkeypatch, mp)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    at.button(key="b_mapping").click().run()
    assert not at.exception
    assert at.text_input(key="mapping").value == str(mp)
    assert any("Nome D" in x.value for x in at.markdown)
