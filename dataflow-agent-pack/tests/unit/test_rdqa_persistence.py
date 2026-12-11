"""Phase 2 tests: sample integrity hashes and dataset-scoped persistence."""

from __future__ import annotations

import dataclasses
import json

import pandas as pd
import pytest

import rdqa.persistence as persistence
from rdqa.persistence import (
    clear_manual_draft,
    dataset_key,
    load_manual_draft,
    load_snapshot,
    sample_hash,
    save_manual_draft,
    save_snapshot,
    session_dir,
    validate_draft_ids,
    verify_sample_integrity,
)
from rdqa.sampling import (
    RECORD_ID_COL,
    apply_population_and_filters,
    build_manual_version,
    confirm_version,
    generate_sample,
    prepare_frame,
)


def make_frame(n_per_educator: dict[str, int]) -> pd.DataFrame:
    rows = []
    i = 0
    for educator, count in n_per_educator.items():
        for _ in range(count):
            i += 1
            rows.append({
                "kp_vp_unique_identifier_code": f"U{i:05d}",
                "peer_educator_code": educator,
                "region": "LER",
                "county": "Nairobi",
            })
    return pd.DataFrame(rows)


def _confirmed():
    df = make_frame({"PE1": 100, "PE2": 80})
    sample_df, draft, _ = generate_sample(df, "FSW", seed=1)
    locked = confirm_version(draft, [])
    return df, sample_df, locked


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "RDQA_STORE_ROOT", tmp_path / "rdqa")
    return tmp_path / "rdqa"


# ------------------------------------------------------------- integrity

class TestSampleIntegrity:
    def test_hash_stamped_at_confirm(self):
        _, _, locked = _confirmed()
        assert locked.status == "locked"
        assert locked.sample_hash
        assert locked.sample_hash == sample_hash(locked)

    def test_hash_deterministic(self):
        _, _, a = _confirmed()
        _, _, b = _confirmed()
        # version_id/created_at differ across calls? version_id same (RDQA-S001),
        # selected_ids identical -> hash must match.
        assert a.sample_hash == b.sample_hash

    def test_hash_covers_membership(self):
        _, _, locked = _confirmed()
        changed = dataclasses.replace(
            locked, selected_ids=locked.selected_ids[:-1] + ["DF-999999"]
        )
        assert sample_hash(changed) != locked.sample_hash
        assert not verify_sample_integrity(changed)
        assert verify_sample_integrity(locked)

    def test_draft_has_no_hash_until_confirmed(self):
        df = make_frame({"PE1": 100})
        _, draft, _ = generate_sample(df, "FSW", seed=1)
        assert draft.sample_hash == ""
        assert not verify_sample_integrity(draft)

    def test_manual_version_hash(self):
        df = make_frame({"PE1": 100, "PE2": 100})
        work, _ = prepare_frame(df, "FSW")
        eligible, applied = apply_population_and_filters(work, "FSW")
        ids = eligible[RECORD_ID_COL].head(20).tolist()
        _, draft = build_manual_version(
            ids, eligible, "FSW", seed=1, sizing_results=[],
            prep_report={"exclusions": {}}, applied=applied,
        )
        locked = confirm_version(draft, [])
        assert locked.method == "manual"
        assert locked.sample_hash == sample_hash(locked)
        assert verify_sample_integrity(locked)


# ------------------------------------------------------------ persistence

