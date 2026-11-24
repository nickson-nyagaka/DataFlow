"""Typed Pydantic configuration models for AYP module."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class TrackerSpec(BaseModel):
    sheet_name: str
    header_row: int
    skiprows: int
    is_optional: bool = False
    required_columns: list[str] = Field(default_factory=list)


class TrackersConfig(BaseModel):
    integrated_tracker: TrackerSpec
    ayplhiv_tracker: TrackerSpec


class AgeBracketSpec(BaseModel):
    label: str
    min_age: int
    max_age: int


class AgeDisaggregationsConfig(BaseModel):
    brackets: list[AgeBracketSpec] = Field(default_factory=list)


class ReportExportSpec(BaseModel):
    sheet_name: str
    output_filename: str


class ReportingConfig(BaseModel):
    flat_summary: ReportExportSpec
    agyw_pivot: ReportExportSpec


class AYPConfig(BaseModel):
    module_code: str = "AYP"
    module_name: str = "Adolescents & Young People"
    target_population: str = "AYP"
    default_period_mode: str = "SEM"
    trackers: TrackersConfig
    age_disaggregations: AgeDisaggregationsConfig
    reporting: ReportingConfig


def load_ayp_config(config_path: str | Path | None = None) -> AYPConfig:
    """Loads AYP configuration from YAML safely."""
    if config_path is None:
        config_path = Path(__file__).resolve().parent / "ayp.yaml"
    else:
        config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(f"AYP config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    return AYPConfig.model_validate(data)
