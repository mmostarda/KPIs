import h5py
import numpy as np
import pytest
import scipy.io as sio

from perfcompare.matfiles import MatError, read_mat
from perfcompare.plots import timeseries

T = np.linspace(0, 5, 501)


def _v5(path, **extra):
    sio.savemat(path, {"time": T.reshape(-1, 1), "vx": T * 2, "acc": np.c_[T, -T], "k": 3.0,
                       "short": np.arange(4), **extra})
    return path


def _v73(path):
    with h5py.File(path, "w", userblock_size=512) as f:           # come MATLAB: header testuale + HDF5
        f.create_dataset("time", data=T.reshape(1, -1))
        f.create_dataset("ay", data=np.sin(T).reshape(1, -1))
        f.create_group("st")
    with open(path, "r+b") as fh:
        fh.write(b"MATLAB 7.3 MAT-file, Platform: x".ljust(116, b" "))
    return path


def test_v5(tmp_path):
    m = read_mat(_v5(tmp_path / "a.mat"), name="NN")
    assert list(m.signals) == ["acc[1]", "acc[2]", "vx"]           # matrice N×2 -> 2 segnali
    assert m.skipped == {"k": "scalare", "short": "lunghezza 4 ≠ tempo 501"}
    assert m.duration == pytest.approx(5)


def test_v73(tmp_path):
    m = read_mat(_v73(tmp_path / "b.mat"))
    assert list(m.signals) == ["ay"] and len(m.time) == 501 and "st" in m.skipped


def test_missing_time(tmp_path):
    sio.savemat(tmp_path / "c.mat", {"t": T, "vx": T})
    with pytest.raises(MatError, match="time"):
        read_mat(tmp_path / "c.mat")


def test_timeseries_panels(tmp_path):
    a = read_mat(_v5(tmp_path / "a.mat"), name="NN")
    b = read_mat(_v5(tmp_path / "b.mat", extra_b=T), name="SS")
    fig = timeseries({"A": a, "B": b}, [{"vars": ["vx"], "show": "both"},
                                        {"vars": ["vx", "extra_b"], "show": "B"},
                                        {"vars": ["acc[1]"], "show": "A"}])
    names = [(t.name, t.yaxis) for t in fig.data]
    assert names == [("NN", "y"), ("SS", "y"), ("vx · SS", "y2"), ("extra_b · SS", "y2"), ("NN", "y3")]
    assert fig.data[3].line.dash == "dash"                         # più segnali: B tratteggiato


def test_timeseries_grid_has_time_axis_everywhere(tmp_path):
    a = read_mat(_v5(tmp_path / "a.mat"), name="NN")
    panels = [{"vars": ["vx"], "show": "both"}] * 4
    fig = timeseries({"A": a, "B": None}, panels, cols=2)
    xs = [fig.layout[f"xaxis{s}"] for s in ("", "2", "3", "4")]
    assert all(x.showticklabels and x.title.text == "time" for x in xs)
    assert xs[1].domain[0] > 0.5 and xs[2].domain[0] < 0.5          # 2 colonne: 2° a destra, 3° a sinistra
    assert all(x.matches == "x" for x in xs)


# ---------------- file eterogenei: array + struct con tempo proprio ----------------

T2 = np.linspace(0, 5, 51)          # struct a 10 Hz (il file principale è a 100 Hz)


def _mixed_v5(path):
    sio.savemat(path, {
        "time": T.reshape(-1, 1), "vx": T * 2,
        # Simulink "Structure with time": un segnale
        "Ax": {"time": T2.reshape(-1, 1), "signals": {"values": np.sin(T2).reshape(-1, 1), "dimensions": 1,
                                                      "label": "Ax"}, "blockName": "model/Ax"},
        # Simulink con più segnali (struct array) e label
        "Wheel": {"time": T2, "signals": np.array([({"values": T2, "label": "FL"}), ({"values": -T2, "label": "FR"})],
                                                  dtype=object)},
        # struct time + values, stesso tempo del file
        "Yaw": {"time": T, "values": np.c_[T, 2 * T]},
        # struct di array senza tempo proprio: usa `time`
        "veh": {"ay": np.cos(T), "name": "car"},
    })
    return path


def test_mixed_v5(tmp_path):
    m = read_mat(_mixed_v5(tmp_path / "m.mat"), name="NN")
    assert set(m.signals) == {"vx", "Ax", "Wheel.FL", "Wheel.FR", "Yaw[1]", "Yaw[2]", "veh.ay"}
    assert len(m.time) == 501
    assert len(m.t_of("Ax")) == 51 and m.t_of("Ax") is m.t_of("Wheel.FL")       # tempi uguali condivisi
    assert "Yaw[1]" not in m.times and "veh.ay" not in m.times                  # sul tempo principale
    assert m.skipped == {"veh.name": "testo"}
    np.testing.assert_allclose(m.signals["Wheel.FR"], -T2)
    assert m.n_time_bases == 2


def test_only_structs_no_global_time(tmp_path):
    sio.savemat(tmp_path / "s.mat", {
        "Ax": {"time": T, "signals": {"values": T}},
        "Ay": {"time": T, "signals": {"values": -T}},
        "Fz": {"time": T2, "signals": {"values": T2}},
    })
    m = read_mat(tmp_path / "s.mat")
    assert len(m.time) == 501 and set(m.times) == {"Fz"}                       # principale: il più usato


def test_struct_without_any_time(tmp_path):
    sio.savemat(tmp_path / "n.mat", {"veh": {"ax": T}})
    with pytest.raises(MatError, match="time"):
        read_mat(tmp_path / "n.mat")


