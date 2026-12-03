"""Segnali calcolati e valori statistici sulle time series (scheda Time series → Calcoli).

Una definizione per riga, valutata separatamente su ciascun file (.mat A e B):

    stdAx  = std(Ax, 10, 50)           # deviazione standard di Ax tra t = 10 e t = 50
    JerkAx = derivative(Ax)            # nuovo segnale: derivata nel tempo
    Axg    = Ax / 9.81                 # aritmetica: + - * / ** e parentesi
    # le righe che iniziano con # sono commenti

- Un risultato numero (statistica) diventa un segnale costante, plottabile come gli altri.
- Una riga può usare i nomi definiti nelle righe precedenti.
- I segnali con caratteri non validi nel nome si scrivono con "_" al posto dei caratteri speciali:
  wheelspeed[1] -> wheelspeed_1.
- Sicurezza: sono ammessi solo numeri, nomi di segnali, operazioni aritmetiche e le funzioni elencate
  in FUNCTIONS (nessun codice Python arbitrario).
"""

from __future__ import annotations

import ast
import keyword
import re
from dataclasses import dataclass, field

import numpy as np

from .matfiles import MatSignals

NAME_RE = re.compile(r"^[A-Za-z_]\w*$")


class CalcError(Exception):
    pass


def ident(name: str) -> str:
    """Nome usabile nelle espressioni: wheelspeed[1] -> wheelspeed_1."""
    s = re.sub(r"\W+", "_", name).strip("_") or "x"
    return "_" + s if s[0].isdigit() else s


# --------------------------------------------------------------------------------------------
# Funzioni disponibili
# --------------------------------------------------------------------------------------------

def _arr(x, fname):
    if not isinstance(x, np.ndarray):
        raise CalcError(f"{fname}: il primo argomento deve essere un segnale")
    return x


def _num(x, fname, what):
    if isinstance(x, np.ndarray):
        raise CalcError(f"{fname}: {what} deve essere un numero")
    return float(x)


def _window(t, x, fname, t1=None, t2=None):
    x = _arr(x, fname)
    if t1 is None and t2 is None:
        sel = np.ones(len(t), bool)
    else:
        if t1 is None or t2 is None:
            raise CalcError(f"{fname}: indica entrambi gli estremi del tempo (t1, t2)")
        a, b = _num(t1, fname, "t1"), _num(t2, fname, "t2")
        if a >= b:
            raise CalcError(f"{fname}: t1 ({a:g}) deve essere minore di t2 ({b:g})")
        sel = (t >= a) & (t <= b)
        if not sel.any():
            raise CalcError(f"{fname}: nessun campione tra t = {a:g} e {b:g} "
                            f"(il file va da {t[0]:g} a {t[-1]:g})")
    v = x[sel]
    v = v[np.isfinite(v)]
    if not len(v):
        raise CalcError(f"{fname}: nessun valore valido nell'intervallo")
    return v


def _mean(t, x, t1=None, t2=None):
    return float(np.mean(_window(t, x, "mean", t1, t2)))


def _std(t, x, t1=None, t2=None):
    v = _window(t, x, "std", t1, t2)
    return float(np.std(v, ddof=1)) if len(v) > 1 else 0.0      # come std di MATLAB (N-1)


def _rms(t, x, t1=None, t2=None):
    return float(np.sqrt(np.mean(_window(t, x, "rms", t1, t2) ** 2)))


def _min(t, x, t1=None, t2=None):
    return float(np.min(_window(t, x, "min", t1, t2)))


def _max(t, x, t1=None, t2=None):
    return float(np.max(_window(t, x, "max", t1, t2)))


def _p2p(t, x, t1=None, t2=None):
    v = _window(t, x, "p2p", t1, t2)
    return float(v.max() - v.min())


def _derivative(t, x):
    x = _arr(x, "derivative")
    if len(x) < 2:
        raise CalcError("derivative: servono almeno 2 campioni")
    return np.gradient(x, t)


def _integral(t, x):
    x = _arr(x, "integral")
    return np.concatenate([[0.0], np.cumsum((x[1:] + x[:-1]) / 2 * np.diff(t))])


def _fs(t, fname):
    dt = np.median(np.diff(t))
    if not dt > 0:
        raise CalcError(f"{fname}: il tempo deve essere crescente")
    return 1.0 / dt


def _lowpass(t, x, fc, order=2):
    x = _arr(x, "lowpass")
    fc, order = _num(fc, "lowpass", "fc"), int(_num(order, "lowpass", "order"))
    fs = _fs(t, "lowpass")
    if not 0 < fc < fs / 2:
        raise CalcError(f"lowpass: fc deve essere tra 0 e {fs / 2:g} Hz (metà della frequenza di campionamento)")
    from scipy.signal import butter, filtfilt
    b, a = butter(order, fc / (fs / 2))
    if len(x) <= 3 * max(len(a), len(b)):
        raise CalcError("lowpass: segnale troppo corto per il filtro")
    return filtfilt(b, a, x)


