"""Percorsi predefiniti: se esistono vengono usati senza chiedere nulla.

Modificali qui (o passa i file da riga di comando / dalla GUI). Percorsi relativi = rispetto
alla cartella perf_compare. Lascia None per farti chiedere il file ogni volta.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FILE_A: str | None = "sample_data/Res_PerfTable_NN.xlsx"
FILE_B: str | None = "sample_data/Res_PerfTable_SS.xlsx"
# Excel di mapping codice colonna -> nome KPI (vedi mapping_KPI_template.xlsx); None = usa i codici
MAPPING: str | None = "mapping_KPI.xlsx"
# preset salvati dalla GUI (filtro KPI, impostazioni delle time series)
SETTINGS_FILE: str = os.environ.get("PERFCOMPARE_SETTINGS", "impostazioni_utente.json")


def resolve(p: str | None) -> Path | None:
    """Percorso assoluto se il file esiste, altrimenti None."""
    if not p:
        return None
    path = Path(p)
    if not path.is_absolute():
        path = ROOT / path
    return path if path.exists() else None
