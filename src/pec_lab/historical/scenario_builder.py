from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import pandas as pd
import yaml

from pec_lab.data.mms import EventTables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.provenance import SourceManifest
from pec_lab.domain.time import EventWindow
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SELECTOR_VERSION, SelectionResult


def _json_records(frame: pd.DataFrame) -> list[dict]:
    records = frame.copy()
    for column in records.columns:
        if pd.api.types.is_datetime64_any_dtype(records[column]):
            records[column] = records[column].map(lambda value: value.isoformat() if pd.notna(value) else None)
    return records.where(pd.notna(records), None).to_dict(orient="records")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# Downstream pipeline outputs written inside a frozen scenario after the
# freeze (solver model outputs, validation reports). They are not part of the
# frozen fixture and must not be treated as freeze conflicts on a re-run.
_GENERATED_OUTPUT_DIRS = frozenset({"model", "validation"})


def _frozen_relative_paths(root: Path, *, directories: bool) -> list[Path]:
    matcher = Path.is_dir if directories else Path.is_file
    return sorted(
        path.relative_to(root)
        for path in root.rglob("*")
        if matcher(path)
        and path.relative_to(root).parts[0] not in _GENERATED_OUTPUT_DIRS
    )


def _same_tree(left: Path, right: Path) -> bool:
    left_files = _frozen_relative_paths(left, directories=False)
    right_files = _frozen_relative_paths(right, directories=False)
    left_dirs = _frozen_relative_paths(left, directories=True)
    right_dirs = _frozen_relative_paths(right, directories=True)
    return (
        bool(left_files)
        and left_files == right_files
        and left_dirs == right_dirs
        and all(_sha256(left / rel) == _sha256(right / rel) for rel in left_files)
    )


def _install_frozen_tree(staged: Path, target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        if not _same_tree(staged, target):
            raise FileExistsError(f"Frozen scenario already exists with different bytes: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.rmdir()
    shutil.move(str(staged), str(target))


def _slice(frame: pd.DataFrame, interval) -> pd.DataFrame:
    if "settlementdate" not in frame.columns:
        return frame.copy()
    return frame.loc[frame["settlementdate"].eq(interval)].copy()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_scenario_fixture(
    event_id: str,
    window: EventWindow,
    selection: SelectionResult,
    diagnostics: EventDiagnostics,
    tables: EventTables,
    nemde: NemdeIntervalData,
    manifest: SourceManifest,
    scenarios_root: Path,
) -> Path:
    """Write an immutable compact fixture for the selected historical interval."""
    selected_interval = selection.selected_interval
    target = scenarios_root / event_id / selected_interval.strftime("%H%M")
    event_root = target.parent
    event_root.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(dir=event_root))

    try:
        scenario_payload = {
            "event_id": event_id,
            "window": {
                "day": window.day.isoformat(),
                "start": window.start.strftime("%H:%M"),
                "end": window.end.strftime("%H:%M"),
                "timezone": "NEM UTC+10",
            },
            "selected_interval": selected_interval.isoformat(),
            "selector_version": SELECTOR_VERSION,
            "historical_solver_status": "not_run",
            "pec_counterfactual_status": "not_run",
        }
        (staged / "scenario.yaml").write_text(
            yaml.safe_dump(scenario_payload, sort_keys=False), encoding="utf-8"
        )
        _write_json(staged / "source_manifest.json", manifest.as_dict())
        _write_json(staged / "selection.json", {
            "selected_interval": selected_interval.isoformat(),
            "selector_version": SELECTOR_VERSION,
            "score": selection.score,
            "reason": selection.reason,
            "top_candidates": _json_records(selection.top_candidates.head(5)),
        })
        diagnostics.intervals.to_parquet(staged / "diagnostics.parquet", index=False)

        historical = staged / "historical"
        historical.mkdir()
        for filename, frame in {
            "energy_price_bids.parquet": nemde.price_bids,
            "energy_volume_bids.parquet": nemde.volume_bids,
            "initial_conditions.parquet": nemde.initial_conditions,
            "uigf.parquet": nemde.uigf,
            "constraint_rhs.parquet": nemde.constraint_rhs,
            "constraint_type.parquet": nemde.constraint_type,
            "constraint_unit_lhs.parquet": nemde.constraint_unit_lhs,
            "constraint_interconnector_lhs.parquet": nemde.constraint_interconnector_lhs,
            "constraint_region_lhs.parquet": nemde.constraint_region_lhs,
        }.items():
            frame.to_parquet(historical / filename, index=False)

        actual = staged / "actual"
        actual.mkdir()
        for filename, frame in {
            "prices.parquet": tables.prices,
            "interconnectors.parquet": tables.interconnectors,
            "constraints.parquet": tables.constraints,
            "dispatch.parquet": tables.dispatch,
            "regions.parquet": tables.regions,
        }.items():
            _slice(frame, selected_interval).to_parquet(actual / filename, index=False)

        _install_frozen_tree(staged, target)
    finally:
        if staged.exists():
            shutil.rmtree(staged)
    return target