def _movmean(t, x, window):
    x = _arr(x, "movmean")
    w = _num(window, "movmean", "la finestra (s)")
    n = max(1, int(round(w * _fs(t, "movmean"))))
    k = np.ones(n) / n
    num = np.convolve(np.nan_to_num(x), k, mode="same")
    den = np.convolve(np.isfinite(x).astype(float), k, mode="same")   # bordi: media dei campioni presenti
    return num / np.where(den > 0, den, np.nan)


def _abs(t, x):
    return np.abs(x)


def _sqrt(t, x):
    return np.sqrt(x)


# nome -> (funzione, descrizione per l'aiuto); alias in ALIASES
FUNCTIONS = {
    "mean": (_mean, "mean(x[, t1, t2]) media (anche avg, average)"),
    "std": (_std, "std(x[, t1, t2]) deviazione standard (N-1, come MATLAB)"),
    "rms": (_rms, "rms(x[, t1, t2]) valore efficace"),
    "min": (_min, "min(x[, t1, t2]) minimo"),
    "max": (_max, "max(x[, t1, t2]) massimo"),
    "p2p": (_p2p, "p2p(x[, t1, t2]) picco-picco (max − min)"),
    "derivative": (_derivative, "derivative(x) derivata nel tempo (anche derivate, deriv)"),
    "integral": (_integral, "integral(x) integrale cumulativo nel tempo (anche integrate)"),
    "lowpass": (_lowpass, "lowpass(x, fc[, ordine]) filtro passa-basso Butterworth a fase zero, fc in Hz"),
    "movmean": (_movmean, "movmean(x, finestra_s) media mobile su una finestra in secondi"),
    "abs": (_abs, "abs(x) valore assoluto"),
    "sqrt": (_sqrt, "sqrt(x) radice quadrata"),
}
ALIASES = {"avg": "mean", "average": "mean", "derivate": "derivative", "deriv": "derivative",
           "integrate": "integral"}
STAT_FUNCS = ("mean", "std", "rms", "min", "max", "p2p")
CONSTANTS = {"pi": np.pi}


# --------------------------------------------------------------------------------------------
# Parsing e valutazione
# --------------------------------------------------------------------------------------------

@dataclass
class Definition:
    line: int
    name: str
    expr: str
    tree: ast.Expression | None = None
    error: str = ""


def parse(text: str) -> list[Definition]:
    """Una definizione 'nome = espressione' per riga; errori di sintassi riportati nella riga."""
    defs = []
    for i, raw in enumerate((text or "").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" not in line:
            defs.append(Definition(i, "", line, error="manca '=' (scrivi: nome = espressione)"))
            continue
        name, expr = (s.strip() for s in line.split("=", 1))
        d = Definition(i, name, expr)
        if not NAME_RE.match(name) or keyword.iskeyword(name):
            d.error = f"nome non valido «{name}» (lettere, numeri e _, senza spazi; non può iniziare con un numero)"
        elif name in FUNCTIONS or name in ALIASES or name in CONSTANTS or name == "time":
            d.error = f"«{name}» è un nome riservato"
        else:
            try:
                d.tree = ast.parse(expr, mode="eval")
                _check(d.tree)
            except SyntaxError:
                d.error = "espressione non valida"
            except CalcError as e:
                d.error = str(e)
        defs.append(d)
    return defs


_BINOPS = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide,
           ast.Pow: np.power}


def _check(node):
    for n in ast.walk(node):
        if isinstance(n, (ast.Expression, ast.Load, ast.Name, ast.Constant, ast.BinOp, ast.UnaryOp,
                          ast.USub, ast.UAdd, ast.Call, *_BINOPS)):
            if isinstance(n, ast.Constant) and not isinstance(n.value, (int, float)):
                raise CalcError("sono ammessi solo numeri")
            if isinstance(n, ast.Call):
                if not isinstance(n.func, ast.Name):
                    raise CalcError("chiamata non ammessa")
                f = ALIASES.get(n.func.id, n.func.id)
                if f not in FUNCTIONS:
                    raise CalcError(f"funzione sconosciuta «{n.func.id}»")
                if n.keywords:
                    raise CalcError(f"{n.func.id}: usa solo argomenti posizionali")
            continue
        raise CalcError(f"elemento non ammesso: {type(n).__name__}")


