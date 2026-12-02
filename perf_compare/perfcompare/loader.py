"""Lettura delle PerfTable Excel e del mapping colonne -> nome KPI.

- La colonna dei nomi test si trova cercando l'intestazione "TestName" nelle prime righe
  (se non c'è, si usa la prima colonna).
- Le righe con il TestName scritto in ROSSO (colore del carattere) vengono scartate.
- Le intestazioni delle altre colonne (A, B, C, ...) sono i codici dei KPI: il mapping le
  traduce nei nomi leggibili.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font

# colori della palette indicizzata di Excel che sono rossi (2 = FF0000, 10 = FF0000, 53/60 rossi scuri)
_RED_INDEXED = {2, 10}


@dataclass
class PerfTable:
    """Una PerfTable letta da Excel."""

    name: str                      # etichetta breve (es. "NN"), usata in grafici e tabelle
    source: str                    # percorso o nome del file
    data: pd.DataFrame             # indice = TestName, colonne = codici KPI (solo righe valide)
    removed_red: list[str] = field(default_factory=list)   # test scartati perché in rosso
    warnings: list[str] = field(default_factory=list)


def is_red(color) -> bool:
    """True se un colore openpyxl è rosso (rgb tipo FF0000 / C00000, o rosso indicizzato)."""
    if color is None:
        return False
    try:
        if color.type == "rgb" and isinstance(color.rgb, str):
            rgb = color.rgb[-6:]
            r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
            return r >= 150 and g <= 90 and b <= 90
        if color.type == "indexed":
            return color.indexed in _RED_INDEXED
    except (ValueError, TypeError):
        return False
    return False


def _to_float(v):
    if v is None:
        return np.nan
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return np.nan


def short_name(source: str) -> str:
    """'Res_PerfTable_NN.xlsx' -> 'NN' (parte dopo l'ultimo '_'), altrimenti il nome senza estensione."""
    stem = Path(source).stem
    return stem.rsplit("_", 1)[-1] if "_" in stem else stem


def read_perftable(src: str | Path | BinaryIO, name: str | None = None, sheet: str | None = None,
                   source_label: str | None = None) -> PerfTable:
    """Legge una PerfTable. `src` può essere un percorso o un file-like (upload dalla GUI)."""
    label = source_label or (str(src) if isinstance(src, (str, Path)) else getattr(src, "name", "file"))
    if not isinstance(src, (str, Path)):
        src = io.BytesIO(src.read())
    wb = load_workbook(src, data_only=True)  # data_only: valori calcolati delle formule
    ws = wb[sheet] if sheet else wb.worksheets[0]
    warnings: list[str] = []
    if len(ws.conditional_formatting):
        warnings.append("Il foglio ha formattazione condizionale: il rosso 'condizionale' non viene "
                        "riconosciuto, solo il colore del carattere impostato direttamente.")

    # riga di intestazione e colonna TestName
    header_row, test_col = 1, 1
    for r in range(1, min(ws.max_row, 10) + 1):
        for c in range(1, ws.max_column + 1):
            v = ws.cell(r, c).value
            if isinstance(v, str) and v.strip().lower().replace(" ", "") == "testname":
                header_row, test_col = r, c
                break
        else:
            continue
        break
    else:
        warnings.append("Intestazione 'TestName' non trovata: uso la prima colonna e la prima riga.")

    headers: dict[int, str] = {}
    for c in range(1, ws.max_column + 1):
        if c == test_col:
            continue
        v = ws.cell(header_row, c).value
        if v is not None and str(v).strip():
            headers[c] = str(v).strip()

    rows, index, removed = [], [], []
    seen = set()
    for r in range(header_row + 1, ws.max_row + 1):
        cell = ws.cell(r, test_col)
        test = cell.value
        if test is None or not str(test).strip():
            continue
        test = str(test).strip()
        if is_red(cell.font.color if cell.font else None):
            removed.append(test)
            continue
        if test in seen:
            warnings.append(f"Test duplicato '{test}' (riga {r}): tengo solo la prima occorrenza.")
            continue
        seen.add(test)
        index.append(test)
        rows.append([_to_float(ws.cell(r, c).value) for c in headers])

    df = pd.DataFrame(rows, index=pd.Index(index, name="TestName"), columns=list(headers.values()), dtype=float)
    return PerfTable(name=name or short_name(label), source=label, data=df, removed_red=removed,
                     warnings=warnings)


# --------------------------------------------------------------------------------------------
# Mapping codice colonna -> nome KPI
# --------------------------------------------------------------------------------------------

_CODE_HEADERS = {"colonna", "column", "codice", "code", "col", "id"}
_NAME_HEADERS = {"kpi", "nome", "name", "nome kpi", "kpi name", "descrizione", "description"}
_UNIT_HEADERS = {"unità", "unita", "unit", "um", "u.m."}
_BETTER_HEADERS = {"migliore", "better", "direzione", "direction", "obiettivo", "target"}


@dataclass
class KpiInfo:
    code: str
    name: str
    unit: str = ""
    better: str = ""   # "basso" (lower is better), "alto" (higher is better) o ""

    @property
    def label(self) -> str:
        if self.name and self.name != self.code:
            return f"{self.code} · {self.name}" + (f" [{self.unit}]" if self.unit else "")
        return self.code + (f" [{self.unit}]" if self.unit else "")


def _norm_better(v) -> str:
    s = str(v or "").strip().lower()
    if s in {"basso", "min", "lower", "low", "minore", "-", "↓"}:
        return "basso"
    if s in {"alto", "max", "higher", "high", "maggiore", "+", "↑"}:
        return "alto"
    return ""


def read_mapping(src: str | Path | BinaryIO | None, is_csv: bool | None = None) -> dict[str, KpiInfo]:
    """Legge il mapping da Excel (o CSV).

    Colonne riconosciute (intestazione, maiuscole indifferenti):
      Colonna/Codice  |  KPI/Nome  |  Unità (facoltativa)  |  Migliore = basso/alto (facoltativa)
    Senza intestazioni riconoscibili si usano le prime due colonne (codice, nome).
    """
    if src is None:
        return {}
    if is_csv is None:
        is_csv = isinstance(src, (str, Path)) and str(src).lower().endswith(".csv")
    if is_csv:
        raw = pd.read_csv(src, dtype=str, header=None, sep=None, engine="python")
    else:
        if not isinstance(src, (str, Path)):
            src = io.BytesIO(src.read())
        raw = pd.read_excel(src, dtype=str, header=None)
    raw = raw.dropna(how="all")
    first = [str(x).strip().lower() for x in raw.iloc[0].tolist()]

    def find(cands):
        for i, h in enumerate(first):
            if h in cands:
                return i
        return None

    ci, ni = find(_CODE_HEADERS), find(_NAME_HEADERS)
    ui, bi = find(_UNIT_HEADERS), find(_BETTER_HEADERS)
    if ci is not None or ni is not None:
        body = raw.iloc[1:]
        ci = 0 if ci is None else ci
        ni = 1 if ni is None else ni
    else:
        body, ci, ni = raw, 0, 1

    out: dict[str, KpiInfo] = {}
    for _, row in body.iterrows():
        code = row.iloc[ci]
        if pd.isna(code) or not str(code).strip():
            continue
        code = str(code).strip()
        name = row.iloc[ni] if ni < len(row) else None
        name = code if pd.isna(name) or not str(name).strip() else str(name).strip()
        unit = row.iloc[ui] if ui is not None and ui < len(row) else ""
        better = row.iloc[bi] if bi is not None and bi < len(row) else ""
        out[code] = KpiInfo(code, name, "" if pd.isna(unit) else str(unit).strip(),
                            _norm_better(None if pd.isna(better) else better))
    return out


def kpi_infos(codes: list[str], mapping: dict[str, KpiInfo]) -> dict[str, KpiInfo]:
    """Info per ogni codice colonna; i codici senza mapping usano il codice come nome."""
    return {c: mapping.get(c, KpiInfo(c, c)) for c in codes}


def write_mapping_template(codes: list[str], path: str | Path | BinaryIO):
    """Crea un Excel di mapping da compilare (nomi vuoti = si usa il codice). `path` può essere un file-like."""
    path = Path(path) if isinstance(path, str) else path
    df = pd.DataFrame({"Colonna": codes, "KPI": ["" for _ in codes], "Unità": ["" for _ in codes],
                       "Migliore": ["" for _ in codes]})
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name="Mapping")
        ws = xw.sheets["Mapping"]
        ws.column_dimensions["A"].width = 10
        ws.column_dimensions["B"].width = 45
        ws.column_dimensions["C"].width = 10
        ws.column_dimensions["D"].width = 12
        note = ws.cell(1, 6, "Migliore: 'basso' se un valore più basso è meglio, 'alto' se più alto è "
                             "meglio, vuoto se non definito. Unità e Migliore sono facoltative.")
        note.font = Font(italic=True)
    return path
