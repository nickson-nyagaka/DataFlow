"""Tests for rdqa.pe_selection and original-column exports."""

import pandas as pd
from openpyxl import load_workbook

from rdqa.export import (
    original_dataset_columns,
    write_pe_summary_workbook,
    write_sampled_dataset,
)
from rdqa.pe_selection import (
    pe_distribution,
    pe_selection_audit,
    proposed_pe_keys,
    selected_pe_record_ids,
    subcounty_summary,
)
from rdqa.sampling import RECORD_ID_COL


def _frame(rows):
    """rows: list of (subcounty, pe, uic)."""
    df = pd.DataFrame(
        {
            "Sub County": [r[0] for r in rows],
            "Peer Educator": [r[1] for r in rows],
            "UIC": [r[2] for r in rows],
            "Age": [30] * len(rows),
        }
    )
    df[RECORD_ID_COL] = [f"RID_{u}" for u in df["UIC"]]
    df["_rdqa_educator"] = df["Peer Educator"]
    return df


def test_counts_and_ranking():
    df = _frame([
        ("A", "PE1", "u1"), ("A", "PE1", "u2"), ("A", "PE1", "u3"),
        ("A", "PE2", "u4"),
        ("B", "PE3", "u5"), ("B", "PE3", "u6"),
    ])
    t = pe_distribution(df, "Sub County", "_rdqa_educator")
    a = t[t["Subcounty"] == "A"].set_index("Peer Educator")
    assert a.loc["PE1", "Total peers"] == 3
    assert a.loc["PE1", "Rank within subcounty"] == 1
    assert a.loc["PE2", "Total peers"] == 1
    assert a.loc["PE2", "Rank within subcounty"] == 2


def test_high_low_proposal_and_single_pe_subcounty():
    # Subcounty C has one PE -> BOTH boundary, proposed once.
    df = _frame([
        ("A", "P1", "a1"), ("A", "P1", "a2"), ("A", "P1", "a2b"),
        ("A", "P2", "a3"), ("A", "P2", "a3b"),
        ("A", "P3", "a4"),
        ("C", "ONLY", "c1"), ("C", "ONLY", "c2"),
    ])
    t = pe_distribution(df, "Sub County", "_rdqa_educator")
    keys = proposed_pe_keys(t)
    assert ("A", "P1") in keys and ("A", "P3") in keys  # high + low
    assert ("A", "P2") not in keys                     # middle not proposed
    c_rows = t[t["Subcounty"] == "C"]
    assert len(c_rows) == 1 and c_rows.iloc[0]["Boundary"] == "BOTH"
    assert len([k for k in keys if k == ("C", "ONLY")]) == 1  # not duplicated


def test_ties_disclosed_not_broken():
    df = _frame([
        ("A", "P1", "a1"), ("A", "P1", "a2"),
        ("A", "P2", "a3"), ("A", "P2", "a4"),  # tie for highest
        ("A", "P3", "a5"),
    ])
    t = pe_distribution(df, "Sub County", "_rdqa_educator")
    is_hi = t["Boundary"].astype(str).str.startswith("HIGHEST")
    hi = t[(t["Subcounty"] == "A") & is_hi]
    assert set(hi["Peer Educator"]) == {"P1", "P2"}     # both tied PEs proposed
    assert "tie" in str(hi["Boundary"].iloc[0])
    audit = pe_selection_audit(t, proposed_pe_keys(t))
    assert audit["tie_disclosed"] is True


def test_missing_labels_not_merged():
    df = _frame([("A", "P1", "a1"), ("", "P2", "a2"), ("A", "", "a3")])
    df.loc[2, "Peer Educator"] = ""
    t = pe_distribution(df, "Sub County", "Peer Educator")
    assert "(missing subcounty)" in set(t["Subcounty"])
    assert "(missing peer educator)" in set(t["Peer Educator"])


def test_selected_ids_and_summary():
    df = _frame([("A", "P1", "a1"), ("A", "P1", "a2"), ("A", "P2", "a3")])
    keys = {("A", "P1")}
    ids = selected_pe_record_ids(df, keys, "Sub County", "_rdqa_educator")
    assert ids == {"RID_a1", "RID_a2"}
    t = pe_distribution(df, "Sub County", "_rdqa_educator")
    s = subcounty_summary(t, keys)
    row = s[s["Subcounty"] == "A"].iloc[0]
    assert row["Total PEs"] == 2 and row["Selected PEs"] == 1
    assert row["Peers under selected PEs"] == 2