def _eval(node, env, t):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env, t)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise CalcError(f"segnale o nome sconosciuto «{node.id}»")
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, env, t)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        with np.errstate(divide="ignore", invalid="ignore"):
            r = _BINOPS[type(node.op)](_eval(node.left, env, t), _eval(node.right, env, t))
        return r if isinstance(r, np.ndarray) else float(r)
    if isinstance(node, ast.Call):
        name = ALIASES.get(node.func.id, node.func.id)
        fn = FUNCTIONS[name][0]
        args = [_eval(a, env, t) for a in node.args]
        try:
            return fn(t, *args)
        except TypeError:
            raise CalcError(f"numero di argomenti sbagliato per {node.func.id}: {FUNCTIONS[name][1]}") from None
    raise CalcError("espressione non ammessa")


@dataclass
class CalcResult:
    signals: dict[str, np.ndarray] = field(default_factory=dict)   # nuovi segnali (le statistiche come costanti)
    stats: dict[str, float] = field(default_factory=dict)          # solo i risultati numerici
    errors: dict[int, str] = field(default_factory=dict)           # riga -> messaggio
    times: dict[str, np.ndarray] = field(default_factory=dict)     # tempo dei segnali non sul tempo principale
    notes: dict[int, str] = field(default_factory=dict)            # riga -> avviso (es. ricampionamento)


def _names_in(tree, known) -> list[str]:
    """Nomi di segnali usati nell'espressione, nell'ordine in cui compaiono."""
    found = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in known]
    return list(dict.fromkeys(n.id for n in sorted(found, key=lambda n: n.col_offset)))


def _same_t(a, b) -> bool:
    return a is b or (a.shape == b.shape and np.allclose(a, b))


def evaluate(defs: list[Definition], m: MatSignals) -> CalcResult:
    """Valuta le definizioni sul file `m`.

    Ogni segnale ha il suo tempo. Una riga è calcolata sul tempo del primo segnale che usa; se usa segnali
    con tempi diversi, gli altri vengono interpolati (lineare) su quel tempo, con un avviso.
    """
    main = m.time
    env: dict[str, object] = dict(CONSTANTS)
    tenv: dict[str, np.ndarray] = {}                 # nome -> tempo, solo per i segnali (array)
    for k, v in m.signals.items():
        for nm in (k, ident(k)):
            if nm not in env:
                env[nm] = v
                tenv[nm] = m.t_of(k)
    res = CalcResult()
    for d in defs:
        if d.error:
            res.errors[d.line] = d.error
            continue
        used = _names_in(d.tree, tenv)
        t = tenv[used[0]] if used else main
        local = dict(env)
        local["time"] = t
        other = [u for u in used if not _same_t(tenv[u], t)]
        for u in other:
            local[u] = np.interp(t, tenv[u], env[u], left=np.nan, right=np.nan)
        if other:
            res.notes[d.line] = (f"{', '.join(other)} ha un tempo diverso da {used[0]}: interpolato sul tempo di "
                                 f"{used[0]}")
        try:
            v = _eval(d.tree, local, t)
        except CalcError as e:
            res.errors[d.line] = str(e)
            continue
        if isinstance(v, np.ndarray):
            if v.shape != t.shape:
                res.errors[d.line] = "il risultato non ha la stessa lunghezza del tempo"
                continue
            res.signals[d.name] = v.astype(float)
            if not _same_t(t, main):
                res.times[d.name] = t
            tenv[d.name] = t
        else:
            res.stats[d.name] = float(v)
            res.signals[d.name] = np.full(len(main), float(v))
            tenv.pop(d.name, None)
        env[d.name] = v
    return res


def with_derived(m: MatSignals, res: CalcResult) -> MatSignals:
    """Copia del file con i segnali calcolati aggiunti (quelli calcolati vincono sui nomi uguali)."""
    times = {k: t for k, t in m.times.items() if k not in res.signals}
    return MatSignals(name=m.name, source=m.source, time=m.time, signals={**m.signals, **res.signals},
                      skipped=m.skipped, times={**times, **res.times})


def help_text() -> str:
    lines = [f"- `{d}`" for _, d in FUNCTIONS.values()]
    return ("Una definizione per riga, `nome = espressione`, es. `stdAx = std(Ax, 10, 50)` oppure "
            "`JerkAx = derivative(Ax)`. Operazioni: `+ - * / **` e parentesi; si possono usare `time`, `pi` "
            "e i nomi definiti nelle righe sopra. "
            "Ogni riga usa il tempo del primo segnale che compare; segnali con tempi diversi vengono interpolati. "
            "`t1, t2` sono istanti di tempo (stessa unità di `time`); "
            "senza, il calcolo usa tutto il segnale. Le statistiche diventano segnali costanti, plottabili. "
            "Nomi con caratteri speciali: `wheelspeed[1]` → `wheelspeed_1`. Commenti con `#`.\n\n"
            + "\n".join(lines))
