from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from pec_lab import __version__
from pec_lab.domain.provenance import SourceArtifact, SourceManifest


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def build_source_artifact(spec, path: Path, raw_root: Path) -> SourceArtifact:
    stat = path.stat()
    return SourceArtifact(
        source_family=spec.source_family,
        filename=spec.filename,
        url=spec.url,
        relative_path=path.relative_to(raw_root).as_posix(),
        sha256=sha256_file(path),
        size_bytes=stat.st_size,
        coverage_start=spec.coverage_start,
        coverage_end=spec.coverage_end,
        downloaded_at_utc=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
    )


def build_source_manifest(event_id: str, artifacts: Sequence[SourceArtifact]) -> SourceManifest:
    return SourceManifest(
        event_id=event_id,
        parser_version=__version__,
        project_commit=_git_commit(),
        artifacts=tuple(sorted(artifacts, key=lambda item: item.filename)),
    )


def write_source_manifest(manifest: SourceManifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
