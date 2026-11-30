# DataFlow–Power BI OneDrive Synchronisation

**Status:** Finalised Design (Experimentally Verified on Target Windows Host)

---

## 1. Local-First Guarantee

Local publication to `PowerBI/Latest/` **always** succeeds independently of internet connectivity, OneDrive process state, or cloud sync delays. Cloud sync failure never invalidates a verified local publication.

---

## 2. Experimental Windows Verification Findings

Testing on the target Windows host (`C:\Users\admin\OneDrive`) established:
1. **Sync Root Detection (Verified):** `HKCU:\Software\Microsoft\OneDrive\Accounts\Personal\UserFolder` and `%OneDrive%` / `%OneDriveConsumer%` resolve to `C:\Users\admin\OneDrive`, with `OneDrive.exe` running.
2. **Why `CfGetPlaceholderStateFromAttributeTag` Alone Is Insufficient:** `cldapi.dll` placeholder attributes only reflect local NTFS reparse tag/attribute state and cannot reliably distinguish an un-hydrated local write from a completed cloud upload on its own.
3. **Windows Shell Property Store (Verified):** Querying the Windows Shell (`Shell.Application` / `IShellItem2` property store) on a file inside `C:\Users\admin\OneDrive` exposes:
   - `Availability status` (e.g., `Available when online`, `Available on this device`).
   - `System.StorageProviderState` & `System.StorageProviderCustomStates` (the exact state maintained by `FileSyncShell64.dll` for Explorer's green checkmark / syncing / error overlays).

---

## 3. Defensible Status State Machine

When mirroring/writing published files to the configured OneDrive directory:

| Status | Condition |
|---|---|
| `Pending` | File written to OneDrive sync root, `OneDrive.exe` running, `System.StorageProviderState` indicates sync in progress or not yet `InSync`, retries remaining. |
| `Synced` | `System.StorageProviderState` explicitly reports `InSync` (and `Availability status` confirms synced). |
| `Failed` | Bounded retry policy exhausted with `Error` state or `OneDrive.exe` stopped/paused, or destination path unreachable. |
| `Unknown / Unavailable` | Path is outside an active OneDrive sync root or Shell Property Store state cannot be queried. |

**Rule:** Never infer `Synced` from file existence in the OneDrive folder.
