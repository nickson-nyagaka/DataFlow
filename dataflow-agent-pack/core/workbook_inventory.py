"""Workbook worksheet inventory with visibility metadata.

Central service used to report truthful worksheet counts (total objects,
visible, hidden) and to prefer visible worksheets during sheet selection.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SheetInfo:
    """Metadata for a single worksheet object."""

    name: str
    state: str  # "visible" | "hidden" | "veryHidden" | "unknown"

    @property
    def visibility(self) -> str:
        return self.state

    @property
    def is_hidden(self) -> bool:
        return self.state in {"hidden", "veryHidden"}


def _sheet_infos_from_openpyxl(wb: Any) -> list[SheetInfo]:
    infos: list[SheetInfo] = []
    for ws in wb.worksheets:
        state = getattr(ws, "sheet_state", "visible") or "visible"
        infos.append(SheetInfo(name=str(ws.title), state=str(state)))
    return infos


def get_workbook_sheet_inventory(
    file_path: str | Path | None = None,
    *,
    file_bytes: bytes | None = None,
    file_name: str | None = None,
) -> list[SheetInfo]:
    """Returns worksheet inventory for supported workbook inputs.

    ``file_path`` and ``file_bytes`` are mutually exclusive. ``file_name`` is
    used only to infer the format when ``file_bytes`` is supplied.
    """
    if file_path is not None and file_bytes is not None:
        raise ValueError("Provide either file_path or file_bytes, not both.")

    if file_path is not None:
        p = Path(file_path)
        file_bytes = p.read_bytes()
        file_name = p.name
    if file_bytes is None:
        raise ValueError("file_bytes is required when file_path is not provided.")

    name = (file_name or "").lower()
    ext = Path(name).suffix.lower() if "." in name else ""

    if ext == ".csv":
        return [SheetInfo(name=Path(file_name or "data").stem, state="visible")]

    if ext in {".xlsx", ".xlsm"} or (not ext and file_bytes[:2] == b"PK"):
        try:
            import openpyxl

            wb = openpyxl.load_workbook(
                io.BytesIO(file_bytes), read_only=True, keep_links=False
            )
            try:
                return _sheet_infos_from_openpyxl(wb)
            finally:
                wb.close()
        except Exception:
            pass

    if ext == ".xls":
        try:
            import xlrd

            wb = xlrd.open_workbook(file_contents=file_bytes, on_demand=True)
            infos: list[SheetInfo] = []
            for sh in wb.sheets():
                vis = getattr(sh, "visibility", 0)
                state = {0: "visible", 1: "hidden", 2: "veryHidden"}.get(int(vis), "unknown")
                infos.append(SheetInfo(name=str(sh.name), state=state))
            return infos
        except Exception:
            pass

    try:
        import python_calamine

        wb = python_calamine.CalamineWorkbook.from_filelike(io.BytesIO(file_bytes))
        return [SheetInfo(name=str(s), state="unknown") for s in wb.sheet_names]
    except Exception:
        if file_path is not None:
            try:
                import python_calamine

                wb = python_calamine.CalamineWorkbook.from_path(str(file_path))
                return [SheetInfo(name=str(s), state="unknown") for s in wb.sheet_names]
            except Exception:
                pass
        raise ValueError(f"Unable to inspect workbook sheets for '{file_name or 'upload'}'")


def inventory_names(inventory: list[SheetInfo]) -> list[str]:
    return [s.name for s in inventory]


def visibility_map(inventory: list[SheetInfo]) -> dict[str, str]:
    return {s.name: s.state for s in inventory}
