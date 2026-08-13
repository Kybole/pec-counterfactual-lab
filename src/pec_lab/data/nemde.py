from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from nempy.historical_inputs.xml_cache import XMLCacheManager


@dataclass(frozen=True)
class NemdeIntervalData:
    interval: datetime
    price_bids: pd.DataFrame
    volume_bids: pd.DataFrame
    initial_conditions: pd.DataFrame
    uigf: pd.DataFrame
    constraint_rhs: pd.DataFrame
    constraint_type: pd.DataFrame
    constraint_unit_lhs: pd.DataFrame
    constraint_interconnector_lhs: pd.DataFrame
    constraint_region_lhs: pd.DataFrame


def extract_nemde_loaded_files(archive_path: Path, cache_dir: Path) -> tuple[Path, ...]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with ZipFile(archive_path) as archive:
        for member in archive.infolist():
            if not member.filename.lower().endswith(".loaded"):
                continue
            target = cache_dir / Path(member.filename).name
            if not target.exists():
                with archive.open(member) as source, target.open("wb") as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        output.write(chunk)
            extracted.append(target)
    if not extracted:
        raise ValueError(f"No .loaded NEMDE files found in {archive_path.name}")
    return tuple(sorted(extracted))


class NemdeIntervalReader:
    def __init__(self, cache_dir: Path, manager: object | None = None):
        self._manager = manager if manager is not None else XMLCacheManager(str(cache_dir))

    def read(self, interval: datetime) -> NemdeIntervalData:
        self._manager.load_interval(interval.strftime("%Y/%m/%d %H:%M:%S"))
        return NemdeIntervalData(
            interval=interval,
            price_bids=self._manager.get_unit_price_bids().copy(),
            volume_bids=self._manager.get_unit_volume_bids().copy(),
            initial_conditions=self._manager.get_unit_initial_conditions().copy(),
            uigf=self._manager.get_UIGF_values().copy(),
            constraint_rhs=self._manager.get_constraint_rhs().copy(),
            constraint_type=self._manager.get_constraint_type().copy(),
            constraint_unit_lhs=self._manager.get_constraint_unit_lhs().copy(),
            constraint_interconnector_lhs=self._manager.get_constraint_interconnector_lhs().copy(),
            constraint_region_lhs=self._manager.get_constraint_region_lhs().copy(),
        )
