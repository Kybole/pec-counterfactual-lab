"""Unit tests for the historical reconstruction orchestrator.

A fake engine returning a canned DispatchResult stands in for nempy; no
test here requires the real solver, real AEMO archives, or network access.
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
import yaml

from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import SOLVER_MMS_TABLES
from pec_lab.domain.results import DispatchResult
from pec_lab.domain.time import NEM_TZ
from pec_lab.historical.reconstruction import (
    ReconstructionConfig,
    reconstruct_historical,
)

EVENT_DAY = "2024-07-28"
SELECTED_INTERVAL = "2024-07-28T20:10:00+10:00"
# nempy's canonical NEMDE cache file name for 2024-07-28 20:10 (interval 194
# of the market day starting 04:05); matches the frozen regression fixture.
EXPECTED_XML_CACHE_FILE = "NEMSPDOutputs_2024072819400.loaded"

MODEL_PARQUET_FILES = (
    "energy_prices.parquet",
    "unit_dispatch.parquet",
    "interconnector_flows.parquet",
    "region_summary.parquet",
    "fcas_prices.parquet",
    "generic_constraint_sets.parquet",
)


def _canned_result(interval: datetime) -> DispatchResult:
    return DispatchResult(
        interval=interval,
        energy_prices=pd.DataFrame({"region": ["SA1"], "price": [12500.44]}),
        unit_dispatch=pd.DataFrame(
            {"unit": ["SAGEN1"], "service": ["energy"], "dispatch": [80.0]}
        ),
        interconnector_flows=pd.DataFrame(
            {"interconnector": ["V-SA"], "flow": [42.5]}
        ),
        region_summary=pd.DataFrame({"region": ["SA1"], "dispatch": [80.0]}),
        fcas_prices=pd.DataFrame(
            {"region": ["SA1"], "service": ["raise_6s"], "price": [1.0]}
        ),
        generic_constraint_sets=pd.DataFrame(
            {"set": ["H_TEST"], "rhs": [50.0], "type": ["LE"]}
        ),
        solver_name="fake-solver",
        over_constrained_rerun=False,
    )


class FakeEngine:
    def __init__(self):
        self.cases = []

    def solve_historical(self, case) -> DispatchResult:
        self.cases.append(case)
        return _canned_result(case.interval)


def _write_frozen_scenario(scenarios_root: Path) -> Path:
    """Minimal synthetic copy of the frozen scenario fixture layout."""
    scenario_dir = scenarios_root / "2024-07-28-sa-scarcity" / "2010"
    (scenario_dir / "historical").mkdir(parents=True)
    (scenario_dir / "actual").mkdir()
    scenario_payload = {
        "event_id": "2024-07-28-sa-scarcity",
        "window": {
            "day": EVENT_DAY,
            "start": "17:00",
            "end": "21:00",
            "timezone": "NEM UTC+10",
        },
        "selected_interval": SELECTED_INTERVAL,
        "selector_version": "v1",
        "historical_solver_status": "not_run",
        "pec_counterfactual_status": "not_run",
    }
    (scenario_dir / "scenario.yaml").write_text(
        yaml.safe_dump(scenario_payload, sort_keys=False), encoding="utf-8"
    )
    (scenario_dir / "source_manifest.json").write_text(
        '{"event_id": "2024-07-28-sa-scarcity"}\n', encoding="utf-8"
    )
    (scenario_dir / "selection.json").write_text(
        json.dumps({"selected_interval": SELECTED_INTERVAL}) + "\n",
        encoding="utf-8",
    )
    pd.DataFrame({"interval": [SELECTED_INTERVAL]}).to_parquet(
        scenario_dir / "diagnostics.parquet", index=False
    )
    pd.DataFrame({"DUID": ["SAGEN1"], "PRICEBAND1": [100.0]}).to_parquet(
        scenario_dir / "historical" / "energy_price_bids.parquet", index=False
    )
    pd.DataFrame({"region": ["SA1"], "rrp": [12500.44]}).to_parquet(
        scenario_dir / "actual" / "prices.parquet", index=False
    )
    return scenario_dir


def _snapshot_hashes(root: Path) -> dict[Path, str]:
    return {
        path.relative_to(root): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def clean_provenance(monkeypatch):
    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs", lambda: None
    )
    monkeypatch.setattr(
        "pec_lab.data.manifest.generation_code_commit", lambda: "testcommit"
    )


def test_reconstruct_reuses_db_writes_model_outputs_and_preserves_frozen_files(
    tmp_path: Path, clean_provenance
):
    scenario_dir = _write_frozen_scenario(tmp_path / "scenarios")
    cache_root = tmp_path / "cache"
    db_path = cache_root / "solver" / EVENT_DAY / "mms.db"
    db_path.parent.mkdir(parents=True)
    db_path.write_bytes(b"pre-existing solver db")
    frozen_before = _snapshot_hashes(scenario_dir)
    engine = FakeEngine()

    model_dir = reconstruct_historical(
        ReconstructionConfig(
            scenario_dir=scenario_dir,
            raw_root=tmp_path / "raw",
            cache_root=cache_root,
        ),
        engine=engine,
    )

    assert model_dir == scenario_dir / "model"
    for filename in MODEL_PARQUET_FILES:
        assert (model_dir / filename).exists(), filename
    assert pd.read_parquet(model_dir / "energy_prices.parquet")["price"].iloc[
        0
    ] == pytest.approx(12500.44)

    # Every pre-existing frozen file is byte-identical.
    frozen_after = {
        rel: digest
        for rel, digest in _snapshot_hashes(scenario_dir).items()
        if rel.parts[0] != "model"
    }
    assert frozen_after == frozen_before

    # The engine received the case described by scenario.yaml.
    [case] = engine.cases
    assert case.interval == datetime(2024, 7, 28, 20, 10, tzinfo=NEM_TZ)
    assert case.interval_string() == "2024/07/28 20:10:00"
    assert case.xml_cache_dir == cache_root / "nemde" / EVENT_DAY
    assert case.mms_db_path == db_path
    assert db_path.read_bytes() == b"pre-existing solver db"

    metadata = json.loads(
        (model_dir / "solve_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["interval"] == "2024/07/28 20:10:00"
    assert metadata["solver_name"] == "fake-solver"
    assert metadata["project_commit"] == "testcommit"
    assert metadata["over_constrained_rerun"] is False
    assert metadata["db_reused"] is True
    assert metadata["solve_seconds"] >= 0.0
    assert metadata["xml_cache_file"] == EXPECTED_XML_CACHE_FILE
    from importlib.metadata import version

    assert metadata["nempy_version"] == version("nempy")
    # DB reused without the raw zips present: provenance records the
    # expected archive names with null hashes rather than inventing them.
    expected_zip_names = {
        mms_monthly_archive(table, 2024, 7).filename
        for table in SOLVER_MMS_TABLES
    }
    assert set(metadata["source_zips"]) == expected_zip_names
    assert all(value is None for value in metadata["source_zips"].values())


def test_reconstruct_builds_db_from_raw_zips_when_missing(
    tmp_path: Path, monkeypatch, clean_provenance
):
    scenario_dir = _write_frozen_scenario(tmp_path / "scenarios")
    raw_root = tmp_path / "raw"
    cache_root = tmp_path / "cache"
    zip_bytes = {}
    for table in SOLVER_MMS_TABLES:
        path = archive_path(mms_monthly_archive(table, 2024, 7), raw_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = f"zip-for-{table}".encode()
        path.write_bytes(payload)
        zip_bytes[path.name] = payload
    build_calls = []

    def fake_build(zip_paths, db_path, event_day):
        build_calls.append((zip_paths, Path(db_path), event_day))
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(db_path).write_bytes(b"built db")
        return Path(db_path)

    monkeypatch.setattr(
        "pec_lab.historical.reconstruction.build_solver_database", fake_build
    )
    engine = FakeEngine()

    model_dir = reconstruct_historical(
        ReconstructionConfig(
            scenario_dir=scenario_dir, raw_root=raw_root, cache_root=cache_root
        ),
        engine=engine,
    )

    [(zip_paths, db_path, event_day)] = build_calls
    assert set(zip_paths) == set(SOLVER_MMS_TABLES)
    assert db_path == cache_root / "solver" / EVENT_DAY / "mms.db"
    assert event_day.isoformat() == EVENT_DAY
    [case] = engine.cases
    assert case.mms_db_path == db_path

    metadata = json.loads(
        (model_dir / "solve_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["db_reused"] is False
    assert metadata["source_zips"] == {
        name: hashlib.sha256(payload).hexdigest()
        for name, payload in zip_bytes.items()
    }


def test_reconstruct_rejects_dirty_generation_inputs_before_any_output(
    tmp_path: Path, monkeypatch
):
    scenario_dir = _write_frozen_scenario(tmp_path / "scenarios")

    def reject_dirty_inputs():
        raise RuntimeError("Cannot freeze with dirty generation inputs")

    class EngineMustNotRun:
        def solve_historical(self, case):
            raise AssertionError("dirty generation inputs must fail before solving")

    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs",
        reject_dirty_inputs,
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        reconstruct_historical(
            ReconstructionConfig(
                scenario_dir=scenario_dir,
                raw_root=tmp_path / "raw",
                cache_root=tmp_path / "cache",
            ),
            engine=EngineMustNotRun(),
        )

    assert not (scenario_dir / "model").exists()


def test_reconstruct_requires_a_frozen_scenario_directory(
    tmp_path: Path, clean_provenance
):
    with pytest.raises(FileNotFoundError, match="scenario.yaml"):
        reconstruct_historical(
            ReconstructionConfig(
                scenario_dir=tmp_path / "not-a-scenario",
                raw_root=tmp_path / "raw",
                cache_root=tmp_path / "cache",
            ),
            engine=FakeEngine(),
        )