class TestPersistence:
    def test_dataset_key_sanitized(self):
        assert dataset_key("abc123") == "abc123"
        assert "/" not in dataset_key("a/b/../c")
        assert dataset_key("") == "unknown"

    def test_session_dirs_isolated_per_dataset(self, store):
        d1 = session_dir("hashA")
        d2 = session_dir("hashB")
        assert d1 != d2
        assert d1.parent == store

    def test_snapshot_roundtrip(self, store):
        _, sample_df, locked = _confirmed()
        frames = {locked.version_id: sample_df}
        state = {"population": "FSW", "mode": "auto", "seed": 1,
                 "manual_ids": [], "session_id": "s1",
                 "saved_at": "2026-01-01T00:00:00+00:00"}
        out = save_snapshot("hashX", [locked], frames, state, {})
        assert out.is_dir()
        loaded = load_snapshot("hashX")
        assert loaded["corrupt"] is False
        v = loaded["versions"][0]
        assert v.version_id == locked.version_id
        assert v.sample_hash == locked.sample_hash
        assert v._integrity_ok is True
        assert list(loaded["frames"][locked.version_id][RECORD_ID_COL]) == \
            list(sample_df[RECORD_ID_COL])
        assert loaded["state"]["population"] == "FSW"

    def test_snapshot_detects_tampered_version(self, store):
        _, _, locked = _confirmed()
        save_snapshot("hashT", [locked], {}, {"population": "FSW"}, {})
        meta_file = session_dir("hashT") / "versions.json"
        raw = json.loads(meta_file.read_text())
        raw[0]["selected_ids"] = raw[0]["selected_ids"][:-1]
        meta_file.write_text(json.dumps(raw))
        loaded = load_snapshot("hashT")
        assert loaded["corrupt"] is False
        assert loaded["versions"][0]._integrity_ok is False

    def test_snapshot_corrupt_versions_json(self, store):
        d = session_dir("bad")
        d.mkdir(parents=True)
        (d / "versions.json").write_text("{not json")
        loaded = load_snapshot("bad")
        assert loaded["corrupt"] is True

    def test_missing_snapshot_returns_none(self, store):
        assert load_snapshot("does-not-exist") is None

    def test_indicator_rows_pickled(self, store):
        from rdqa.indicators import IndicatorRow

        _, _, locked = _confirmed()
        row = IndicatorRow(
            population="FSW", quarter="Q1", peer_educator="PE1",
            indicator="HTS", indicator_label="HTS",
            reported=10, verified=5, verification_rate=0.5,
            scope="sample", notes="",
        )
        save_snapshot("hashI", [locked], {}, {}, {locked.version_id: [row]})
        loaded = load_snapshot("hashI")
        assert loaded["indicators"][locked.version_id][0].indicator == "HTS"


# ------------------------------------------------------- manual draft state

class TestManualDraft:
    def test_draft_roundtrip(self, store):
        save_manual_draft(
            "hashD", population="FSW", manual_ids=["B", "A", "A"],
            seed=7, session_id="s1",
        )
        draft = load_manual_draft("hashD")
        assert draft["kind"] == "rdqa_manual_draft"
        assert draft["status"] == "draft"
        assert draft["population"] == "FSW"
        assert draft["manual_ids"] == ["A", "B"]  # deduped + sorted
        assert draft["seed"] == 7
        assert draft["created_at"] and draft["updated_at"]

    def test_draft_created_at_preserved_on_update(self, store):
        save_manual_draft("hashD2", population="FSW", manual_ids=["A"])
        first = load_manual_draft("hashD2")["created_at"]
        save_manual_draft("hashD2", population="FSW", manual_ids=["A", "B"])
        second = load_manual_draft("hashD2")
        assert second["created_at"] == first
        assert second["manual_ids"] == ["A", "B"]

    def test_draft_isolated_per_dataset(self, store):
        save_manual_draft("hashD3", population="FSW", manual_ids=["X"])
        assert load_manual_draft("hashD3")["manual_ids"] == ["X"]
        assert load_manual_draft("hashD4") is None

    def test_draft_clear(self, store):
        save_manual_draft("hashD5", population="FSW", manual_ids=["A"])
        clear_manual_draft("hashD5")
        assert load_manual_draft("hashD5") is None

    def test_draft_corrupt(self, store):
        d = session_dir("hashD6")
        d.mkdir(parents=True)
        (d / "manual_draft.json").write_text("{broken")
        assert load_manual_draft("hashD6")["corrupt"] is True
        (d / "manual_draft.json").write_text('{"kind":"other"}')
        assert load_manual_draft("hashD6")["corrupt"] is True

    def test_validate_draft_ids(self):
        draft = {"manual_ids": ["A", "B", "C", "STALE"]}
        kept, dropped = validate_draft_ids(draft, {"A", "B", "C"})
        assert kept == ["A", "B", "C"]
        assert dropped == 1
        kept, dropped = validate_draft_ids(draft, set())
        assert kept == [] and dropped == 4

    def test_draft_does_not_create_confirmed_version(self, store):
        # A draft must never appear as a SampleVersion.
        save_manual_draft("hashD7", population="FSW", manual_ids=["A"])
        snap = load_snapshot("hashD7")
        assert snap is None  # no versions.json written by draft alone
