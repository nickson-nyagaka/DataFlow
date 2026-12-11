# Phase 6 — Deployment Declaration

**Status: NOT DECLARED.** Custodian must complete and sign. Template below
is ready for completion — no deployment claim is made until signed.

## Declaration form (custodian/IT completes)

| Item | Declaration |
|---|---|
| Deployment location | NOT_DECLARED |
| Application binding | streamlit run app.py → localhost only (default) — confirm no `--server.address`/proxy |
| Other devices can connect? | NOT_DECLARED (must be NO for current no-authZ build) |
| Who can access the workstation | NOT_DECLARED |
| OS account restrictions | NOT_DECLARED (recommend dedicated non-admin account) |
| Runtime storage permissions | `runtime/` local; restrict to operator + backup custodian |
| Backup location & custodian | NOT_DECLARED |
| Export handling | Workbooks contain client-level sampled records → controlled store only |
| Physical access controls | NOT_DECLARED |
| Network restrictions | NOT_DECLARED (no LAN/internet exposure permitted) |
| Data-retention rules | NOT_DECLARED |
| Named technical custodian | NOT_YET_ASSIGNED |
| Incident escalation procedure | NOT_DECLARED |

## Hard constraints (non-negotiable while no authZ exists)

- Single authorized operator per workstation.
- localhost binding only — never `0.0.0.0`, never reverse-proxied without
  an approved auth layer.
- No shared login; no unattended sessions with client data visible.
- Exports treated as confidential client-level records.

## If shared/networked deployment is desired

**Operational deployment is BLOCKED** until an approved authentication/
authorization architecture is designed, implemented and verified. A
password screen is not sufficient.
