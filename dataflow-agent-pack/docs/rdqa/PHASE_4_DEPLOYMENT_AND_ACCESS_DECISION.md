# DataFlow RDQA — Phase 4G Deployment & Access-Control Decision

## 4G.1 The constraint

DataFlow has **no per-user identity model**. Streamlit sessions are
anonymous; there is no login, role, or per-user audit attribution. This is a
known, documented limitation — not something a UI password screen fixes.

## 4G.2 Deployment options assessment

| Model | Contains identifiable client data? | AuthZ available? | Verdict |
|---|---|---|---|
| Single authorized workstation (local `streamlit run`) | Yes — register records incl. UIC | None in-app; relies on OS account + physical control | **Conditionally acceptable** with controls below |
| Controlled office workstation, multiple M&E officers sharing one login | Yes | None | **Not acceptable** — no per-user accountability |
| Local network server / shared multi-user | Yes | None | **Release blocker** until auth model exists |
| Internet-accessible hosting | Yes | None | **Release blocker** — must not happen |

## 4G.3 If restricted to controlled single-operator deployment

Required controls (documented, not claimed as per-user security):

- **Physical:** dedicated workstation or locked office; screen not visible to
  unauthorized persons during sessions.
- **OS:** dedicated Windows/macOS user account for the operator; standard
  account (not admin); auto-lock on idle.
- **Network:** bind Streamlit to localhost only (`streamlit run app.py` —
  default binds localhost; do NOT use `--server.address 0.0.0.0` or expose
  via reverse proxy without an auth layer).
- **Storage:** `runtime/rdqa/` snapshots + `runtime/temporary/` uploads
  inherit OS file permissions — restrict to the operator account and the
  data custodian backup account.
- **Exports:** downloaded workbooks contain client-level sampled records —
  store in the programme's controlled document store, not shared drives.
- **Backup:** `runtime/rdqa/<hash>/` + audit log archived per admin guide;
  backup media access-restricted.
- **Custodian:** name the responsible M&E/data-quality officer + backup
  custodian (to be recorded in the pilot register).

## 4G.4 Access-control matrix (authorization decisions needed)

| Operation | Required authorization decision |
|---|---|
| Upload source register | Who may upload — data custodian approval? |
| View client-level records | Who may see UIC-level rows in-app and in exports |
| Generate sample | Operator role |
| Manual select records | Operator role |
| Confirm sample | Operator + reviewer sign-off? |
| Supersede sample | Reviewer approval? |
| Run calculations | Operator role |
| Export identifiable workbook | Custodian-approved recipients only |
| View audit history | M&E lead / auditor |

**No roles are invented.** The organization must name who holds each.

## 4G.5 Release gate

- If deployment = controlled single-operator → document custodian + controls
  (above) and proceed to pilot.
- If deployment = shared/networked → **Outcome C for that deployment** until
  an authentication/authorization model is approved and implemented.

## 4G.6 Decision required from programme

> "RDQA will be deployed as: [ ] single authorized workstation
> [ ] controlled office workstation (named operators) [ ] other: ___"
> Plus named custodian(s) and confirmation that client-level data exposure
> in exports is acceptable under current data-protection rules.
