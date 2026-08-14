import subprocess
import sys
from pathlib import Path

import pytest

from pec_lab.cli.prepare_event import main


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


@pytest.mark.parametrize("dirty_state", ["staged", "unstaged", "untracked"])
def test_cli_rejects_dirty_generation_inputs_before_freezing(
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

    def preparation_must_not_start(*args, **kwargs):
        raise AssertionError("dirty generation inputs must fail before preparation")

    monkeypatch.chdir(repo)
    monkeypatch.setattr("pec_lab.cli.prepare_event.prepare_event", preparation_must_not_start)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prepare-event",
            "--date",
            "2024-07-28",
            "--event-id",
            "2024-07-28-sa-scarcity",
        ],
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        main()
