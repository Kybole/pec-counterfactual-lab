"""Integration tests for the reconstruct CLI, mirroring the prepare_event
CLI tests: dirty-generation-input rejection plus an offline happy path with
a fake engine substituted for the nempy default."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

from pec_lab.cli.reconstruct import main
from pec_lab.data.catalog import mms_monthly_archive
from pec_lab.data.download import archive_path
from pec_lab.data.mms_db import SOLVER_MMS_TABLES, solver_db_manifest_path
from pec_lab.domain.results import DispatchResult

EVENT_DAY = "2024-07-28"
SELECTED_INTERVAL = "2024-07-28T20:10:00+10:00"


def _install_verified_solver_db(raw_root: Path, db_path: Path) -> None:
    """A reusable DB now requires the raw zips plus a matching sidecar."""
    source_zips = {}
    for table in SOLVER_MMS_TABLES:
        path = archive_path(mms_monthly_archive(table, 2024, 7), raw_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = f"zip-for-{table}".encode()
        path.write_bytes(payload)
        source_zips[table] = {
            "filename": path.name,
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.write_bytes(b"solver db")
    solver_db_manifest_path(db_path).write_text(
        json.dumps(
            {
                "event_day": EVENT_DAY,
                "generation_code_commit": "sidecarcommit",
                "nempy_version": "3.0.3",
                "solver_mms_tables": list(SOLVER_MMS_TABLES),
                "source_zips": source_zips,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _git(repo: Path, *args: str) -> None:
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=CLI Test",
            "-c",
            "user.email=cli@example.invalid",
            *args,
        ],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def _generation_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    package = repo / "src" / "pec_lab"
    package.mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    (package / "pipeline.py").write_text("VERSION = 1\n", encoding="utf-8")
    _git(repo, "init")
    _git(repo, "add", "pyproject.toml", "src/pec_lab/pipeline.py")
    _git(repo, "commit", "-m", "add generation inputs")
    return repo


def _write_frozen_scenario(scenarios_root: Path) -> Path:
    scenario_dir = scenarios_root / "2024-07-28-sa-scarcity" / "2010"
    scenario_dir.mkdir(parents=True)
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
    return scenario_dir


class FakeEngine:
    def solve_historical(self, case) -> DispatchResult:
        frame = pd.DataFrame({"region": ["SA1"], "price": [12500.44]})
        return DispatchResult(
            interval=case.interval,
            energy_prices=frame,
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


@pytest.mark.parametrize("dirty_state", ["staged", "unstaged", "untracked"])
def test_cli_rejects_dirty_generation_inputs_before_reconstructing(
    tmp_path: Path, monkeypatch, dirty_state: str
):
    repo = _generation_repo(tmp_path)
    pipeline = repo / "src" / "pec_lab" / "pipeline.py"
    if dirty_state == "untracked":
        (pipeline.parent / "new_input.py").write_text("NEW = True\n", encoding="utf-8")
    else:
        pipeline.write_text("VERSION = 2\n", encoding="utf-8")
        if dirty_state == "staged":
            _git(repo, "add", "src/pec_lab/pipeline.py")

    def reconstruction_must_not_start(*args, **kwargs):
        raise AssertionError("dirty generation inputs must fail before reconstruction")

    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        "pec_lab.cli.reconstruct.reconstruct_historical",
        reconstruction_must_not_start,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "reconstruct",
            "--scenario",
            "scenarios/2024-07-28-sa-scarcity/2010",
        ],
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        main()


def test_cli_reconstructs_scenario_offline_with_substituted_engine(
    tmp_path: Path, monkeypatch, capsys
):
    scenario_dir = _write_frozen_scenario(tmp_path / "scenarios")
    raw_root = tmp_path / "data" / "raw"
    cache_root = tmp_path / "data" / "cache"
    db_path = cache_root / "solver" / EVENT_DAY / "mms.db"
    _install_verified_solver_db(raw_root, db_path)

    monkeypatch.setattr(
        "pec_lab.cli.reconstruct.assert_clean_generation_inputs", lambda: None
    )
    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs", lambda: None
    )
    monkeypatch.setattr(
        "pec_lab.historical.reconstruction._default_engine", FakeEngine
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "reconstruct",
            "--scenario",
            str(scenario_dir),
            "--raw-root",
            str(raw_root),
            "--cache-root",
            str(cache_root),
        ],
    )

    assert main() == 0

    model_dir = scenario_dir / "model"
    assert (model_dir / "energy_prices.parquet").exists()
    metadata = json.loads(
        (model_dir / "solve_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["interval"] == "2024/07/28 20:10:00"
    assert metadata["solver_name"] == "fake-solver"
    assert metadata["db_reused"] is True
    assert metadata["db_reuse_verification"] == "verified"
    output = capsys.readouterr().out
    assert str(model_dir) in output
    assert "fake-solver" in output
