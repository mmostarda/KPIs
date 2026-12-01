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
    assert m.skipped == {"k": "scalare", "short": "lunghezza 4 ≠ time 501"}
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
