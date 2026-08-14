from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from subprocess import CompletedProcess
from typing import Sequence

from pec_lab import __version__
from pec_lab.domain.provenance import SourceArtifact, SourceManifest

# `project_commit` identifies the latest committed generation-code state, not
# the invocation HEAD. The complete Milestone 1 package tree is intentionally
# broader than a hand-maintained import graph, and pyproject records runtime
# dependency constraints that can affect generated Parquet bytes.
GENERATION_INPUT_PATHS = ("pyproject.toml", "src/pec_lab")
GENERATION_INPUT_PATHSPECS = tuple(f":(top){path}" for path in GENERATION_INPUT_PATHS)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_git(repo_root: Path, *args: str) -> CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=repo_root,
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"Cannot execute Git: {exc}") from exc


def _git_repository_root(start: Path) -> Path | None:
    result = _run_git(start, "rev-parse", "--show-toplevel")
    if result is None:
        return None
    if result.returncode != 0:
        detail = result.stderr.strip() or "unknown Git error"
        raise RuntimeError(f"Cannot resolve Git repository: {detail}")
    root = result.stdout.strip()
    if not root:
        raise RuntimeError("Cannot resolve Git repository: empty repository root")
    return Path(root)


def _require_git_result(
    result: CompletedProcess[str] | None,
    operation: str,
) -> CompletedProcess[str]:
    if result is None:
        raise RuntimeError(f"Cannot {operation}: Git became unavailable")
    if result.returncode != 0:
        detail = result.stderr.strip() or "unknown Git error"
        raise RuntimeError(f"Cannot {operation}: {detail}")
    return result


def generation_code_commit(repo_root: Path | None = None) -> str | None:
    """Return the latest commit touching the declared generation inputs."""
    start = Path.cwd() if repo_root is None else repo_root
    root = _git_repository_root(start)
    if root is None:
        return None
    result = _require_git_result(
        _run_git(
            root,
            "log",
            "-1",
            "--format=%H",
            "--",
            *GENERATION_INPUT_PATHSPECS,
        ),
        "identify the generation-code commit",
    )
    commit = result.stdout.strip()
    if not commit:
        raise RuntimeError("Cannot identify the generation-code commit: no matching commit")
    return commit


def assert_clean_generation_inputs(repo_root: Path | None = None) -> None:
    """Reject a real freeze when declared generation inputs have dirty bytes.

    Git-unavailable environments retain the established nullable provenance
    behavior because neither a commit nor reliable dirty-state evidence exists.
    """
    start = Path.cwd() if repo_root is None else repo_root
    root = _git_repository_root(start)
    if root is None:
        return
    result = _require_git_result(
        _run_git(
            root,
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
            "--",
            *GENERATION_INPUT_PATHSPECS,
        ),
        "verify clean generation inputs",
    )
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
        nempy_version=version("nempy"),
        project_commit=generation_code_commit(repo_root),
        artifacts=tuple(sorted(artifacts, key=lambda item: item.filename)),
    )


def write_source_manifest(manifest: SourceManifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