def test_mixed_v73(tmp_path):
    p = tmp_path / "m73.mat"
    with h5py.File(p, "w", userblock_size=512) as f:
        f.create_dataset("time", data=T.reshape(1, -1))
        g = f.create_group("Ax")
        g.attrs["MATLAB_class"] = np.bytes_("struct")
        g.create_dataset("time", data=T2.reshape(1, -1))
        s = g.create_group("signals")
        s.attrs["MATLAB_class"] = np.bytes_("struct")
        s.create_dataset("values", data=np.sin(T2).reshape(1, -1))
        lab = s.create_dataset("label", data=np.array([[ord(c)] for c in "Ax"], dtype=np.uint16))
        lab.attrs["MATLAB_class"] = np.bytes_("char")
        # struct array di segnali: campi = riferimenti
        w = f.create_group("Wheel")
        w.attrs["MATLAB_class"] = np.bytes_("struct")
        w.create_dataset("time", data=T2.reshape(1, -1))
        refs = f.create_group("#refs#")
        r1 = refs.create_dataset("a", data=T2.reshape(1, -1))
        r2 = refs.create_dataset("b", data=(-T2).reshape(1, -1))
        sg = w.create_group("signals")
        sg.attrs["MATLAB_class"] = np.bytes_("struct")
        sg.create_dataset("values", data=np.array([[r1.ref], [r2.ref]], dtype=h5py.ref_dtype))
    with open(p, "r+b") as fh:
        fh.write(b"MATLAB 7.3 MAT-file, Platform: x".ljust(116, b" "))
    m = read_mat(p)
    assert set(m.signals) == {"Ax", "Wheel(1)", "Wheel(2)"}
    assert len(m.t_of("Ax")) == 51
    np.testing.assert_allclose(m.signals["Wheel(2)"], -T2)


def test_calc_and_plot_mixed_times(tmp_path):
    from perfcompare import calc
    m = read_mat(_mixed_v5(tmp_path / "m.mat"), name="NN")
    r = calc.evaluate(calc.parse("j = derivative(Ax)\nmix = vx + Ax\nmix2 = Ax + vx\ns = max(Ax)"), m)
    assert not r.errors
    assert len(r.signals["j"]) == 51 and len(r.times["j"]) == 51               # tempo di Ax
    assert len(r.signals["mix"]) == 501 and "mix" not in r.times and 2 in r.notes   # Ax interpolato su time
    assert len(r.signals["mix2"]) == 51 and 3 in r.notes
    assert r.stats["s"] == pytest.approx(np.sin(T2).max())
    d = calc.with_derived(m, r)
    fig = timeseries({"A": d, "B": None}, [{"vars": ["Ax", "vx"], "show": "A"}, {"vars": ["j"], "show": "A"}])
    assert [len(t.x) for t in fig.data] == [51, 501, 51]


# ---------------- oggetti MATLAB timeseries (decodificati con mat-io) ----------------

class _FakeOpaque:
    def __init__(self, classname, properties):
        self.classname, self.properties = classname, properties


def test_timeseries_with_matio(monkeypatch, tmp_path):
    import sys
    import types

    from perfcompare import matfiles
    t = np.linspace(0, 1, 11)
    ts_explicit = _FakeOpaque("timeseries", {"Data_": np.sin(t).reshape(-1, 1), "Time_": t.reshape(-1, 1),
                                            "Name": np.array(["Ax"])})
    info = _FakeOpaque("tsdata.timemetadata", {"Start": np.array([[0.5]]), "Increment": np.array([[0.1]]),
                                               "Length": np.array([[6]])})
    ts_uniform = _FakeOpaque("timeseries", {"Data": np.c_[np.arange(6.0), -np.arange(6.0)],
                                           "Time": np.zeros((0, 0)), "TimeInfo": info})
    rec = np.zeros((1, 1), dtype=[("Values", object), ("Name", object)])   # struct alla scipy con timeseries
    rec[0, 0]["Values"] = ts_explicit
    rec[0, 0]["Name"] = np.array(["sig"])
    fake = types.ModuleType("matio")
    fake.load_from_mat = lambda path: {"Ax": ts_explicit, "Wheel": ts_uniform, "logs": rec,
                                       "other": _FakeOpaque("myclass", {})}
    monkeypatch.setitem(sys.modules, "matio", fake)
    # il lettore scipy segnala un oggetto: si rilegge con mat-io
    monkeypatch.setattr(matfiles, "_load_v5", lambda data: {"Ax": matfiles._Opaque(matfiles.OPAQUE_REASON)})
    p = tmp_path / "ts.mat"
    p.write_bytes(b"x" * 200)
    m = read_mat(p, "NN")
    assert set(m.signals) == {"Ax", "Wheel[1]", "Wheel[2]", "logs.Values"}
    np.testing.assert_allclose(m.t_of("Wheel[1]"), [0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    np.testing.assert_allclose(m.signals["Wheel[2]"], -np.arange(6.0))
    assert len(m.t_of("Ax")) == 11 and "other" in m.skipped


def test_timeseries_without_matio(monkeypatch, tmp_path):
    import sys

    from perfcompare import matfiles
    monkeypatch.setitem(sys.modules, "matio", None)                 # import matio -> ImportError
    monkeypatch.setattr(matfiles, "_load_v5", lambda data: {
        "time": T, "vx": T, "ts": matfiles._Opaque(matfiles.OPAQUE_REASON)})
    p = tmp_path / "ts.mat"
    p.write_bytes(b"x" * 200)
    m = read_mat(p)
    assert list(m.signals) == ["vx"] and "mat-io" in m.skipped["ts"]

