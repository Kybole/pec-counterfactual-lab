from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from pec_lab.domain.time import NEM_TZ


@dataclass(frozen=True)
class HistoricalCaseSource:
    """Locates the inputs for reconstructing one historical dispatch interval."""

    interval: datetime  # tz-aware NEM time (+10:00)
    xml_cache_dir: Path  # extracted NEMDE .loaded files for the day
    mms_db_path: Path  # sqlite built by build_solver_database
    regions: tuple[str, ...] = ("QLD1", "NSW1", "VIC1", "SA1", "TAS1")

    def interval_string(self) -> str:
        """NEM wall-clock interval in nempy's '%Y/%m/%d %H:%M:%S' format."""
        interval = self.interval
        if interval.tzinfo is not None:
            interval = interval.astimezone(NEM_TZ)
        return interval.strftime("%Y/%m/%d %H:%M:%S")


@dataclass(frozen=True)
class DispatchResult:
    """Engine-agnostic solved dispatch outcome for one interval."""

    interval: datetime
    energy_prices: pd.DataFrame  # columns: region, price
    unit_dispatch: pd.DataFrame  # columns: unit, service, dispatch
    interconnector_flows: pd.DataFrame  # columns: interconnector, flow (+ engine extras)
    region_summary: pd.DataFrame  # per-region dispatch summary
    fcas_prices: pd.DataFrame  # per-region/service FCAS prices
    generic_constraint_sets: pd.DataFrame  # inputs used: set, rhs, type
    solver_name: str
    over_constrained_rerun: bool