def test_sampled_dataset_original_columns_only(tmp_path):
    df = _frame([("A", "P1", "a1"), ("A", "P2", "a2")])
    df["Custom Col X"] = ["v1", "v2"]
    before_cols = list(df.columns)
    out = write_sampled_dataset(tmp_path / "s.xlsx", df, {"RID_a1"})
    wb = load_workbook(out)
    ws = wb.active
    header = [c.value for c in ws[1]]
    expected = list(original_dataset_columns(df))
    assert header == expected                     # exact order, no _ cols
    assert "_rdqa_record_id" not in header and "_sel" not in header
    assert ws.max_row - 1 == 1                # one data row (header row 1)
    # source frame untouched
    assert list(df.columns) == before_cols


def test_pe_summary_workbook(tmp_path):
    df = _frame([("A", "P1", "a1"), ("A", "P1", "a2"), ("A", "P2", "a3")])
    t = pe_distribution(df, "Sub County", "Peer Educator")
    s = subcounty_summary(t, proposed_pe_keys(t))
    out = write_pe_summary_workbook(tmp_path / "pe.xlsx", t, s)
    wb = load_workbook(out)
    assert wb.sheetnames == ["PE Sampling Summary", "Subcounty Summary"]
    assert wb["PE Sampling Summary"].max_row == 1 + len(t)


# ---------------------------------------------------------------------------
# PE-cluster sampling (whole-PE selection, volume-balanced)
# ---------------------------------------------------------------------------
from rdqa.pe_selection import sample_peer_educators  # noqa: E402


def _cluster_frame():
    """Two subcounties; A has 4 PEs of sizes 40/30/20/10, B has 2 PEs 25/15."""
    rows = []
    for sc, pe, n in [
        ("A", "Alice", 40), ("A", "Bob", 30),
        ("A", "Cid", 20), ("A", "Dee", 10),
        ("B", "Eve", 25), ("B", "Fay", 15),
    ]:
        for j in range(n):
            rows.append((sc, pe, f"{sc}{pe}{j}"))
    return _frame(rows)


def test_cluster_sampler_targets_required_n():
    df = _cluster_frame()
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=30, seed=7
    )
    assert audit["selected_pes"] >= 1
    assert len(ids) > 0
    # every selected record belongs to a selected PE row
    sel_pes = set(
        zip(tbl.loc[tbl["selected"], "Subcounty"],
            tbl.loc[tbl["selected"], "Peer Educator"], strict=True)
    )
    assert sel_pes
    # ids count equals sum of peers under selected PEs (whole cohorts)
    peers = int(tbl.loc[tbl["selected"], "peers"].sum())
    assert len(ids) == peers


def test_cluster_sampler_volume_balance():
    # With enough quota to take several PEs in subcounty A, the lowest-band
    # PE must be eligible for selection (not biased to high volume only).
    df = _cluster_frame()
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=95, seed=3
    )
    a = tbl[(tbl["Subcounty"] == "A")]
    # all 4 PEs of A likely selected at this quota; check band column sane
    assert set(a["band"]) <= {0, 1, 2}
    assert tbl["selected"].sum() >= 2


def test_cluster_sampler_uses_name_column():
    df = _cluster_frame()
    # name column = "Peer Educator" (names), distinct from any code column
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=20, seed=1
    )
    assert set(tbl["Peer Educator"]) == {
        "Alice", "Bob", "Cid", "Dee", "Eve", "Fay"
    }


def test_cluster_sampler_reproducible():
    df = _cluster_frame()
    _, ids1, _ = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=30, seed=42
    )
    _, ids2, _ = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=30, seed=42
    )
    assert ids1 == ids2


def test_cluster_sampler_covers_all_subcounties_and_meets_target():
    """Every subcounty gets at least 1 complete PE cohort and total >= required_n."""
    df = _cluster_frame()  # A: Alice=40, Bob=30, Cid=20, Dee=10; B: Eve=25, Fay=15
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=65, seed=1
    )
    sel = tbl[tbl["selected"]]
    assert set(sel["Subcounty"]) == {"A", "B"}
    assert len(ids) >= 65
    assert len(ids) == int(sel["peers"].sum())
    assert audit["subcounties_covered"] == audit["total_subcounties"] == 2


