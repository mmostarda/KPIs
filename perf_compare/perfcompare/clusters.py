"""Classificazione dei TestName in tipologie di manovra (cluster) e sotto-cluster.

Le regole sono in testa al file: per aggiungere una tipologia basta aggiungere una riga.
L'ordine conta: vince la prima regola il cui prefisso corrisponde (es. "TCSMeshR0_..." è
Traction Control, non longitudinale; "CRCMeshR100_..." è Constant Radius Cornering).
"""

from __future__ import annotations

import re

import pandas as pd

# (prefisso, nome cluster) controllati in ordine, maiuscole/minuscole indifferenti
PREFIX_RULES: list[tuple[str, str]] = [
    ("CRC", "Constant Radius Cornering"),
    ("DLC", "Double Lane Change"),
    ("ObsBp", "Bump"),
    ("SWD", "Sine With Dwell"),
    ("TCS", "Traction Control"),
    ("PSDC", "RoughRoad"),
]

# MeshR<raggio>_<superficie>...: raggio 0 = longitudinale, > 0 = laterale
MESH_RE = re.compile(r"^MeshR(\d+)(?:_(.*))?$", re.IGNORECASE)
MESH_LONG = "Longitudinale (MeshR0)"
MESH_LAT = "Laterale (MeshRxx)"
MESH_SUB: list[tuple[str, str]] = [("Jp", "Jump"), ("Sp", "Split"), ("Un", "Uniform")]
# Jump: aderenza che sale (seconda > prima) o scende
JUMP_POS, JUMP_NEG = "Jump positive", "Jump negative"

# aderenze nel nome: Mu02to04 -> 0.2 e 0.4; Mu1to1 -> 1 e 1; Mu04 -> 0.4
MU_RE = re.compile(r"Mu(\d+)(?:to(\d+))?", re.IGNORECASE)
MU_NA = "µ n.d."

# raggruppamenti disponibili per le analisi (colonne di Comparison.tests / long / paired)
LEVELS: dict[str, str] = {
    "cluster": "Cluster",
    "subcluster": "Sotto-cluster",
    "aderenza": "Aderenza (µ1 → µ2)",
    "sub_mu": "Sotto-cluster × aderenza",
    "manovra": "Singola manovra",
}

OTHER = "Altro (non classificato)"

# ordine di presentazione
CLUSTER_ORDER = [PREFIX_RULES[0][1], PREFIX_RULES[1][1], MESH_LONG, MESH_LAT,
                 *[name for _, name in PREFIX_RULES[2:]], OTHER]


def _mu(code: str) -> float:
    """'02' -> 0.2, '04' -> 0.4, '1' -> 1.0, '10' -> 1.0 (uno zero iniziale = decimale)."""
    if len(code) > 1 and code.startswith("0"):
        return float("0." + code[1:])
    if len(code) > 1 and code.startswith("1") and set(code[1:]) == {"0"}:
        return 1.0
    v = float(code)
    return v / 10 ** (len(code) - 1) if v > 1 else v


def adherence(test: str) -> tuple[float, float] | None:
    """Le due aderenze dal nome del test (es. ..._JpMu02to04_... -> (0.2, 0.4)); None se non ci sono."""
    m = MU_RE.search(test)
    if not m:
        return None
    a = _mu(m.group(1))
    return a, _mu(m.group(2)) if m.group(2) else a


def mu_label(mu: tuple[float, float] | None) -> str:
    if mu is None:
        return MU_NA
    a, b = mu
    return f"µ {a:g}" if a == b else f"µ {a:g} → {b:g}"


def classify(test: str) -> tuple[str, str]:
    """Restituisce (cluster, sotto-cluster). Per i test non Mesh il sotto-cluster = cluster."""
    t = test.strip()
    for prefix, name in PREFIX_RULES:
        if t.lower().startswith(prefix.lower()):
            return name, name
    m = MESH_RE.match(t)
    if m:
        cluster = MESH_LONG if int(m.group(1)) == 0 else MESH_LAT
        rest = (m.group(2) or "").lower()
        for code, sub in MESH_SUB:
            if rest.startswith(code.lower()):
                mu = adherence(t)
                if sub == "Jump" and mu and mu[0] != mu[1]:
                    sub = JUMP_POS if mu[1] > mu[0] else JUMP_NEG
                return cluster, f"{cluster} · {sub}"
        return cluster, f"{cluster} · altro"
    return OTHER, OTHER


GROUP_COLS = ["cluster", "subcluster", "aderenza", "sub_mu", "manovra", "mu1", "mu2"]


def classify_index(tests) -> pd.DataFrame:
    """DataFrame indicizzato per TestName con le colonne di GROUP_COLS:
    cluster, subcluster, aderenza (es. "µ 0.2 → 0.4"), sub_mu (sotto-cluster · aderenza), manovra (= TestName),
    mu1 e mu2 (numeri, NaN se il nome non contiene le aderenze)."""
    rows = []
    for t in tests:
        cl, sub = classify(t)
        mu = adherence(t)
        lab = mu_label(mu)
        rows.append((cl, sub, lab, f"{sub} · {lab}", t, *(mu or (float("nan"), float("nan")))))
    return pd.DataFrame(rows, index=pd.Index(list(tests), name="TestName"), columns=GROUP_COLS)


def _mu_key(part: str) -> tuple[float, float]:
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", part)]
    return (nums[0], nums[-1]) if nums else (float("inf"), float("inf"))


def sort_key(label: str) -> tuple:
    """Ordinamento stabile per cluster, sotto-cluster, aderenza (numerica) e combinazioni."""
    parts = str(label).split(" · ")
    mu = [p for p in parts if p.startswith("µ ")]
    rest = [p for p in parts if not p.startswith("µ ")]
    base = rest[0] if rest else ""
    pos = CLUSTER_ORDER.index(base) if base in CLUSTER_ORDER else (len(CLUSTER_ORDER) if rest else -1)
    return pos, " · ".join(rest), _mu_key(mu[0]) if mu else (-1.0, -1.0), str(label)
