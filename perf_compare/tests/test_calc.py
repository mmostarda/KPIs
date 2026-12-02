import numpy as np
import pytest

from perfcompare import calc
from perfcompare.matfiles import MatSignals

T = np.linspace(0, 100, 10001)


def _m():
    return MatSignals("NN", "x", T, {"Ax": np.sin(T) + 0.01 * T, "wheelspeed[1]": np.cos(T)})


def _run(text):
    return calc.evaluate(calc.parse(text), _m())


def test_statistics_with_time_range():
    r = _run("stdAx = std(Ax, 10, 50)\nm = mean(Ax)\nr = rms(Ax, 0, 100)\np = p2p(Ax, 10, 20)")
    ax, sel = _m().signals["Ax"], (T >= 10) & (T <= 50)
    assert r.stats["stdAx"] == pytest.approx(np.std(ax[sel], ddof=1))     # come std di MATLAB
    assert r.stats["m"] == pytest.approx(ax.mean())
    assert r.stats["r"] == pytest.approx(np.sqrt(np.mean(ax ** 2)))
    assert np.all(r.signals["stdAx"] == r.stats["stdAx"])                  # plottabile come costante
    assert not r.errors


def test_new_signals_and_chaining():
    r = _run("JerkAx = derivative(Ax)\nJ2 = JerkAx * 2\nw = wheelspeed_1 + 1\nI = integral(Ax)\n"
             "F = derivative(lowpass(Ax, 5))\nmm = movmean(Ax, 1)\nx = Ax - mean(Ax, 10, 50)")
    assert not r.errors and not r.stats
    assert np.allclose(r.signals["JerkAx"][50:-50], (np.cos(T) + 0.01)[50:-50], atol=1e-3)
    assert np.allclose(r.signals["J2"], 2 * r.signals["JerkAx"])
    assert np.allclose(r.signals["w"], np.cos(T) + 1)
    assert r.signals["I"][-1] == pytest.approx(1 - np.cos(100) + 0.005 * 100 ** 2, rel=1e-3)


@pytest.mark.parametrize("line, msg", [
    ("a = foo(Ax)", "sconosciuta"),
    ("a = Ax.__class__", "non ammesso"),
    ("a = __import__('os')", "sconosciuta"),
    ("a = std(Ax, 50, 10)", "minore"),
    ("a = rms(Ax, 200, 300)", "nessun campione"),
    ("a = Bx + 1", "sconosciuto"),
    ("a b = 1", "nome non valido"),
    ("std = Ax", "riservato"),
    ("a = lowpass(Ax, 1e6)", "fc"),
    ("solo testo", "manca '='"),
])
def test_errors_are_reported_per_line(line, msg):
    r = _run("ok = Ax * 2\n" + line)
    assert "ok" in r.signals and msg in r.errors[2]
