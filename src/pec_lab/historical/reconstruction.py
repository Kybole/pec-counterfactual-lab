"""Orchestrates the full historical dispatch solve for a frozen scenario.

Reads the frozen ``scenario.yaml`` for the event day and selected interval,
builds (or verifiably reuses) the solver sqlite database under
``cache_root/solver/<day>/mms.db``, solves through the project
:class:`DispatchEngine` interface, and writes model outputs only into a new
``model/`` subdirectory of the scenario. The frozen fixture files are never
modified.

An existing database is reused only when its sidecar manifest proves it was
built from exactly the source zips currently on disk for the event day;
otherwise it is rebuilt and the reason is recorded in ``solve_metadata.json``.
Source zips that also appear in the scenario's frozen ``source_manifest.json``
must hash-match it, or the run fails closed (raw AEMO data is immutable).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yaml

from pec_lab.data import manifest as manifest_provenance
from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import (
    SOLVER_MMS_TABLES,
    build_solver_database,
    verify_solver_database_reuse,
)
from pec_lab.domain.results import DispatchResult, HistoricalCaseSource
from pec_lab.domain.time import NEM_TZ
from pec_lab.engine.interface import DispatchEngine
from pec_lab.engine.nempy_engine import (
    NempyDispatchEngine,
    nempy_version,
    xml_cache_file_name,
)


@dataclass(frozen=True)
class ReconstructionConfig:
    scenario_dir: Path  # scenarios/<event>/<HHMM>
    raw_root: Path = Path("data/raw")
    cache_root: Path = Path("data/cache")


_MODEL_PARQUET_FRAMES: tuple[tuple[str, str], ...] = (
    ("energy_prices.parquet", "energy_prices"),
    ("unit_dispatch.parquet", "unit_dispatch"),
    ("interconnector_flows.parquet", "interconnector_flows"),
    ("region_summary.parquet", "region_summary"),
    ("fcas_prices.parquet", "fcas_prices"),
    ("generic_constraint_sets.parquet", "generic_constraint_sets"),
)


def _default_engine() -> DispatchEngine:
    return NempyDispatchEngine()


def _read_scenario(scenario_dir: Path) -> dict:
    scenario_file = scenario_dir / "scenario.yaml"
    if not scenario_file.exists():
        raise FileNotFoundError(
            f"Not a frozen scenario directory (scenario.yaml missing): {scenario_dir}"
        )
    return yaml.safe_load(scenario_file.read_text(encoding="utf-8"))


def _source_zip_paths(event_day: date, raw_root: Path) -> dict[str, Path]:
    return {
        table: archive_path(
            mms_monthly_archive(table, event_day.year, event_day.month), raw_root
        )
        for table in SOLVER_MMS_TABLES
    }


def _assert_zips_match_frozen_manifest(
    scenario_dir: Path,
    zip_paths: dict[str, Path],
    zip_hashes: dict[str, str | None],
) -> None:
    """Fail closed when a raw zip contradicts the scenario's frozen manifest.

    Only the solver zips that also appear in the frozen ``source_manifest.json``
    (matched by filename) can be cross-checked; the Milestone-2-only tables are
    absent from the frozen manifest and are tolerated.
    """
    manifest_file = scenario_dir / "source_manifest.json"
    if not manifest_file.exists():
        return
    payload = json.loads(manifest_file.read_text(encoding="utf-8"))
    frozen_hashes = {
        artifact["filename"]: artifact["sha256"]
        for artifact in payload.get("artifacts", [])
    }
    for table, path in zip_paths.items():
        frozen_sha256 = frozen_hashes.get(path.name)
        current_sha256 = zip_hashes[table]
        if frozen_sha256 is None or current_sha256 is None:
            continue
        if current_sha256 != frozen_sha256:
            raise RuntimeError(
                f"Raw archive {path} (sha256 {current_sha256}) does not match "
                f"the frozen source manifest entry for {path.name} "
                f"(sha256 {frozen_sha256}). Raw AEMO source data is immutable; "
                "refusing to solve against a mutated archive."
            )


def _write_model_outputs(
    model_dir: Path,
    result: DispatchResult,
    case: HistoricalCaseSource,
    source_zip_hashes: dict[str, str | None],
    *,
    db_reused: bool,
    db_reuse_verification: str,
    solve_seconds: float,
) -> None:
    model_dir.mkdir(exist_ok=True)
    for filename, attribute in _MODEL_PARQUET_FRAMES:
        getattr(result, attribute).to_parquet(model_dir / filename, index=False)

    metadata = {
        "interval": case.interval_string(),
        "solver_name": result.solver_name,
        "nempy_version": nempy_version(),
        "project_commit": manifest_provenance.generation_code_commit(),
        # Always the verified current on-disk hashes: reuse requires them to
        # match the database sidecar, and a rebuild just consumed them.
        "source_zips": source_zip_hashes,
        "xml_cache_file": xml_cache_file_name(
            case.xml_cache_dir, case.interval_string()
        ),
        "over_constrained_rerun": result.over_constrained_rerun,
        "solve_seconds": solve_seconds,
        "db_reused": db_reused,
        "db_reuse_verification": db_reuse_verification,
    }
    (model_dir / "solve_metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def load_model_result(model_dir: Path) -> DispatchResult:
    """Rebuild the :class:`DispatchResult` saved by :func:`reconstruct_historical`.

    Reads the model parquet frames and ``solve_metadata.json`` from a
    scenario's ``model/`` directory, so downstream steps (validation,
    reporting) can run without re-solving.
    """
    model_dir = Path(model_dir)
    metadata_file = model_dir / "solve_metadata.json"
    if not metadata_file.exists():
        raise FileNotFoundError(
            "Not a reconstructed model directory "
            f"(solve_metadata.json missing): {model_dir}"
        )
    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    frames = {
        attribute: pd.read_parquet(model_dir / filename)
        for filename, attribute in _MODEL_PARQUET_FRAMES
    }
    interval = datetime.strptime(
        metadata["interval"], "%Y/%m/%d %H:%M:%S"
    ).replace(tzinfo=NEM_TZ)
    return DispatchResult(
        interval=interval,
        solver_name=metadata["solver_name"],
        over_constrained_rerun=metadata["over_constrained_rerun"],
        **frames,
    )


def reconstruct_historical(
    config: ReconstructionConfig, *, engine: DispatchEngine | None = None
) -> Path:
    """Solve the frozen scenario's interval and write outputs under model/.

    Returns the model output directory.
    """
    manifest_provenance.assert_clean_generation_inputs()

    scenario = _read_scenario(config.scenario_dir)
    interval = datetime.fromisoformat(scenario["selected_interval"])
    event_day = date.fromisoformat(scenario["window"]["day"])

    xml_cache_dir = config.cache_root / "nemde" / event_day.isoformat()
    xml_cache_dir.mkdir(parents=True, exist_ok=True)

    db_path = config.cache_root / "solver" / event_day.isoformat() / "mms.db"
    zip_paths = _source_zip_paths(event_day, config.raw_root)
    rebuild_reason, zip_hashes = verify_solver_database_reuse(
        db_path, zip_paths, event_day
    )
    # Cross-check the frozen manifest before any rebuild: a mutated raw zip
    # must fail loudly, never be baked into a fresh database.
    _assert_zips_match_frozen_manifest(config.scenario_dir, zip_paths, zip_hashes)
    db_reused = rebuild_reason is None
    if not db_reused:
        build_solver_database(zip_paths, db_path, event_day)

    case = HistoricalCaseSource(
        interval=interval,
        xml_cache_dir=xml_cache_dir,
        mms_db_path=db_path,
    )
    if engine is None:
        engine = _default_engine()
    started = time.perf_counter()
    result = engine.solve_historical(case)
    solve_seconds = time.perf_counter() - started

    model_dir = config.scenario_dir / "model"
    _write_model_outputs(
        model_dir,
        result,
        case,
        {path.name: zip_hashes[table] for table, path in zip_paths.items()},
        db_reused=db_reused,
        db_reuse_verification=(
            "verified" if db_reused else f"rebuilt:{rebuild_reason}"
        ),
        solve_seconds=solve_seconds,
    )
    return model_dir
