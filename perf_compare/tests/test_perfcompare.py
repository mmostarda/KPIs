from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from perfcompare import analysis as an
from perfcompare.clusters import MESH_LAT, MESH_LONG, OTHER, classify
from perfcompare.loader import read_mapping, read_perftable, write_mapping_template

DATA = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.mark.parametrize("test, cluster, sub", [
    ("CRCMeshR100_UnMu1to1_V10kph", "Constant Radius Cornering", None),
    ("DLCFlatR0_UnMu04to04_V60kph", "Double Lane Change", None),
    ("MeshR0_JpMu01to04_V100kph", MESH_LONG, "Jump positive"),
    ("MeshR0_JpMu1to02_V100kph", MESH_LONG, "Jump negative"),
    ("MeshR0_SpMu1to01_V100kph", MESH_LONG, "Split"),
    ("MeshR0_UnMu1to1_V100kph", MESH_LONG, "Uniform"),
    ("MeshR100_SpMu1to04_V65kph", MESH_LAT, "Split"),
    ("MeshR35_UnMu1to1_V50kph", MESH_LAT, "Uniform"),
    ("ObsBp1LR0R0_UnMu1to1_V50kph", "Bump", None),
    ("SWDFlatR90_500_S0to0deg", "Sine With Dwell", None),
    ("TCSMeshR0_UnMu1to1_V10kph", "Traction Control", None),   # TCS vince su MeshR0
    ("PSDC_UnMu1to1_V100kph", "RoughRoad", None),
    ("XYZ_UnMu1to1_V100kph", OTHER, None),
])
def test_classify(test, cluster, sub):
    c, s = classify(test)
    assert c == cluster
    assert s == (f"{cluster} · {sub}" if sub else cluster)


def _book(path, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["TestName", "A", "B"])
    for name, red, a, b in rows:
        ws.append([name, a, b])
        if red:
            ws.cell(ws.max_row, 1).font = Font(color="FFFF0000")
    wb.save(path)
    return path


def test_red_rows_removed_and_paired(tmp_path):
    fa = _book(tmp_path / "x_A.xlsx", [("MeshR0_UnMu1", False, 1, 0), ("DLC_1", True, 2, 0), ("DLC_2", False, 3, 0)])
    fb = _book(tmp_path / "x_B.xlsx", [("MeshR0_UnMu1", False, 2, 0), ("DLC_1", False, 2, 0), ("DLC_2", True, 3, 0)])
    a, b = read_perftable(fa), read_perftable(fb)
    assert a.name == "A" and a.removed_red == ["DLC_1"]
    cmp = an.build_comparison(a, b)
    assert list(cmp.tests.index) == ["MeshR0_UnMu1"]          # DLC_1 e DLC_2 tolti da entrambi
    cmp_all = an.build_comparison(read_perftable(fa), read_perftable(fb), only_common=False)
    assert set(cmp_all.long.TestName) == {"MeshR0_UnMu1", "DLC_1", "DLC_2"}
    assert set(cmp_all.paired.TestName) == {"MeshR0_UnMu1"}


def test_mapping_roundtrip(tmp_path):
    p = write_mapping_template(["A", "B"], tmp_path / "m.xlsx")
    df = pd.read_excel(p, dtype=str)
    df.loc[0, "KPI"] = "Nome A"
    df.loc[0, "Migliore"] = "basso"
    df.to_excel(p, index=False)
    m = read_mapping(p)
    assert m["A"].name == "Nome A" and m["A"].better == "basso"
    assert m["B"].name == "B"


def test_sample_files():
    a = read_perftable(DATA / "Res_PerfTable_NN.xlsx")
    b = read_perftable(DATA / "Res_PerfTable_SS.xlsx")
    assert len(a.removed_red) == 8 and len(b.removed_red) == 8
    cmp = an.build_comparison(a, b)
    assert int(cmp.tests.paired.sum()) == 21
    stats = an.kpi_stats(cmp)
    groups = an.rank_groups(cmp, stats)
    assert groups.iloc[0].n_tests >= an.MIN_N_GOOD          # i cluster con poche manovre non vanno in cima
    assert not stats[stats.kpi == "A"].informative.any()     # A è sempre 0 dopo aver tolto i rossi
    assert an.text_summary(cmp)
    assert len(an.rank_maneuvers(cmp)) == 21


def test_sign_test():
    assert an.sign_test_p(5, 0) == pytest.approx(0.0625)
    assert an.sign_test_p(0, 0) == 1.0


def test_heatmap_colors_follow_better_direction():
    from perfcompare.loader import KpiInfo
    from perfcompare.plots import delta_heatmap
    a = read_perftable(DATA / "Res_PerfTable_NN.xlsx")
    b = read_perftable(DATA / "Res_PerfTable_SS.xlsx")
    mapping = {"D": KpiInfo("D", "d", better="basso"), "G": KpiInfo("G", "g", better="alto")}
    cmp = an.build_comparison(a, b, mapping)
    stats = an.kpi_stats(cmp)
    hm = delta_heatmap(cmp, stats=stats).data[0]
    cols = [k for k in cmp.kpis if k in set(stats.kpi)]
    groups = list(hm.y)
    lat = groups.index("Laterale")
    for k, sign in (("D", 1), ("G", -1), ("E", 1)):         # alto: colore col segno girato
        med = stats[(stats.group == "Laterale (MeshRxx)") & (stats.kpi == k)].median_rel.iloc[0]
        assert hm.z[lat][cols.index(k)] == pytest.approx(med * 100 * sign)


def test_kpi_filter_and_run_heatmap():
    from perfcompare.plots import delta_heatmap_runs
    a = read_perftable(DATA / "Res_PerfTable_NN.xlsx")
    b = read_perftable(DATA / "Res_PerfTable_SS.xlsx")
    cmp = an.build_comparison(a, b)
    assert an.constant_kpis(cmp) == ["A", "B", "C"]
    assert an.match_kpis(cmp, "d, o") == ["D", "O"]            # codice esatto: solo quel codice
    sub = an.subset_kpis(cmp, ["O", "D"])
    assert list(sub.kpis) == ["D", "O"] and set(sub.paired.kpi) == {"D", "O"}
    assert len(cmp.kpis) == 27                                 # l'originale non cambia
    hm = delta_heatmap_runs(sub, groups=["Laterale (MeshRxx)"]).data[0]
    assert len(hm.y[1]) == 4 and len(hm.x) == 2                # 4 run laterali × 2 KPI
