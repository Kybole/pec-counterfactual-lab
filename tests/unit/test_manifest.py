import hashlib
import json
import subprocess
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import pytest

from pec_lab.data.manifest import (
    assert_clean_generation_inputs,
    build_source_artifact,
    build_source_manifest,
    generation_code_commit,
    sha256_file,
    write_source_manifest,
)
from pec_lab.historical.scenario_builder import _install_frozen_tree


@dataclass(frozen=True)
class FakeSpec:
    source_family: str
    filename: str
    url: str
    coverage_start: str
    coverage_end: str


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Provenance Test",
            "-c",
            "user.email=provenance@example.invalid",
            *args,
        ],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _generation_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    package = repo / "src" / "pec_lab"
    package.mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    (package / "pipeline.py").write_text("VERSION = 1\n", encoding="utf-8")
    _git(repo, "init")
    _git(repo, "add", "pyproject.toml", "src/pec_lab/pipeline.py")
    _git(repo, "commit", "-m", "add generation inputs")
    return repo


def test_sha256_file_returns_content_hash(tmp_path: Path):
    path = tmp_path / "source.zip"
    path.write_bytes(b"immutable-aemo-bytes")

    assert sha256_file(path) == hashlib.sha256(b"immutable-aemo-bytes").hexdigest()


def test_manifest_uses_relative_paths_and_serialises_deterministically(tmp_path: Path):
    raw_root = tmp_path / "data" / "raw"
    source = raw_root / "aemo" / "sample.zip"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"abc")
    spec = FakeSpec(
        source_family="AEMO MMSDM",
        filename="sample.zip",
        url="https://example.invalid/sample.zip",
        coverage_start="2024-07-01",
        coverage_end="2024-07-31",
    )

    artifact = build_source_artifact(spec, source, raw_root)
    manifest = build_source_manifest("2024-07-28-sa-scarcity", [artifact])
    target = tmp_path / "source_manifest.json"
    write_source_manifest(manifest, target)

    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["event_id"] == "2024-07-28-sa-scarcity"
    assert payload["artifacts"][0]["relative_path"] == "aemo/sample.zip"
    assert payload["artifacts"][0]["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert payload["parser_version"] == "0.1.0"
    assert payload["nempy_version"] == version("nempy")


def test_manifest_uses_no_project_commit_when_git_is_unavailable(monkeypatch):
    def unavailable_git(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("pec_lab.data.manifest.subprocess.run", unavailable_git)

    manifest = build_source_manifest("2024-07-28-sa-scarcity", [])

    assert manifest.project_commit is None


def test_manifest_records_installed_nempy_version():
    manifest = build_source_manifest("2024-07-28-sa-scarcity", [])

    assert manifest.nempy_version == version("nempy")


def test_generation_commit_resolves_root_from_nested_directory_with_spaces(tmp_path: Path):
    repo = _generation_repo(tmp_path, "repo with spaces")

    assert generation_code_commit(repo / "src" / "pec_lab") == _git(
        repo, "rev-parse", "HEAD"
    )


def test_clean_generation_check_detects_dirty_input_from_nested_directory(tmp_path: Path):
    repo = _generation_repo(tmp_path)
    (repo / "src" / "pec_lab" / "pipeline.py").write_text(
        "VERSION = 2\n", encoding="utf-8"
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        assert_clean_generation_inputs(repo / "src" / "pec_lab")


def test_generation_commit_fails_closed_when_git_cannot_resolve_repository(tmp_path: Path):
    with pytest.raises(RuntimeError, match="Git repository"):
        generation_code_commit(tmp_path)


def test_generation_commit_fails_closed_when_git_disappears_after_root_probe(
    tmp_path: Path, monkeypatch
):
    repo = _generation_repo(tmp_path)

    def root_then_unavailable(start: Path, *args: str):
        if args == ("rev-parse", "--show-toplevel"):
            return subprocess.CompletedProcess(args, 0, stdout=str(repo), stderr="")
        return None

    monkeypatch.setattr("pec_lab.data.manifest._run_git", root_then_unavailable)

    with pytest.raises(RuntimeError, match="identify the generation-code commit"):
        generation_code_commit(repo)


def test_clean_generation_check_fails_closed_when_git_disappears_after_root_probe(
    tmp_path: Path, monkeypatch
):
    repo = _generation_repo(tmp_path)

    def root_then_unavailable(start: Path, *args: str):
        if args == ("rev-parse", "--show-toplevel"):
            return subprocess.CompletedProcess(args, 0, stdout=str(repo), stderr="")
        return None

    monkeypatch.setattr("pec_lab.data.manifest._run_git", root_then_unavailable)

    with pytest.raises(RuntimeError, match="verify clean generation inputs"):
        assert_clean_generation_inputs(repo)


def test_generation_commit_is_stable_across_report_only_commit(tmp_path: Path):
    repo = _generation_repo(tmp_path)
    generation_commit = generation_code_commit(repo)

    (repo / "task-report.md").write_text("fresh evidence\n", encoding="utf-8")
    _git(repo, "add", "task-report.md")
    _git(repo, "commit", "-m", "update report")

    assert generation_code_commit(repo) == generation_commit
    assert generation_commit != _git(repo, "rev-parse", "HEAD")


def test_generation_commit_changes_when_generation_code_changes(tmp_path: Path):
    repo = _generation_repo(tmp_path)
    original = generation_code_commit(repo)

    (repo / "src" / "pec_lab" / "pipeline.py").write_text("VERSION = 2\n", encoding="utf-8")
    _git(repo, "add", "src/pec_lab/pipeline.py")
    _git(repo, "commit", "-m", "change generation code")

    assert generation_code_commit(repo) != original
    assert generation_code_commit(repo) == _git(repo, "rev-parse", "HEAD")


def test_report_only_commit_keeps_strict_frozen_tree_byte_identical(tmp_path: Path):
    repo = _generation_repo(tmp_path)
    target = tmp_path / "frozen"
    target.mkdir()
    first = build_source_manifest("event", [], repo_root=repo)
    write_source_manifest(first, target / "source_manifest.json")

    (repo / "task-report.md").write_text("fresh evidence\n", encoding="utf-8")
    _git(repo, "add", "task-report.md")
    _git(repo, "commit", "-m", "update report")
    staged = tmp_path / "staged"
    staged.mkdir()
    second = build_source_manifest("event", [], repo_root=repo)
    write_source_manifest(second, staged / "source_manifest.json")

    _install_frozen_tree(staged, target)

    assert (target / "source_manifest.json").read_bytes() == (
        staged / "source_manifest.json"
    ).read_bytes()


def test_clean_generation_check_ignores_untracked_report(tmp_path: Path):
    repo = _generation_repo(tmp_path)
    (repo / "task-report.md").write_text("uncommitted evidence\n", encoding="utf-8")

    assert_clean_generation_inputs(repo)
