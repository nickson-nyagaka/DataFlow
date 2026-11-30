"""Path resolution and configuration helpers for Power BI publication."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from core.config_models import PowerBISettings, SettingsConfig, load_settings_config

PowerBIDataset = Literal["KVP", "AGYW"]

DATASET_FILENAMES: dict[PowerBIDataset, tuple[str, str, str]] = {
    "KVP": ("KVP_Register.csv", "KVP_Summary.xlsx", "KVP_manifest.json"),
    "AGYW": ("AGYW_Register.csv", "AGYW_Summary.xlsx", "AGYW_manifest.json"),
}

TARGETS_FILENAMES: dict[PowerBIDataset, tuple[str, str, str]] = {
    "KVP": ("KVP_Targets.xlsx", "KVP_Targets_Template.xlsx", "kvp_tag"),
    "AGYW": ("AGYW_Targets.xlsx", "AGYW_Targets_Template.xlsx", "AGYW TAG"),
}


def normalize_dataset(dataset: str) -> PowerBIDataset:
    """Normalizes and validates a Power BI dataset identifier ('KVP' or 'AGYW')."""
    norm = str(dataset).strip().upper()
    if norm not in ("KVP", "AGYW"):
        raise ValueError(f"Unsupported Power BI dataset '{dataset}'. Expected 'KVP' or 'AGYW'.")
    return norm  # type: ignore[return-value]


@dataclass(frozen=True)
class DatasetPaths:
    """Resolved paths for a single Power BI dataset (KVP or AGYW)."""

    dataset: PowerBIDataset
    latest_register: Path
    latest_summary: Path
    latest_manifest: Path
    historical_dir: Path
    staging_dir: Path
    journal_file: Path
    lock_file: Path
    targets_active: Path
    targets_template: Path
    targets_sheet_name: str

    def latest_files(self) -> tuple[Path, Path, Path]:
        """Returns (register, summary, manifest) paths in Latest/."""
        return (self.latest_register, self.latest_summary, self.latest_manifest)


@dataclass(frozen=True)
class PowerBIPaths:
    """Resolved directory tree for Power BI publication outputs."""

    root: Path
    latest: Path
    historical: Path
    targets: Path
    targets_templates: Path
    staging: Path
    journal: Path
    locks: Path

    def ensure_directories(self) -> None:
        """Creates all required Power BI directory roots idempotently."""
        for directory in (
            self.root,
            self.latest,
            self.historical,
            self.historical / "KVP",
            self.historical / "AGYW",
            self.targets,
            self.targets_templates,
            self.staging,
            self.staging / "KVP",
            self.staging / "AGYW",
            self.journal,
            self.locks,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def for_dataset(self, dataset: str) -> DatasetPaths:
        """Returns resolved dataset-specific paths for KVP or AGYW."""
        ds = normalize_dataset(dataset)
        reg_name, sum_name, man_name = DATASET_FILENAMES[ds]
        tgt_name, tmpl_name, tgt_sheet = TARGETS_FILENAMES[ds]
        return DatasetPaths(
            dataset=ds,
            latest_register=self.latest / reg_name,
            latest_summary=self.latest / sum_name,
            latest_manifest=self.latest / man_name,
            historical_dir=self.historical / ds,
            staging_dir=self.staging / ds,
            journal_file=self.journal / f"{ds}_journal.jsonl",
            lock_file=self.locks / f"{ds}.lock",
            targets_active=self.targets / tgt_name,
            targets_template=self.targets_templates / tmpl_name,
            targets_sheet_name=tgt_sheet,
        )


def resolve_powerbi_paths(
    export_dir: str | Path | None = None,
    powerbi_settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
) -> tuple[PowerBIPaths, PowerBISettings]:
    """Resolves PowerBIPaths from explicit arguments or config/settings.yaml."""
    if export_dir is None or powerbi_settings is None:
        p = Path(settings_path)
        if p.exists():
            cfg = load_settings_config(p)
        else:
            cfg = SettingsConfig()
        resolved_export = Path(export_dir) if export_dir is not None else Path(cfg.export_dir)
        resolved_settings = powerbi_settings if powerbi_settings is not None else cfg.powerbi
    else:
        resolved_export = Path(export_dir)
        resolved_settings = powerbi_settings

    root = resolved_export / resolved_settings.output_subdir
    paths = PowerBIPaths(
        root=root,
        latest=root / "Latest",
        historical=root / "Historical",
        targets=root / "Targets",
        targets_templates=root / "Targets" / "Templates",
        staging=root / "Staging",
        journal=root / "Journal",
        locks=root / "Journal" / "locks",
    )
    return paths, resolved_settings


def save_powerbi_settings(
    powerbi_settings: PowerBISettings,
    settings_path: str | Path = "config/settings.yaml",
) -> Path:
    """Persists updated PowerBISettings into config/settings.yaml safely."""
    import yaml

    p = Path(settings_path)
    raw = {}
    if p.exists():
        loaded = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    raw["powerbi"] = powerbi_settings.model_dump()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return p
