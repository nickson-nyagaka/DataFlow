# RDQA Phase 5 — UAT Environment

## Controlled test environment

| Aspect | Configuration |
|---|---|
| Host | Developer workstation (`D:\DataFlow\dataflow-agent-pack`) |
| Launch | `streamlit run app.py` → binds **localhost only** (default) |
| Network exposure | **None** — no `--server.address`, no reverse proxy, no LAN binding |
| Access | Single operator (developer acting as stand-in); no shared accounts |
| Data | `KVP_Register.csv` — project register, contains client-level UICs; kept on local disk only, never committed |
| Persistence | `runtime/rdqa/` — local, inherits OS permissions |
| Audit | `runtime/audit/rdqa_audit*.jsonl` + `verify_log` |
| Temp | `runtime/temporary/` — sanitized upload names |
| Backup | `runtime/rdqa/` + audit dir copied per admin guide before destructive tests |

## Limitations of this environment

- It is a **developer environment**, not a custodian-authorized pilot
  environment. Results here are `DEVELOPER_MANUAL` /
  `INDEPENDENT_DATA_RECONCILIATION`, never `PROGRAMME_USER_UAT`.
- The register is real programme data but has **not** been formally
  authorized for pilot use by its custodian — treat outputs as technical
  evidence only.
- For programme UAT, a custodian must supply an authorized dataset and an
  M&E officer must execute the scenarios; materials are ready
  (`PHASE_4_UAT_FEEDBACK_FORM.md`, demo guide).

## Safety confirmations

- No destructive recovery test run against live data (restore drill used an
  isolated copy — Phase 3F).
- No identifiable records in any committed doc/test/report.
- Streamlit not exposed beyond localhost.
