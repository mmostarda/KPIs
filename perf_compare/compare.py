"""Confronto di due PerfTable Excel da riga di comando.

    python compare.py                                   # usa i file in perfcompare/defaults.py
    python compare.py fileA.xlsx fileB.xlsx             # file indicati
    python compare.py fileA.xlsx fileB.xlsx -m mapping.xlsx -o risultati --level subcluster
    python compare.py --gui                             # apre l'interfaccia grafica (browser)
    python compare.py --template mapping_KPI.xlsx       # crea l'Excel di mapping da compilare

Se i file non sono indicati e quelli predefiniti non esistono, si apre la finestra di scelta file.
Output: un report HTML interattivo (si apre con doppio click, funziona offline) e un Excel con
tutte le tabelle dell'analisi.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from perfcompare import defaults  # noqa: E402
from perfcompare.analysis import build_comparison, match_kpis, subset_kpis, text_summary  # noqa: E402
from perfcompare.loader import read_mapping, read_perftable, write_mapping_template  # noqa: E402

EXCEL_TYPES = [("Excel", "*.xlsx *.xlsm"), ("Tutti i file", "*.*")]


def ask_file(title: str) -> Path | None:
    """Finestra di scelta file (tkinter); se non disponibile chiede il percorso nel terminale."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        p = filedialog.askopenfilename(title=title, filetypes=EXCEL_TYPES)
        root.destroy()
        return Path(p) if p else None
    except Exception:  # noqa: BLE001 - nessuna interfaccia grafica: si chiede nel terminale
        p = input(f"{title} (percorso): ").strip().strip('"')
        return Path(p) if p else None


def pick(arg: str | None, default: str | None, title: str) -> Path:
    if arg:
        return Path(arg)
    p = defaults.resolve(default)
    if p:
        return p
    p = ask_file(title)
    if not p:
        sys.exit(f"Nessun file scelto per: {title}")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file_a", nargs="?", help="primo Excel (riferimento, A)")
    ap.add_argument("file_b", nargs="?", help="secondo Excel (B, confrontato con A)")
    ap.add_argument("-m", "--mapping", help="Excel di mapping colonna -> nome KPI")
    ap.add_argument("-o", "--out", default=str(HERE / "output"), help="cartella dei risultati")
    ap.add_argument("--level", choices=["cluster", "subcluster"], default="cluster",
                    help="raggruppamento: cluster o sotto-cluster (Jump/Split/Uniform per le Mesh)")
    ap.add_argument("--all-tests", action="store_true",
                    help="tieni nei box plot anche i test validi in un solo file")
    ap.add_argument("--kpi", metavar="TESTO",
                    help="filtro KPI: codici o parti del nome separati da virgola (es. \"D,I,accel\")")
    ap.add_argument("--name-a", help="etichetta del file A (default: parte finale del nome file)")
    ap.add_argument("--name-b", help="etichetta del file B")
    ap.add_argument("--gui", action="store_true", help="apri l'interfaccia grafica")
    ap.add_argument("--template", metavar="XLSX", help="crea un Excel di mapping da compilare ed esci")
    args = ap.parse_args(argv)

    if args.gui:
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(HERE / "app.py"),
                                "--server.address", "127.0.0.1"])

    fa = pick(args.file_a, defaults.FILE_A, "Scegli il primo file (A)")
    fb = pick(args.file_b, defaults.FILE_B, "Scegli il secondo file (B)")
    a = read_perftable(fa, name=args.name_a)
    b = read_perftable(fb, name=args.name_b)

    if args.template:
        path = write_mapping_template(list(a.data.columns), args.template)
        print(f"Template di mapping creato: {path}")
        return 0

    mpath = Path(args.mapping) if args.mapping else defaults.resolve(defaults.MAPPING)
    mapping = read_mapping(mpath) if mpath else {}
    cmp = build_comparison(a, b, mapping, only_common=not args.all_tests)
    if args.kpi:
        chosen = match_kpis(cmp, args.kpi)
        if not chosen:
            sys.exit(f"Nessun KPI corrisponde a: {args.kpi}")
        cmp = subset_kpis(cmp, chosen)

    print(f"A = {a.name}: {fa}\nB = {b.name}: {fb}\nMapping: {mpath or '(nessuno: uso i codici colonna)'}\n")
    for line in cmp.log:
        print("·", line)
    print("\nClassificazione:")
    print(cmp.tests.groupby(["cluster", "subcluster"]).size().to_string())
    print("\nSuggerimenti:")
    for line in text_summary(cmp, args.level):
        print(" -", line.replace("**", ""))

    from perfcompare.report import write_outputs  # import qui: plotly serve solo per il report
    paths = write_outputs(cmp, args.out, args.level)
    print(f"\nReport HTML: {paths['html']}\nRisultati Excel: {paths['xlsx']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
