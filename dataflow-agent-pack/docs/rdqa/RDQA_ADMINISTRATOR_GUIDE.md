# DataFlow RDQA — Administrator Guide

For whoever operates/hosts the DataFlow application and owns RDQA data.

## Runtime directories

All paths are relative to the application working directory
(`dataflow-agent-pack/`). `runtime/` is **git-ignored** — never commit it.

| Path | Contents | Persistence |
|---|---|---|
| `runtime/temporary/` | Raw uploaded workbooks (`upload_<filehash>_<safe_name>`) | Session-scoped; purged by existing cleanup |
| `runtime/rdqa/<dataset_key>/` | RDQA snapshots: `versions.json`, `sample_<vid>.parquet`, `indicator_<vid>.pkl`, `state.json`, `manual_draft.json` | **Survives restarts**; keyed by dataset content hash |
| `runtime/audit/rdqa_log.jsonl` | RDQA audit trail (+ `.YYYYMMDDTHHMMSSZ.jsonl` archives) | Append-only; rotates at 10 MB, keeps 5 archives |
| `runtime/exports/` | Generated reports/exports | Standard export retention |
| `runtime/run_metadata.json` | Pipeline run metadata | Overwritten per run |

`dataset_key` = sanitized `input_file_hash` (SHA-256 prefix of the source
file). Same file → same key → recovery works across restarts.

## Persistence files (what's inside a snapshot dir)

- `versions.json` — every confirmed `SampleVersion` incl. `sample_hash`
  (SHA-256 over version identity + sorted record IDs).
- `sample_<version_id>.parquet` — exact confirmed sample rows
  (**contains register-level client data — protect like source data**).
- `indicator_<version_id>.pkl` — pickled `IndicatorRow` results.
- `state.json` — population, mode, seed, manual IDs, calc_meta.
- `manual_draft.json` — unconfirmed manual-selection draft (record IDs only).

## Audit log handling

- One JSON object per line; fields: `event_id`, `timestamp`, `event`,
  `session_id`, `actor`, `outcome`, plus event payload (counts/hashes only —
  **no client identifiers by convention**).
- Rotation: automatic at 10 MB → `rdqa_log.<UTCts>.jsonl`; oldest archives
  pruned beyond 5.
- Inspect: `RdqaAuditLogger(path).verify_log()` returns totals, malformed
  line numbers, timestamp span.
- **Limitation:** append-only JSONL detects corruption (malformed lines,
  missing event IDs) but is **not tamper-proof** — a local editor can rewrite
  it. Single-process append model; do not run multiple Streamlit workers
  against the same log without adding file locking.

## Backup procedure

Minimum RDQA backup set:

```
runtime/rdqa/            # confirmed samples, frames, drafts, calc results
runtime/audit/           # audit trail + archives
```

Recommended: periodic copy of `runtime/rdqa/` + `runtime/audit/` to the
same backup target as source registers (they contain client-level rows).

## Restore procedure

1. Stop the application.
2. Restore `runtime/rdqa/<dataset_key>/` and `runtime/audit/` from backup.
3. Restart; re-upload and re-process the **same source file** (content hash
   must match — a different file will not find the snapshot).
4. Open RDQA Sampling: confirmed samples restore after integrity
   verification; drafts restore into manual mode for their population.
5. Verify: sample hash check, indicator rows present, re-export reconciles.

**Executed evidence:** `runtime/rdqa_restore_drill.py` (Phase 3F) —
generate→confirm→calculate→snapshot→backup→delete→restore→verify→
re-export produced a byte-identical workbook signature and passed tamper
detection. See `PHASE_3_FINAL_VERIFICATION.md`.

## Configuration

- Quarters: `config/reporting/periods.yaml` — Q1 Jul–Sep, Q2 Oct–Dec
  (status: confirmed). Do not define a second quarter source.
- Sampling/indicator rules: `rdqa/` package constants — changes require
  code review + decision-register update.
- No RDQA-specific secrets or env vars. Snapshot root is fixed at
  `runtime/rdqa/` relative to CWD.

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| "snapshot could not be persisted" | `runtime/` read-only/full | Fix permissions/disk; workflow continues without restart recovery |
| Recovery not offered after restart | Different file uploaded (hash mismatch) | Re-upload the identical source file |
| "integrity verification failed" | Snapshot tampered/corrupt | Regenerate sample; investigate file-system integrity |
| "frame hash mismatch" | Register changed since snapshot | Verify dataset version; regenerate if appropriate |
| Export very slow/huge | PWID census-region exports can be tens of thousands of rows | Expected; ensure adequate RAM/disk |
| Audit log growing | Normal until 10 MB rotation | Archives retained (5); prune manually if needed |

## Performance considerations

- Work frame built once per dataset+session (~seconds on 186k rows).
- Sample generation reuses the work frame; manual selection is paginated.
- Exports: ~2 s write + ~5 s save per ~9k×60 sheet; PWID census exports are
  the largest realistic output — no artificial row cap is applied.
- Peak memory ≈ analyzed register + work frame + sample frame; plan for
  ~2–3× register size in RAM during RDQA.

## Security limitations (read before sharing the deployment)

- **No per-user authentication or authorization.** DataFlow has no identity
  model; the RDQA page gate is UI-level only. Anyone who can open the app
  can run the full workflow including exporting identifiable records.
- **Release restriction:** acceptable only on a controlled single-operator
  workstation (OS account + physical/network restrictions). If multiple
  users or network access are required, treat missing authN/authZ as a
  **release blocker** until an identity model is implemented (decision D-11).
- Client-level data exists in: session state, `runtime/rdqa/*.parquet`,
  `runtime/temporary/` uploads, and downloaded exports. Protect all four.
- Audit log is detect-not-prevent; filesystem permissions are the only
  integrity control.

## Maintenance

- Periodically verify `runtime/audit/` size and rotate/prune archives.
- Purge `runtime/rdqa/` snapshots older than your retention policy
  (no automatic purge exists — decision needed per deployment).
- After upgrading DataFlow, re-run `tests/unit/test_rdqa_*.py`.
