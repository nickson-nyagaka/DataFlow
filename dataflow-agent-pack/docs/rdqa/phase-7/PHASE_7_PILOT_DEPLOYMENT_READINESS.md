# Phase 7 — Pilot Deployment Readiness

**Status: environment verified for dev; pilot declaration UNSIGNED.**
The controls below are requirements, not claims — the custodian must
confirm each in the Phase 6 declaration form.

## Verified current environment (developer workstation)

| Item | Actual |
|---|---|
| Host | `D:\DataFlow\dataflow-agent-pack` on dev workstation |
| Launch | `.venv\Scripts\streamlit run app.py` |
| Binding | localhost only (default) — confirmed no `--server.address` |
| Network exposure | none observed |
| Runtime data | `runtime/rdqa/`, `runtime/temporary/`, `runtime/audit/` — local NTFS |
| OS account | developer account — **not yet a dedicated pilot account** |
| Backup | per admin guide; drill passed Phase 3F |
| Exports | `runtime/temporary/*.xlsx` + user downloads — client-level rows |

## Pilot requirements checklist (custodian verifies)

- [ ] Dedicated pilot workstation or dedicated OS account
- [ ] localhost binding reconfirmed at pilot start
- [ ] `runtime/` ACLs restricted to operator + backup custodian
- [ ] Backup location + custodian named; restore drill re-run on pilot env
- [ ] Export destination = controlled store; recipients named
- [ ] Physical access controlled; screen privacy during sessions
- [ ] Incident escalation path documented (who to call, what to preserve)
- [ ] Data-retention rule set (delete pilot extracts after acceptance?)

## Hard stop conditions

- App reachable from other devices → STOP, reassess security.
- Shared login proposed → STOP, requires auth architecture decision.
- Identifiable client data proposed for Git/docs/screenshots → STOP.

## Custodian & escalation

NOT_YET_ASSIGNED (GB-04). Until named, pilot sessions run only on the
developer-controlled environment for demonstration purposes.
