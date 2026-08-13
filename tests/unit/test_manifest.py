import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pec_lab.data.manifest import (
    build_source_artifact,
    build_source_manifest,
    sha256_file,
    write_source_manifest,
)


@dataclass(frozen=True)
class FakeSpec:
    source_family: str
    filename: str
    url: str
    coverage_start: str
    coverage_end: str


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


def test_manifest_uses_no_project_commit_when_git_is_unavailable(monkeypatch):
    def unavailable_git(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("pec_lab.data.manifest.subprocess.run", unavailable_git)

    manifest = build_source_manifest("2024-07-28-sa-scarcity", [])

    assert manifest.project_commit is None