def test_cluster_sampler_deduplicates_multi_subcounty_pe():
    """A PE implementing in multiple subcounties is kept where peers are highest."""
    rows = (
        [("S1", "SharedPE", f"A{i}") for i in range(40)]
        + [("S2", "SharedPE", f"B{i}") for i in range(10)]
        + [("S2", "LocalPE", f"C{i}") for i in range(15)]
    )
    df = _frame(rows)
    tbl, ids, _ = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=50, seed=1
    )
    sel = tbl[tbl["selected"]]
    # SharedPE appears once, under S1 (40 > 10), never twice
    shared = sel[sel["Peer Educator"] == "SharedPE"]
    assert len(shared) == 1
    assert shared.iloc[0]["Subcounty"] == "S1"
    assert int(shared.iloc[0]["peers"]) == 40
    assert set(sel["Subcounty"]) == {"S1", "S2"}


def test_cluster_sampler_ties_seeded_reproducible_and_no_duplicates():
    """Equal peer counts break ties reproducibly with seed; no PE selected twice."""
    rows = []
    for sc, pe in [("S1", "P1"), ("S1", "P2"), ("S2", "P3"), ("S2", "P4")]:
        for j in range(50):
            rows.append((sc, pe, f"{sc}{pe}{j}"))
    df = _frame(rows)
    tbl1, ids1, _ = sample_peer_educators(df, "Sub County", "Peer Educator", required_n=100, seed=11)
    tbl2, ids2, _ = sample_peer_educators(df, "Sub County", "Peer Educator", required_n=100, seed=11)
    assert ids1 == ids2
    sel = tbl1[tbl1["selected"]]
    assert len(sel) == 2
    assert set(sel["Subcounty"]) == {"S1", "S2"}
    assert sel["Peer Educator"].nunique() == len(sel)


def test_cluster_sampler_small_population_selects_all():
    """When total eligible < required_n, all complete PE cohorts are selected."""
    df = _cluster_frame()  # total = 140
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=384, seed=1
    )
    assert tbl["selected"].all()
    assert len(ids) == 140
    assert audit["selected_pes"] == 6


def test_cluster_sampler_single_pe():
    rows = [("S1", "Solo", f"U{i}") for i in range(25)]
    df = _frame(rows)
    tbl, ids, audit = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=384, seed=1
    )
    assert len(tbl) == 1
    assert bool(tbl.loc[0, "selected"]) is True
    assert len(ids) == 25


def test_cluster_sampler_counts_unique_uics_not_raw_rows():
    """Unique UICs determine PE volume even if duplicate rows exist in input."""
    rows = [("S1", "DupPE", "U1")] * 10 + [("S1", "RealPE", f"R{i}") for i in range(5)]
    df = pd.DataFrame([
        {"Sub County": sc, "Peer Educator": pe, "kp_vp_unique_identifier_code": uic,
         "_rdqa_record_id": f"ID_{i}", "_rdqa_educator": pe}
        for i, (sc, pe, uic) in enumerate(rows)
    ])
    tbl, _, _ = sample_peer_educators(
        df, "Sub County", "Peer Educator", required_n=5, seed=1,
        uic_col="kp_vp_unique_identifier_code",
    )
    # RealPE has 5 unique UICs > DupPE's 1 unique UIC
    sel = tbl[tbl["selected"]]
    assert list(sel["Peer Educator"]) == ["RealPE"]


def test_tg_dataset_pe_cluster_compliance():
    """Validate sample-size-driven PE cluster selection on reference/Consolidated TG.xlsb."""
    from pathlib import Path

    from core.runner import run_full_pipeline
    from rdqa.sampling import generate_pe_cluster_sample_from_work, prepare_frame

    tg_path = Path(__file__).resolve().parents[2] / "reference" / "Consolidated TG.xlsb"
    if not tg_path.is_file():
        return
    res = run_full_pipeline(
        tg_path.read_bytes(), tg_path.name, population="TG",
        period_mode="SEM", mask_identifiers=False,
    )
    work, prep = prepare_frame(res.cleaned_register, "TG")
    sample_df, version, report = generate_pe_cluster_sample_from_work(
        work, "TG", seed=42, source_file_name=tg_path.name, prep_report=prep,
    )
    assert version.eligible_count == 3124
    assert version.required_n == 384
    assert version.actual_n >= 384
    pe_tbl = report["pe_table"]
    assert int(pe_tbl["peers"].sum()) == version.actual_n
    # Every selected PE contributes 100% of their eligible records (no partial cohorts)
    # and every subcounty + PE appears at most once (case-insensitively).
    elig = work.copy()
    assert pe_tbl["Peer Educator"].astype(str).str.strip().str.upper().nunique() == len(pe_tbl)
    assert pe_tbl["Subcounty"].astype(str).str.strip().str.upper().nunique() == len(pe_tbl)
    for _, r in pe_tbl.iterrows():
        sc, pe, peers = str(r["Subcounty"]).strip().upper(), str(r["Peer Educator"]).strip().upper(), int(r["peers"])
        in_sample = sample_df[
            (sample_df["Sub-County"].astype(str).str.strip().str.upper() == sc)
            & (sample_df["Peer Educator"].astype(str).str.strip().str.upper() == pe)
        ]
        in_elig = elig[
            (elig["Sub-County"].astype(str).str.strip().str.upper() == sc)
            & (elig["Peer Educator"].astype(str).str.strip().str.upper() == pe)
        ]
        assert len(in_sample) == len(in_elig) == peers


