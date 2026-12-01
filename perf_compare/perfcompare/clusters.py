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
    ("ObsBp", "Obstacle Avoidance Brake"),
    ("SWD", "Sine With Dwell"),
    ("TCS", "Traction Control"),
    ("PSDC", "RoughRoad"),
]

# MeshR<raggio>_<superficie>...: raggio 0 = longitudinale, > 0 = laterale
MESH_RE = re.compile(r"^MeshR(\d+)(?:_(.*))?$", re.IGNORECASE)
MESH_LONG = "Longitudinale (MeshR0)"
MESH_LAT = "Laterale (MeshRxx)"
MESH_SUB: list[tuple[str, str]] = [("Jp", "Jump"), ("Sp", "Split"), ("Un", "Uniform")]

OTHER = "Altro (non classificato)"

# ordine di presentazione
CLUSTER_ORDER = [PREFIX_RULES[0][1], PREFIX_RULES[1][1], MESH_LONG, MESH_LAT,
                 *[name for _, name in PREFIX_RULES[2:]], OTHER]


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
                return cluster, f"{cluster} · {sub}"
        return cluster, f"{cluster} · altro"
    return OTHER, OTHER


def classify_index(tests) -> pd.DataFrame:
    """DataFrame indicizzato per TestName con colonne cluster e subcluster."""
    rows = [classify(t) for t in tests]
    return pd.DataFrame(rows, index=pd.Index(list(tests), name="TestName"), columns=["cluster", "subcluster"])


def sort_key(label: str) -> tuple[int, str]:
    """Ordinamento stabile per cluster o sotto-cluster."""
    base = label.split(" · ")[0]
    pos = CLUSTER_ORDER.index(base) if base in CLUSTER_ORDER else len(CLUSTER_ORDER)
    return pos, label
