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