def test_pwid_dataset_subcounty_coverage_and_under_ten_percent():
    """Validate PWID dataset covers all subcounties and stays >= 384 and < 10%."""
    from pathlib import Path

    from core.runner import run_full_pipeline
    from rdqa.sampling import generate_pe_cluster_sample_from_work, prepare_frame

    pwid_path = (
        Path(__file__).resolve().parents[2]
        / "reference"
        / "PWID Register_September 2026.xlsb"
    )
    if not pwid_path.is_file():
        return
    res = run_full_pipeline(
        pwid_path.read_bytes(), pwid_path.name, population="PWID",
        period_mode="SEM", mask_identifiers=False,
    )
    work, prep = prepare_frame(res.cleaned_register, "PWID")
    sample_df, version, report = generate_pe_cluster_sample_from_work(
        work, "PWID", seed=42, source_file_name=pwid_path.name, prep_report=prep,
    )
    pe_tbl = report["pe_table"]
    assert version.required_n == 384
    assert 384 <= version.actual_n < int(0.10 * version.eligible_count)
    assert pe_tbl["Peer Educator"].astype(str).str.strip().str.upper().nunique() == len(pe_tbl)
    assert pe_tbl["Subcounty"].astype(str).str.strip().str.upper().nunique() == len(pe_tbl)
    assert int(pe_tbl["peers"].sum()) == version.actual_n == len(sample_df)


def test_pwid_below_384_takes_100_percent_census():
    """PWID cohorts below 384 must select 100% of all eligible records."""
    from rdqa.sampling import generate_pe_cluster_sample_from_work, prepare_frame

    rows = []
    # Include a PE spanning two subcounties to verify census never drops rows.
    for i in range(150):
        rows.append(("Sub1", "SharedPE", f"P1_{i:04d}"))
    for i in range(50):
        rows.append(("Sub2", "SharedPE", f"P2_{i:04d}"))
    for i in range(100):
        rows.append(("Sub3", "OtherPE", f"P3_{i:04d}"))
    df = pd.DataFrame([
        {"Sub-County": sc, "Peer Educator": pe, "kp_vp_unique_identifier_code": uic}
        for sc, pe, uic in rows
    ])
    work, prep = prepare_frame(df, "PWID")
    sample_df, version, _ = generate_pe_cluster_sample_from_work(
        work, "PWID", seed=5, prep_report=prep
    )
    assert version.eligible_count == 300
    assert version.required_n == 300
    assert version.actual_n == 300
    assert len(sample_df) == 300


def test_agyw_uses_kp_pe_cluster_sampling_and_config_loads():
    """AGYW uses the same KP sampling technique (min 384 / stops once >=384) and loads agyw.yaml."""
    from core.config_models import load_population_config
    from rdqa.sampling import generate_pe_cluster_sample_from_work, prepare_frame

    cfg = load_population_config("AGYW")
    assert cfg.code == "AGYW"
    assert cfg.defined_package.require_nsp is False

    rows = []
    for s_idx in range(12):
        for p_idx in range(3):
            cnt = 35 + p_idx * 15  # 35, 50, 65
            for j in range(cnt):
                rows.append({
                    "Sub-County": f"SC_{s_idx:02d}",
                    "Peer Educator": f"PE_{s_idx:02d}_{p_idx}",
                    "kp_vp_unique_identifier_code": f"AGYW_{s_idx}_{p_idx}_{j}",
                })
    df = pd.DataFrame(rows)  # 12 * 150 = 1800 eligible
    work, prep = prepare_frame(df, "AGYW")
    sample_df, version, report = generate_pe_cluster_sample_from_work(
        work, "AGYW", seed=7, prep_report=prep
    )
    pe_tbl = report["pe_table"]
    assert version.required_n == 384
    assert 384 <= version.actual_n <= 460
    assert pe_tbl["Subcounty"].nunique() == len(pe_tbl)
    assert pe_tbl["Peer Educator"].nunique() == len(pe_tbl)
    assert len(sample_df) == version.actual_n
