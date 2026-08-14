from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from pec_lab import __version__
from pec_lab.domain.provenance import SourceArtifact, SourceManifest

# `project_commit` identifies the latest committed generation-code state, not
# the invocation HEAD. The complete Milestone 1 package tree is intentionally
# broader than a hand-maintained import graph, and pyproject records runtime
# dependency constraints that can affect generated Parquet bytes.
GENERATION_INPUT_PATHS = ("pyproject.toml", "src/pec_lab")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_git(repo_root: Path, *args: str):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=repo_root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None


def generation_code_commit(repo_root: Path | None = None) -> str | None:
    """Return the latest commit touching the declared generation inputs."""
    root = Path.cwd() if repo_root is None else repo_root
    result = _run_git(
        root,
        "log",
        "-1",
        "--format=%H",
        "--",
        *GENERATION_INPUT_PATHS,
    )
    if result is None or result.returncode != 0:
        return None
    commit = result.stdout.strip()
    return commit or None


def assert_clean_generation_inputs(repo_root: Path | None = None) -> None:
    """Reject a real freeze when declared generation inputs have dirty bytes.

    Git-unavailable environments retain the established nullable provenance
    behavior because neither a commit nor reliable dirty-state evidence exists.
    """
    root = Path.cwd() if repo_root is None else repo_root
    result = _run_git(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
        "--",
        *GENERATION_INPUT_PATHS,
    )
    if result is None or result.returncode != 0:
        return
    dirty = result.stdout.strip()
    if dirty:
        raise RuntimeError(f"Cannot freeze with dirty generation inputs:\n{dirty}")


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


def build_source_manifest(
    event_id: str,
    artifacts: Sequence[SourceArtifact],
    *,
    repo_root: Path | None = None,
) -> SourceManifest:
    return SourceManifest(
        event_id=event_id,
        parser_version=__version__,
        project_commit=generation_code_commit(repo_root),
        artifacts=tuple(sorted(artifacts, key=lambda item: item.filename)),
    )


def write_source_manifest(manifest: SourceManifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
