# Milestone 1 Event Ingestion & Interval Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reproducible, source-backed pipeline that prepares the 28 July 2024 SA scarcity event (17:00–21:00 NEM time), scores the five-minute intervals for diagnostic value, selects one interval deterministically, and freezes a compact scenario fixture for Milestone 2 historical reconstruction.

**Architecture:** Milestone 1 stops before optimisation. AEMO NEMDE and selected MMSDM archives are downloaded into immutable raw storage, parsed through project-owned adapters, normalised into event-level canonical data, enriched with interval-specific NEMDE bids/constraint inputs through a thin Nempy XML reader, scored by a deterministic event selector, and written into a frozen scenario fixture with source provenance. The pipeline is testable offline through injected download/NEMDE-reader boundaries; the real-AEMO smoke run is an explicit acceptance step, not a routine CI dependency.

**Tech Stack:** Python 3.11; pandas; PyArrow/Parquet; PyYAML; Nempy 3.x; Python standard-library `urllib`, `zipfile`, `csv`, `hashlib`, `argparse`; pytest.

## Global Constraints

- Read `SPEC.md`, `AGENTS.md`, and `docs/superpowers/specs/2026-08-13-pec-counterfactual-lab-design.md` before implementation.
- Python 3.11 is the preferred initial target; verify the local environment before enforcing it in CI.
- Use Nempy as a dependency only behind project-owned adapters; do not scatter direct Nempy calls outside `src/pec_lab/data/nemde.py` during Milestone 1.
- `data/raw/` is immutable. Never edit AEMO source bytes after download.
- Large AEMO archives and extraction caches are not committed to Git.
- Do not implement a dispatch solver, PEC overlay, counterfactual RRP, FastAPI service, React frontend, or dashboard in this milestone.
- Do not introduce heuristic regional pricing logic.
- NEM dispatch timestamps in this milestone are treated as fixed UTC+10 market time and stored as timezone-aware datetimes with the project-owned `NEM_TZ` constant.
- The 28 July 2024 event window is inclusive from 17:00 through 21:00 NEM time, giving 49 five-minute period-ending timestamps.
- The interval selector is deterministic: same source data + same selector version must produce the same selected interval.
- High-price bid exposure is a diagnostic ranking feature only; it must not be labelled as a reconstructed marginal-price calculation.
- Every source artifact written to the raw store must record filename, source URL, byte count, SHA-256, coverage, download timestamp, parser version, and project commit when available.
- All feature and bug-fix tasks follow TDD: failing test → confirm failure → minimum implementation → focused tests → broader affected tests → commit.

## Primary source contracts used by this plan

Use these source families and filename patterns; do not discover alternate mirrors at runtime:

```text
NEMDE daily archive:
https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/NEMDE/{YYYY}/NEMDE_{YYYY_MM}/NEMDE_Market_Data/NEMDE_Files/NemSpdOutputs_{YYYYMMDD}_loaded.zip

MMSDM monthly table archive:
https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/MMSDM/{YYYY}/MMSDM_{YYYY_MM}/MMSDM_Historical_Data_SQLLoader/DATA/PUBLIC_DVD_{TABLE}_{YYYYMM}010000.zip
```

Milestone 1 MMSDM tables:

```text
DISPATCHPRICE
DISPATCHINTERCONNECTORRES
DISPATCHCONSTRAINT
DISPATCHLOAD
DISPATCHREGIONSUM
DUDETAILSUMMARY
INTERCONNECTOR
```

AEMO defines positive `MWFLOW` as flow from the `FROMREGION` in the `INTERCONNECTOR` table. For interval diagnostics, directional headroom is calculated from the absolute magnitude of the relevant direction's `EXPORTLIMIT` or `IMPORTLIMIT`; it is not used as a replacement for constraint analysis.

---

## File structure after Milestone 1

```text
pec-counterfactual-lab/
├── .gitignore
├── README.md
├── pyproject.toml
├── src/
│   └── pec_lab/
│       ├── __init__.py
│       ├── cli/
│       │   ├── __init__.py
│       │   └── prepare_event.py
│       ├── data/
│       │   ├── __init__.py
│       │   ├── catalog.py
│       │   ├── download.py
│       │   ├── manifest.py
│       │   ├── mms.py
│       │   └── nemde.py
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── provenance.py
│       │   └── time.py
│       └── historical/
│           ├── __init__.py
│           ├── diagnostics.py
│           ├── event_loader.py
│           ├── interval_selector.py
│           └── scenario_builder.py
├── data/
│   ├── raw/.gitkeep
│   ├── canonical/.gitkeep
│   └── cache/.gitkeep
├── scenarios/.gitkeep
└── tests/
    ├── fixtures/
    │   ├── mms/
    │   └── nemde/
    ├── integration/
    │   └── test_prepare_event_pipeline.py
    └── unit/
        ├── test_catalog.py
        ├── test_diagnostics.py
        ├── test_download.py
        ├── test_interval_selector.py
        ├── test_manifest.py
        ├── test_mms.py
        ├── test_nemde.py
        ├── test_scenario_builder.py
        └── test_time.py
```

## Interfaces locked by this plan

These signatures are shared contracts between tasks. Keep names and types consistent.

```python
# src/pec_lab/domain/time.py
NEM_TZ: datetime.tzinfo

@dataclass(frozen=True)
class EventWindow:
    day: datetime.date
    start: datetime.time
    end: datetime.time

    def intervals(self) -> tuple[datetime.datetime, ...]: ...


def parse_hhmm(value: str) -> datetime.time: ...


# src/pec_lab/domain/provenance.py
@dataclass(frozen=True)
class SourceArtifact:
    source_family: str
    filename: str
    url: str
    relative_path: str
    sha256: str
    size_bytes: int
    coverage_start: str
    coverage_end: str
    downloaded_at_utc: str

@dataclass(frozen=True)
class SourceManifest:
    event_id: str
    parser_version: str
    project_commit: str | None
    artifacts: tuple[SourceArtifact, ...]


# src/pec_lab/data/catalog.py
@dataclass(frozen=True)
class ArchiveSpec:
    source_family: str
    filename: str
    url: str
    coverage_start: str
    coverage_end: str


def nemde_daily_archive(day: datetime.date) -> ArchiveSpec: ...
def mms_monthly_archive(table: str, year: int, month: int) -> ArchiveSpec: ...
def milestone1_archive_specs(day: datetime.date) -> tuple[ArchiveSpec, ...]: ...


# src/pec_lab/data/download.py
def archive_path(spec: ArchiveSpec, raw_root: pathlib.Path) -> pathlib.Path: ...
def download_immutable(spec: ArchiveSpec, raw_root: pathlib.Path) -> pathlib.Path: ...


# src/pec_lab/data/manifest.py
def sha256_file(path: pathlib.Path) -> str: ...
def build_source_artifact(spec: ArchiveSpec, path: pathlib.Path, raw_root: pathlib.Path) -> SourceArtifact: ...
def build_source_manifest(event_id: str, artifacts: Sequence[SourceArtifact]) -> SourceManifest: ...
def write_source_manifest(manifest: SourceManifest, path: pathlib.Path) -> None: ...


# src/pec_lab/data/mms.py
@dataclass(frozen=True)
class EventTables:
    prices: pandas.DataFrame
    interconnectors: pandas.DataFrame
    constraints: pandas.DataFrame
    dispatch: pandas.DataFrame
    regions: pandas.DataFrame
    duid_regions: pandas.DataFrame
    interconnector_definitions: pandas.DataFrame


def parse_mms_zip(path: pathlib.Path, table_name: str) -> pandas.DataFrame: ...
def load_event_tables(paths_by_table: Mapping[str, pathlib.Path], window: EventWindow) -> EventTables: ...


# src/pec_lab/data/nemde.py
@dataclass(frozen=True)
class NemdeIntervalData:
    interval: datetime.datetime
    price_bids: pandas.DataFrame
    volume_bids: pandas.DataFrame
    initial_conditions: pandas.DataFrame
    uigf: pandas.DataFrame
    constraint_rhs: pandas.DataFrame
    constraint_type: pandas.DataFrame
    constraint_unit_lhs: pandas.DataFrame
    constraint_interconnector_lhs: pandas.DataFrame
    constraint_region_lhs: pandas.DataFrame


def extract_nemde_loaded_files(archive_path: pathlib.Path, cache_dir: pathlib.Path) -> tuple[pathlib.Path, ...]: ...

class NemdeIntervalReader:
    def __init__(self, cache_dir: pathlib.Path, manager: object | None = None): ...
    def read(self, interval: datetime.datetime) -> NemdeIntervalData: ...


# src/pec_lab/historical/diagnostics.py
@dataclass(frozen=True)
class EventDiagnostics:
    intervals: pandas.DataFrame


def directional_headroom_mw(flow_mw: float, export_limit_mw: float, import_limit_mw: float) -> float: ...
def build_event_diagnostics(window: EventWindow, tables: EventTables, nemde_reader: NemdeIntervalReader, high_price_threshold: float = 1000.0) -> EventDiagnostics: ...


# src/pec_lab/historical/interval_selector.py
SELECTOR_VERSION = "v1"
SELECTOR_WEIGHTS: Mapping[str, float]

@dataclass(frozen=True)
class SelectionResult:
    selected_interval: datetime.datetime
    score: float
    top_candidates: pandas.DataFrame
    reason: str


def select_diagnostic_interval(diagnostics: EventDiagnostics) -> SelectionResult: ...


# src/pec_lab/historical/scenario_builder.py
def write_scenario_fixture(
    event_id: str,
    window: EventWindow,
    selection: SelectionResult,
    diagnostics: EventDiagnostics,
    tables: EventTables,
    nemde_interval: NemdeIntervalData,
    manifest: SourceManifest,
    scenarios_root: pathlib.Path,
) -> pathlib.Path: ...


# src/pec_lab/historical/event_loader.py
@dataclass(frozen=True)
class PrepareEventConfig:
    event_id: str
    window: EventWindow
    raw_root: pathlib.Path
    cache_root: pathlib.Path
    scenarios_root: pathlib.Path
    allow_download: bool = True


def prepare_event(config: PrepareEventConfig) -> pathlib.Path: ...
```

---

### Task 1: Bootstrap the Python package and NEM-time domain model

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `README.md`
- Create: `src/pec_lab/__init__.py`
- Create: `src/pec_lab/domain/__init__.py`
- Create: `src/pec_lab/domain/time.py`
- Create: `src/pec_lab/cli/__init__.py`
- Create: `src/pec_lab/data/__init__.py`
- Create: `src/pec_lab/historical/__init__.py`
- Create: `tests/unit/test_time.py`
- Create: `data/raw/.gitkeep`
- Create: `data/canonical/.gitkeep`
- Create: `data/cache/.gitkeep`
- Create: `scenarios/.gitkeep`

**Interfaces:**
- Consumes: approved `SPEC.md` and `AGENTS.md` only.
- Produces: `NEM_TZ`, `EventWindow`, and `parse_hhmm()` exactly as specified in the shared interfaces.

- [ ] **Step 0: Confirm or initialise the Git repository before any commit-based task**

Run from the project root containing `SPEC.md` and `AGENTS.md`:

```bash
test -f SPEC.md && test -f AGENTS.md
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git init
fi
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  git add SPEC.md AGENTS.md docs/superpowers/specs docs/superpowers/plans
  git commit -m "docs: establish PEC lab baseline"
fi
```

Expected: `git rev-parse --is-inside-work-tree` succeeds and the approved design/spec/plan are present in repository history. Do not configure or push a remote as part of this milestone unless the user explicitly requests it.

- [ ] **Step 1: Create package metadata with only Milestone 1 dependencies**

Create `pyproject.toml`:

```toml
[build-system]
requires = ["setuptools>=75"]
build-backend = "setuptools.build_meta"

[project]
name = "pec-counterfactual-lab"
version = "0.1.0"
description = "Source-backed NEM historical reconstruction and Project EnergyConnect counterfactual research tools"
requires-python = ">=3.11,<3.12"
dependencies = [
  "nempy>=3.0,<4",
  "pandas>=2.2,<3",
  "pyarrow>=17",
  "PyYAML>=6.0,<7",
]

[project.optional-dependencies]
dev = [
  "pytest>=8,<9",
  "pytest-cov>=5,<7",
]

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra"
markers = [
  "real_aemo: requires live AEMO/NEMWeb access and downloads real market data",
]
```

Create `.gitignore`:

```gitignore
.venv/
__pycache__/
.pytest_cache/
.coverage
htmlcov/
*.pyc
*.pyo
*.egg-info/

data/raw/*
!data/raw/.gitkeep
data/cache/*
!data/cache/.gitkeep
data/canonical/*
!data/canonical/.gitkeep

# Scenario definitions and compact selected-interval fixtures are committed;
# no blanket scenarios/ ignore rule.
```

- [ ] **Step 2: Create the failing NEM-time tests**

Create `tests/unit/test_time.py`:

```python
from datetime import date, timedelta

import pytest

from pec_lab.domain.time import EventWindow, NEM_TZ, parse_hhmm


def test_event_window_returns_49_inclusive_five_minute_intervals():
    window = EventWindow(
        day=date(2024, 7, 28),
        start=parse_hhmm("17:00"),
        end=parse_hhmm("21:00"),
    )

    intervals = window.intervals()

    assert len(intervals) == 49
    assert intervals[0].strftime("%Y-%m-%d %H:%M") == "2024-07-28 17:00"
    assert intervals[-1].strftime("%Y-%m-%d %H:%M") == "2024-07-28 21:00"
    assert all(interval.utcoffset() == timedelta(hours=10) for interval in intervals)


def test_event_window_rejects_non_five_minute_boundaries():
    with pytest.raises(ValueError, match="five-minute"):
        EventWindow(
            day=date(2024, 7, 28),
            start=parse_hhmm("17:02"),
            end=parse_hhmm("21:00"),
        )
```

- [ ] **Step 3: Run the tests and confirm they fail because the module does not exist**

Run:

```bash
python -m pytest tests/unit/test_time.py -v
```

Expected: collection fails with `ModuleNotFoundError: No module named 'pec_lab'` or `No module named 'pec_lab.domain.time'`.

- [ ] **Step 4: Implement the minimum NEM-time domain model**

Create `src/pec_lab/domain/time.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

NEM_TZ = timezone(timedelta(hours=10), name="NEM")
FIVE_MINUTES = timedelta(minutes=5)


def parse_hhmm(value: str) -> time:
    parsed = datetime.strptime(value, "%H:%M").time()
    if parsed.minute % 5 != 0 or parsed.second != 0:
        raise ValueError("NEM event boundaries must fall on five-minute boundaries")
    return parsed


@dataclass(frozen=True)
class EventWindow:
    day: date
    start: time
    end: time

    def __post_init__(self) -> None:
        if self.start.minute % 5 != 0 or self.end.minute % 5 != 0:
            raise ValueError("NEM event boundaries must fall on five-minute boundaries")
        if self.end < self.start:
            raise ValueError("EventWindow end must not precede start")

    def intervals(self) -> tuple[datetime, ...]:
        current = datetime.combine(self.day, self.start, tzinfo=NEM_TZ)
        end = datetime.combine(self.day, self.end, tzinfo=NEM_TZ)
        values: list[datetime] = []
        while current <= end:
            values.append(current)
            current += FIVE_MINUTES
        return tuple(values)
```

Create the package `__init__.py` files as empty files, except `src/pec_lab/__init__.py`:

```python
__version__ = "0.1.0"
```

- [ ] **Step 5: Install the editable package and run focused tests**

Run:

```bash
python -m pip install -e ".[dev]"
python -m pytest tests/unit/test_time.py -v
```

Expected: `2 passed`.

- [ ] **Step 6: Create the minimal README and storage directories**

Create `README.md`:

```markdown
# PEC Counterfactual Lab

PEC Counterfactual Lab reconstructs selected historical National Electricity Market dispatch intervals from public AEMO data before testing Project EnergyConnect counterfactuals.

Milestone 1 prepares the 28 July 2024 SA scarcity event from 17:00–21:00 NEM time, selects a diagnostic five-minute interval, and freezes a reproducible scenario fixture. It does not solve a PEC counterfactual.

See `SPEC.md`, `AGENTS.md`, and `docs/superpowers/plans/` before implementation work.
```

Create the `.gitkeep` files listed above.

- [ ] **Step 7: Run the package tests and commit**

Run:

```bash
python -m pytest tests/unit/test_time.py -v
```

Expected: PASS.

Commit:

```bash
git add pyproject.toml .gitignore README.md src tests/unit/test_time.py data scenarios
git commit -m "chore: bootstrap PEC lab milestone one"
```

---

### Task 2: Add source provenance, checksums, and immutable manifest writing

**Files:**
- Create: `src/pec_lab/domain/provenance.py`
- Create: `src/pec_lab/data/manifest.py`
- Create: `tests/unit/test_manifest.py`

**Interfaces:**
- Consumes: `ArchiveSpec` from Task 3 at runtime, but tests may use a minimal object exposing the same attributes.
- Produces: `SourceArtifact`, `SourceManifest`, `sha256_file()`, `build_source_artifact()`, `build_source_manifest()`, `write_source_manifest()`.

- [ ] **Step 1: Write the failing provenance tests**

Create `tests/unit/test_manifest.py`:

```python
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
```

- [ ] **Step 2: Run the tests and confirm the missing modules fail**

Run:

```bash
python -m pytest tests/unit/test_manifest.py -v
```

Expected: FAIL during import of `pec_lab.data.manifest` or `pec_lab.domain.provenance`.

- [ ] **Step 3: Implement immutable provenance dataclasses and manifest utilities**

Create `src/pec_lab/domain/provenance.py`:

```python
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SourceArtifact:
    source_family: str
    filename: str
    url: str
    relative_path: str
    sha256: str
    size_bytes: int
    coverage_start: str
    coverage_end: str
    downloaded_at_utc: str


@dataclass(frozen=True)
class SourceManifest:
    event_id: str
    parser_version: str
    project_commit: str | None
    artifacts: tuple[SourceArtifact, ...]

    def as_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "parser_version": self.parser_version,
            "project_commit": self.project_commit,
            "artifacts": [asdict(item) for item in self.artifacts],
        }
```

Create `src/pec_lab/data/manifest.py`:

```python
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
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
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
```

- [ ] **Step 4: Run the focused tests**

Run:

```bash
python -m pytest tests/unit/test_manifest.py -v
```

Expected: `2 passed`.

- [ ] **Step 5: Commit provenance support**

```bash
git add src/pec_lab/domain/provenance.py src/pec_lab/data/manifest.py tests/unit/test_manifest.py
git commit -m "feat: add source provenance manifests"
```

---

### Task 3: Add the AEMO archive catalogue and immutable downloader

**Files:**
- Create: `src/pec_lab/data/catalog.py`
- Create: `src/pec_lab/data/download.py`
- Create: `tests/unit/test_catalog.py`
- Create: `tests/unit/test_download.py`

**Interfaces:**
- Consumes: Python `date`, source roots.
- Produces: `ArchiveSpec`, `nemde_daily_archive()`, `mms_monthly_archive()`, `milestone1_archive_specs()`, `archive_path()`, `download_immutable()`.

**Approved publication amendment after Task 3 breaker review:**

The immutable raw-cache publication contract is clarified as follows:

- download completely into a unique temporary file in the same raw-cache directory/filesystem as the final target;
- close/finish the staged file before publication;
- publish with `os.link(staged_path, target_path)` as the atomic no-clobber operation;
- do not use a pre-publication `target.exists()` check as the concurrency control mechanism;
- if `os.link()` succeeds, unlink the temporary pathname and never modify the published target afterward;
- if `os.link()` fails because the destination already exists, compare the existing target checksum/content with the completed staged artifact; accept the existing immutable artifact only when identical, otherwise raise an explicit raw-cache conflict error while preserving the existing target unchanged;
- if hard-link publication is unsupported or fails for any reason other than destination-exists, fail closed with an explicit publication error;
- do not fall back to `os.replace`, ordinary rename with platform-dependent overwrite semantics, copy-to-target publication, file-locking libraries, platform-specific rename syscalls, or a generalized storage abstraction in Milestone 1.

- [ ] **Step 1: Write exact URL-construction tests**

Create `tests/unit/test_catalog.py`:

```python
from datetime import date

from pec_lab.data.catalog import milestone1_archive_specs, nemde_daily_archive


def test_nemde_daily_archive_matches_aemo_july_2024_path():
    spec = nemde_daily_archive(date(2024, 7, 28))

    assert spec.filename == "NemSpdOutputs_20240728_loaded.zip"
    assert spec.url == (
        "https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/"
        "NEMDE/2024/NEMDE_2024_07/NEMDE_Market_Data/NEMDE_Files/"
        "NemSpdOutputs_20240728_loaded.zip"
    )
    assert spec.coverage_start == "2024-07-28"
    assert spec.coverage_end == "2024-07-28"


def test_milestone1_catalog_contains_only_required_sources():
    specs = milestone1_archive_specs(date(2024, 7, 28))
    filenames = {spec.filename for spec in specs}

    assert "NemSpdOutputs_20240728_loaded.zip" in filenames
    assert "PUBLIC_DVD_DISPATCHPRICE_202407010000.zip" in filenames
    assert "PUBLIC_DVD_DISPATCHINTERCONNECTORRES_202407010000.zip" in filenames
    assert "PUBLIC_DVD_DISPATCHCONSTRAINT_202407010000.zip" in filenames
    assert "PUBLIC_DVD_DISPATCHLOAD_202407010000.zip" in filenames
    assert "PUBLIC_DVD_DISPATCHREGIONSUM_202407010000.zip" in filenames
    assert "PUBLIC_DVD_DUDETAILSUMMARY_202407010000.zip" in filenames
    assert "PUBLIC_DVD_INTERCONNECTOR_202407010000.zip" in filenames
    assert len(specs) == 8
```

- [ ] **Step 2: Write failing downloader immutability tests**

Create `tests/unit/test_download.py`:

```python
from pathlib import Path

import pytest

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.download import archive_path, download_immutable


def test_existing_raw_file_is_reused_without_overwrite(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO MMSDM",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-01",
        coverage_end="2024-07-31",
    )
    target = tmp_path / "aemo" / "mmsdm" / "2024-07" / "source.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original")

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be called for an existing immutable source")

    monkeypatch.setattr("pec_lab.data.download.urlopen", fail_urlopen)

    assert archive_path(spec, tmp_path) == target
    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"original"


def test_partial_download_is_removed_on_failure(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )

    class BrokenResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size):
            raise OSError("network interrupted")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: BrokenResponse())

    with pytest.raises(OSError, match="network interrupted"):
        download_immutable(spec, tmp_path)

    assert not list(tmp_path.rglob("*.part"))
```

- [ ] **Step 3: Run the tests and confirm they fail on missing catalogue/downloader**

Run:

```bash
python -m pytest tests/unit/test_catalog.py tests/unit/test_download.py -v
```

Expected: import failures.

- [ ] **Step 4: Implement the fixed AEMO source catalogue**

Create `src/pec_lab/data/catalog.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

MILESTONE1_MMS_TABLES = (
    "DISPATCHPRICE",
    "DISPATCHINTERCONNECTORRES",
    "DISPATCHCONSTRAINT",
    "DISPATCHLOAD",
    "DISPATCHREGIONSUM",
    "DUDETAILSUMMARY",
    "INTERCONNECTOR",
)


@dataclass(frozen=True)
class ArchiveSpec:
    source_family: str
    filename: str
    url: str
    coverage_start: str
    coverage_end: str


def nemde_daily_archive(day: date) -> ArchiveSpec:
    yyyy = day.strftime("%Y")
    yyyy_mm = day.strftime("%Y_%m")
    yyyymmdd = day.strftime("%Y%m%d")
    filename = f"NemSpdOutputs_{yyyymmdd}_loaded.zip"
    base = (
        "https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/"
        f"NEMDE/{yyyy}/NEMDE_{yyyy_mm}/NEMDE_Market_Data/NEMDE_Files"
    )
    return ArchiveSpec(
        source_family="AEMO NEMDE",
        filename=filename,
        url=f"{base}/{filename}",
        coverage_start=day.isoformat(),
        coverage_end=day.isoformat(),
    )


def mms_monthly_archive(table: str, year: int, month: int) -> ArchiveSpec:
    yyyymm = f"{year:04d}{month:02d}"
    yyyy_mm = f"{year:04d}_{month:02d}"
    filename = f"PUBLIC_DVD_{table}_{yyyymm}010000.zip"
    base = (
        "https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/"
        f"MMSDM/{year:04d}/MMSDM_{yyyy_mm}/MMSDM_Historical_Data_SQLLoader/DATA"
    )
    last_day = __import__("calendar").monthrange(year, month)[1]
    return ArchiveSpec(
        source_family="AEMO MMSDM",
        filename=filename,
        url=f"{base}/{filename}",
        coverage_start=f"{year:04d}-{month:02d}-01",
        coverage_end=f"{year:04d}-{month:02d}-{last_day:02d}",
    )


def milestone1_archive_specs(day: date) -> tuple[ArchiveSpec, ...]:
    return (
        nemde_daily_archive(day),
        *(mms_monthly_archive(table, day.year, day.month) for table in MILESTONE1_MMS_TABLES),
    )
```

- [ ] **Step 5: Implement immutable streaming download with atomic no-clobber publication**

Create `src/pec_lab/data/download.py`:

```python
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.manifest import sha256_file


class RawCachePublicationError(RuntimeError):
    pass


class RawCacheConflictError(RawCachePublicationError):
    pass


def archive_path(spec: ArchiveSpec, raw_root: Path) -> Path:
    if spec.source_family == "AEMO NEMDE":
        day = spec.coverage_start
        return raw_root / "aemo" / "nemde" / day / spec.filename
    month = spec.coverage_start[:7]
    return raw_root / "aemo" / "mmsdm" / month / spec.filename


def _unique_temp_path(directory: Path, target_name: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=f".{target_name}.", suffix=".part", dir=directory)
    os.close(descriptor)
    return Path(name)


def download_immutable(spec: ArchiveSpec, raw_root: Path) -> Path:
    target = archive_path(spec, raw_root)
    if target.exists():
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = _unique_temp_path(target.parent, target.name)
    request = Request(spec.url, headers={"User-Agent": "pec-counterfactual-lab/0.1"})

    try:
        with urlopen(request, timeout=120) as response, partial.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
        try:
            os.link(partial, target)
        except FileExistsError:
            if sha256_file(target) != sha256_file(partial):
                raise RawCacheConflictError(f"Conflicting immutable raw cache artifact: {target}")
            return target
        except OSError as exc:
            raise RawCachePublicationError(
                f"Atomic no-clobber publication is unsupported for raw cache target: {target}"
            ) from exc
    finally:
        partial.unlink(missing_ok=True)

    return target
```

- [ ] **Step 6: Run unit tests**

Run:

```bash
python -m pytest tests/unit/test_catalog.py tests/unit/test_download.py -v
```

Expected: `4 passed`.

- [ ] **Step 7: Commit the AEMO archive boundary**

```bash
git add src/pec_lab/data/catalog.py src/pec_lab/data/download.py tests/unit/test_catalog.py tests/unit/test_download.py
git commit -m "feat: add AEMO archive catalogue and cache"
```

---

### Task 4: Parse the required MMSDM tables into event-level canonical frames

**Files:**
- Create: `src/pec_lab/data/mms.py`
- Create: `tests/unit/test_mms.py`
- Create: `tests/fixtures/mms/sample_dispatchprice.zip`
- Create: `tests/fixtures/mms/sample_dispatchinterconnectorres.zip`
- Create: `tests/fixtures/mms/sample_dispatchconstraint.zip`
- Create: `tests/fixtures/mms/sample_dispatchload.zip`
- Create: `tests/fixtures/mms/sample_dispatchregionsum.zip`
- Create: `tests/fixtures/mms/sample_dudetailsummary.zip`
- Create: `tests/fixtures/mms/sample_interconnector.zip`

**Interfaces:**
- Consumes: `EventWindow`.
- Produces: `EventTables`, `parse_mms_zip()`, `load_event_tables()`.

- [ ] **Step 1: Generate tiny MMS-format fixture archives for tests**

Create a one-off test-fixture generator in the shell and run it once; do not add the generator to the package:

```bash
python - <<'PY'
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path("tests/fixtures/mms")
root.mkdir(parents=True, exist_ok=True)

fixtures = {
    "sample_dispatchprice.zip": (
        "DISPATCHPRICE",
        ["SETTLEMENTDATE", "REGIONID", "RRP", "INTERVENTION"],
        [
            ["2024/07/28 16:55:00", "SA1", "100", "0"],
            ["2024/07/28 17:00:00", "SA1", "10000", "0"],
            ["2024/07/28 17:00:00", "NSW1", "100", "0"],
            ["2024/07/28 17:00:00", "VIC1", "150", "0"],
            ["2024/07/28 17:05:00", "SA1", "5000", "0"],
            ["2024/07/28 17:05:00", "NSW1", "200", "0"],
            ["2024/07/28 17:05:00", "VIC1", "250", "0"],
        ],
    ),
    "sample_dispatchinterconnectorres.zip": (
        "DISPATCHINTERCONNECTORRES",
        ["SETTLEMENTDATE", "INTERCONNECTORID", "INTERVENTION", "MWFLOW", "EXPORTLIMIT", "IMPORTLIMIT", "MARGINALVALUE", "EXPORTGENCONID", "IMPORTGENCONID"],
        [
            ["2024/07/28 17:00:00", "V-SA", "0", "40", "50", "650", "200", "H_TEST", ""],
            ["2024/07/28 17:00:00", "V-S-MNSP1", "0", "20", "220", "220", "0", "", ""],
            ["2024/07/28 17:00:00", "VIC1-NSW1", "0", "-100", "900", "900", "0", "", ""],
            ["2024/07/28 17:05:00", "V-SA", "0", "45", "50", "650", "300", "H_TEST", ""],
        ],
    ),
    "sample_dispatchconstraint.zip": (
        "DISPATCHCONSTRAINT",
        ["SETTLEMENTDATE", "CONSTRAINTID", "INTERVENTION", "RHS", "MARGINALVALUE", "VIOLATIONDEGREE"],
        [
            ["2024/07/28 17:00:00", "H_TEST", "0", "50", "500", "0"],
            ["2024/07/28 17:00:00", "NON_BINDING", "0", "100", "0", "0"],
            ["2024/07/28 17:05:00", "H_TEST", "0", "50", "800", "0"],
        ],
    ),
    "sample_dispatchload.zip": (
        "DISPATCHLOAD",
        ["SETTLEMENTDATE", "DUID", "INTERVENTION", "TOTALCLEARED", "INITIALMW"],
        [
            ["2024/07/28 17:00:00", "SAGEN1", "0", "80", "75"],
            ["2024/07/28 17:05:00", "SAGEN1", "0", "100", "80"],
        ],
    ),
    "sample_dispatchregionsum.zip": (
        "DISPATCHREGIONSUM",
        ["SETTLEMENTDATE", "REGIONID", "INTERVENTION", "TOTALDEMAND", "NETINTERCHANGE"],
        [
            ["2024/07/28 17:00:00", "SA1", "0", "2000", "-60"],
            ["2024/07/28 17:00:00", "NSW1", "0", "8000", "200"],
        ],
    ),
    "sample_dudetailsummary.zip": (
        "DUDETAILSUMMARY",
        ["DUID", "REGIONID", "START_DATE", "END_DATE"],
        [["SAGEN1", "SA1", "2020/01/01 00:00:00", ""]],
    ),
    "sample_interconnector.zip": (
        "INTERCONNECTOR",
        ["INTERCONNECTORID", "FROMREGION", "TOREGION"],
        [
            ["V-SA", "VIC1", "SA1"],
            ["V-S-MNSP1", "VIC1", "SA1"],
            ["VIC1-NSW1", "VIC1", "NSW1"],
        ],
    ),
}

for filename, (table, columns, rows) in fixtures.items():
    csv_lines = [
        ",".join(["I", "DISPATCH", table, "1", *columns]),
        *[",".join(["D", "DISPATCH", table, "1", *row]) for row in rows],
        ",".join(["C", "END OF REPORT", table, "1"]),
    ]
    target = root / filename
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        archive.writestr(f"PUBLIC_{table}_202407010000.CSV", "\n".join(csv_lines) + "\n")
PY
```

- [ ] **Step 2: Write the failing parser and event-filter tests**

Create `tests/unit/test_mms.py`:

```python
from datetime import date
from pathlib import Path

from pec_lab.data.mms import load_event_tables, parse_mms_zip
from pec_lab.domain.time import EventWindow, parse_hhmm

FIXTURES = Path("tests/fixtures/mms")


def test_parse_mms_zip_uses_i_record_as_header_and_d_records_as_data():
    frame = parse_mms_zip(FIXTURES / "sample_dispatchprice.zip", "DISPATCHPRICE")

    assert list(frame.columns) == ["SETTLEMENTDATE", "REGIONID", "RRP", "INTERVENTION"]
    assert len(frame) == 7
    assert frame.iloc[1]["REGIONID"] == "SA1"


def test_load_event_tables_filters_window_and_non_intervention_case():
    window = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05"))
    paths = {
        "DISPATCHPRICE": FIXTURES / "sample_dispatchprice.zip",
        "DISPATCHINTERCONNECTORRES": FIXTURES / "sample_dispatchinterconnectorres.zip",
        "DISPATCHCONSTRAINT": FIXTURES / "sample_dispatchconstraint.zip",
        "DISPATCHLOAD": FIXTURES / "sample_dispatchload.zip",
        "DISPATCHREGIONSUM": FIXTURES / "sample_dispatchregionsum.zip",
        "DUDETAILSUMMARY": FIXTURES / "sample_dudetailsummary.zip",
        "INTERCONNECTOR": FIXTURES / "sample_interconnector.zip",
    }

    tables = load_event_tables(paths, window)

    assert tables.prices["settlementdate"].min().strftime("%H:%M") == "17:00"
    assert tables.prices["settlementdate"].max().strftime("%H:%M") == "17:05"
    assert set(tables.prices["regionid"]) == {"SA1", "NSW1", "VIC1"}
    assert tables.duid_regions.set_index("duid").loc["SAGEN1", "regionid"] == "SA1"
    assert tables.interconnector_definitions.set_index("interconnectorid").loc["V-SA", "fromregion"] == "VIC1"
```

- [ ] **Step 3: Run tests and confirm failure**

```bash
python -m pytest tests/unit/test_mms.py -v
```

Expected: import failure for `pec_lab.data.mms`.

- [ ] **Step 4: Implement the generic MMS ZIP parser and canonical field conversion**

Create `src/pec_lab/data/mms.py` with this structure:

```python
from __future__ import annotations

import csv
from dataclasses import dataclass
from io import TextIOWrapper
from pathlib import Path
from typing import Mapping
from zipfile import ZipFile

import pandas as pd

from pec_lab.domain.time import EventWindow, NEM_TZ


@dataclass(frozen=True)
class EventTables:
    prices: pd.DataFrame
    interconnectors: pd.DataFrame
    constraints: pd.DataFrame
    dispatch: pd.DataFrame
    regions: pd.DataFrame
    duid_regions: pd.DataFrame
    interconnector_definitions: pd.DataFrame


def parse_mms_zip(path: Path, table_name: str) -> pd.DataFrame:
    with ZipFile(path) as archive:
        csv_names = [name for name in archive.namelist() if name.upper().endswith(".CSV")]
        if len(csv_names) != 1:
            raise ValueError(f"Expected one CSV in {path.name}, found {len(csv_names)}")
        with archive.open(csv_names[0]) as raw, TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            rows = csv.reader(text)
            header = None
            data: list[list[str]] = []
            for row in rows:
                if len(row) < 4:
                    continue
                if row[0] == "I" and row[2] == table_name:
                    header = row[4:]
                elif row[0] == "D" and row[2] == table_name:
                    if header is None:
                        raise ValueError(f"Data row encountered before header in {path.name}")
                    data.append(row[4:])
    if header is None:
        raise ValueError(f"No I record found for {table_name} in {path.name}")
    return pd.DataFrame(data, columns=header)


def _timestamps(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, format="%Y/%m/%d %H:%M:%S", errors="coerce").dt.tz_localize(NEM_TZ)


def _window_filter(frame: pd.DataFrame, window: EventWindow) -> pd.DataFrame:
    start, *_, end = window.intervals()
    return frame.loc[(frame["settlementdate"] >= start) & (frame["settlementdate"] <= end)].copy()


def _numeric(frame: pd.DataFrame, columns: list[str]) -> None:
    for column in columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")


def load_event_tables(paths_by_table: Mapping[str, Path], window: EventWindow) -> EventTables:
    raw = {name: parse_mms_zip(path, name) for name, path in paths_by_table.items()}

    timed_tables = [
        "DISPATCHPRICE",
        "DISPATCHINTERCONNECTORRES",
        "DISPATCHCONSTRAINT",
        "DISPATCHLOAD",
        "DISPATCHREGIONSUM",
    ]
    for name in timed_tables:
        raw[name]["settlementdate"] = _timestamps(raw[name]["SETTLEMENTDATE"])
        if "INTERVENTION" in raw[name].columns:
            raw[name]["INTERVENTION"] = pd.to_numeric(raw[name]["INTERVENTION"], errors="coerce")
            raw[name] = raw[name].loc[raw[name]["INTERVENTION"] == 0].copy()
        raw[name] = _window_filter(raw[name], window)

    prices = raw["DISPATCHPRICE"].rename(columns=str.lower)
    _numeric(prices, ["rrp", "intervention"])

    interconnectors = raw["DISPATCHINTERCONNECTORRES"].rename(columns=str.lower)
    _numeric(interconnectors, ["mwflow", "exportlimit", "importlimit", "marginalvalue", "intervention"])

    constraints = raw["DISPATCHCONSTRAINT"].rename(columns=str.lower)
    _numeric(constraints, ["rhs", "marginalvalue", "violationdegree", "intervention"])

    dispatch = raw["DISPATCHLOAD"].rename(columns=str.lower)
    _numeric(dispatch, ["totalcleared", "initialmw", "intervention"])

    regions = raw["DISPATCHREGIONSUM"].rename(columns=str.lower)
    _numeric(regions, ["totaldemand", "netinterchange", "intervention"])

    details = raw["DUDETAILSUMMARY"].rename(columns=str.lower)
    details["start_date"] = _timestamps(details["start_date"])
    details["end_date"] = _timestamps(details["end_date"].replace("", pd.NA))
    as_of = window.intervals()[0]
    active = details.loc[
        (details["start_date"] <= as_of)
        & (details["end_date"].isna() | (details["end_date"] > as_of))
    ].copy()
    duid_regions = active.loc[:, ["duid", "regionid"]].drop_duplicates("duid")

    interconnector_definitions = raw["INTERCONNECTOR"].rename(columns=str.lower)
    interconnector_definitions = interconnector_definitions.loc[
        :, ["interconnectorid", "fromregion", "toregion"]
    ].drop_duplicates("interconnectorid")

    return EventTables(
        prices=prices,
        interconnectors=interconnectors,
        constraints=constraints,
        dispatch=dispatch,
        regions=regions,
        duid_regions=duid_regions,
        interconnector_definitions=interconnector_definitions,
    )
```

- [ ] **Step 5: Run focused parser tests**

```bash
python -m pytest tests/unit/test_mms.py -v
```

Expected: `2 passed`.

- [ ] **Step 6: Commit MMS parsing**

```bash
git add src/pec_lab/data/mms.py tests/unit/test_mms.py tests/fixtures/mms
git commit -m "feat: parse AEMO event tables"
```

---

### Task 5: Add the NEMDE daily archive extraction and interval reader

**Files:**
- Create: `src/pec_lab/data/nemde.py`
- Create: `tests/unit/test_nemde.py`
- Create: `tests/fixtures/nemde/sample_day.zip`

**Interfaces:**
- Consumes: raw NEMDE daily ZIP and timezone-aware interval.
- Produces: `extract_nemde_loaded_files()`, `NemdeIntervalReader.read()`, `NemdeIntervalData`.

- [ ] **Step 1: Create a small archive fixture and failing extraction/adapter tests**

Run once to create `tests/fixtures/nemde/sample_day.zip`:

```bash
python - <<'PY'
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path("tests/fixtures/nemde")
root.mkdir(parents=True, exist_ok=True)
with ZipFile(root / "sample_day.zip", "w", ZIP_DEFLATED) as archive:
    archive.writestr("nested/NEMSPDOutputs_2024072801570.loaded", "<NEMSPDCaseFile />")
    archive.writestr("nested/readme.txt", "ignored")
PY
```

Create `tests/unit/test_nemde.py`:

```python
from datetime import date
from pathlib import Path

import pandas as pd

from pec_lab.data.nemde import NemdeIntervalReader, extract_nemde_loaded_files
from pec_lab.domain.time import EventWindow, parse_hhmm


class FakeManager:
    def __init__(self):
        self.loaded = None
    def load_interval(self, interval): self.loaded = interval
    def get_unit_price_bids(self): return pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "PRICEBAND1": [100.0]})
    def get_unit_volume_bids(self): return pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "BANDAVAIL1": [100.0]})
    def get_unit_initial_conditions(self): return pd.DataFrame({"DUID": ["SAGEN1"], "INITIALMW": [80.0]})
    def get_UIGF_values(self): return pd.DataFrame({"DUID": [], "UIGF": []})
    def get_constraint_rhs(self): return pd.DataFrame({"set": ["H_TEST"], "rhs": [50.0]})
    def get_constraint_type(self): return pd.DataFrame({"set": ["H_TEST"], "type": ["LE"], "cost": [1.0]})
    def get_constraint_unit_lhs(self): return pd.DataFrame({"set": ["H_TEST"], "unit": ["SAGEN1"], "service": ["energy"], "coefficient": [1.0]})
    def get_constraint_interconnector_lhs(self): return pd.DataFrame({"set": [], "interconnector": [], "coefficient": []})
    def get_constraint_region_lhs(self): return pd.DataFrame({"set": [], "region": [], "service": [], "coefficient": []})


def test_extract_nemde_loaded_files_flattens_only_loaded_members(tmp_path: Path):
    extracted = extract_nemde_loaded_files(Path("tests/fixtures/nemde/sample_day.zip"), tmp_path)

    assert [path.name for path in extracted] == ["NEMSPDOutputs_2024072801570.loaded"]
    assert extracted[0].parent == tmp_path


def test_nemde_interval_reader_normalises_manager_outputs():
    interval = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:00")).intervals()[0]
    manager = FakeManager()
    reader = NemdeIntervalReader(Path("unused"), manager=manager)

    data = reader.read(interval)

    assert manager.loaded == "2024/07/28 17:00:00"
    assert data.interval == interval
    assert data.price_bids.iloc[0]["DUID"] == "SAGEN1"
    assert data.constraint_rhs.iloc[0]["set"] == "H_TEST"
```

- [ ] **Step 2: Run tests and confirm failure**

```bash
python -m pytest tests/unit/test_nemde.py -v
```

Expected: import failure for `pec_lab.data.nemde`.

- [ ] **Step 3: Implement the extraction and injected Nempy reader boundary**

Create `src/pec_lab/data/nemde.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from nempy.historical_inputs.xml_cache import XMLCacheManager


@dataclass(frozen=True)
class NemdeIntervalData:
    interval: datetime
    price_bids: pd.DataFrame
    volume_bids: pd.DataFrame
    initial_conditions: pd.DataFrame
    uigf: pd.DataFrame
    constraint_rhs: pd.DataFrame
    constraint_type: pd.DataFrame
    constraint_unit_lhs: pd.DataFrame
    constraint_interconnector_lhs: pd.DataFrame
    constraint_region_lhs: pd.DataFrame


def extract_nemde_loaded_files(archive_path: Path, cache_dir: Path) -> tuple[Path, ...]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with ZipFile(archive_path) as archive:
        for member in archive.infolist():
            if not member.filename.lower().endswith(".loaded"):
                continue
            target = cache_dir / Path(member.filename).name
            if not target.exists():
                with archive.open(member) as source, target.open("wb") as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        output.write(chunk)
            extracted.append(target)
    if not extracted:
        raise ValueError(f"No .loaded NEMDE files found in {archive_path.name}")
    return tuple(sorted(extracted))


class NemdeIntervalReader:
    def __init__(self, cache_dir: Path, manager: object | None = None):
        self._manager = manager if manager is not None else XMLCacheManager(str(cache_dir))

    def read(self, interval: datetime) -> NemdeIntervalData:
        self._manager.load_interval(interval.strftime("%Y/%m/%d %H:%M:%S"))
        return NemdeIntervalData(
            interval=interval,
            price_bids=self._manager.get_unit_price_bids().copy(),
            volume_bids=self._manager.get_unit_volume_bids().copy(),
            initial_conditions=self._manager.get_unit_initial_conditions().copy(),
            uigf=self._manager.get_UIGF_values().copy(),
            constraint_rhs=self._manager.get_constraint_rhs().copy(),
            constraint_type=self._manager.get_constraint_type().copy(),
            constraint_unit_lhs=self._manager.get_constraint_unit_lhs().copy(),
            constraint_interconnector_lhs=self._manager.get_constraint_interconnector_lhs().copy(),
            constraint_region_lhs=self._manager.get_constraint_region_lhs().copy(),
        )
```

- [ ] **Step 4: Run focused NEMDE tests**

```bash
python -m pytest tests/unit/test_nemde.py -v
```

Expected: `2 passed`.

- [ ] **Step 5: Commit the NEMDE reader boundary**

```bash
git add src/pec_lab/data/nemde.py tests/unit/test_nemde.py tests/fixtures/nemde
git commit -m "feat: add NEMDE interval reader"
```

---

### Task 6: Build interval diagnostics from AEMO actuals and NEMDE bids

**Files:**
- Create: `src/pec_lab/historical/diagnostics.py`
- Create: `tests/unit/test_diagnostics.py`

**Interfaces:**
- Consumes: `EventWindow`, `EventTables`, and an object exposing `read(interval) -> NemdeIntervalData`.
- Produces: `EventDiagnostics`, `directional_headroom_mw()`, `build_event_diagnostics()`.

- [ ] **Step 1: Write failing headroom and bid-exposure diagnostics tests**

Create `tests/unit/test_diagnostics.py`:

```python
from datetime import date
from pathlib import Path

import pandas as pd

from pec_lab.data.mms import load_event_tables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.diagnostics import build_event_diagnostics, directional_headroom_mw

FIXTURES = Path("tests/fixtures/mms")


class FakeNemdeReader:
    def read(self, interval):
        price = 12000.0 if interval.strftime("%H:%M") == "17:00" else 6000.0
        return NemdeIntervalData(
            interval=interval,
            price_bids=pd.DataFrame({
                "DUID": ["SAGEN1"],
                "DIRECTION": ["GENERATOR"],
                "BIDTYPE": ["ENERGY"],
                "PRICEBAND1": [100.0],
                "PRICEBAND2": [price],
            }),
            volume_bids=pd.DataFrame({
                "DUID": ["SAGEN1"],
                "DIRECTION": ["GENERATOR"],
                "BIDTYPE": ["ENERGY"],
                "BANDAVAIL1": [50.0],
                "BANDAVAIL2": [100.0],
            }),
            initial_conditions=pd.DataFrame(),
            uigf=pd.DataFrame(),
            constraint_rhs=pd.DataFrame(),
            constraint_type=pd.DataFrame(),
            constraint_unit_lhs=pd.DataFrame(),
            constraint_interconnector_lhs=pd.DataFrame(),
            constraint_region_lhs=pd.DataFrame(),
        )


def _tables(window):
    return load_event_tables({
        "DISPATCHPRICE": FIXTURES / "sample_dispatchprice.zip",
        "DISPATCHINTERCONNECTORRES": FIXTURES / "sample_dispatchinterconnectorres.zip",
        "DISPATCHCONSTRAINT": FIXTURES / "sample_dispatchconstraint.zip",
        "DISPATCHLOAD": FIXTURES / "sample_dispatchload.zip",
        "DISPATCHREGIONSUM": FIXTURES / "sample_dispatchregionsum.zip",
        "DUDETAILSUMMARY": FIXTURES / "sample_dudetailsummary.zip",
        "INTERCONNECTOR": FIXTURES / "sample_interconnector.zip",
    }, window)


def test_directional_headroom_uses_export_limit_for_positive_flow_and_import_for_negative():
    assert directional_headroom_mw(40.0, 50.0, 650.0) == 10.0
    assert directional_headroom_mw(-600.0, 50.0, 650.0) == 50.0


def test_event_diagnostics_combines_price_network_constraints_and_bid_exposure():
    window = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05"))
    diagnostics = build_event_diagnostics(window, _tables(window), FakeNemdeReader())
    frame = diagnostics.intervals.set_index("interval")
    first = frame.iloc[0]

    assert first["sa_rrp"] == 10000.0
    assert first["nsw_sa_abs_spread"] == 9900.0
    assert first["heywood_headroom_mw"] == 10.0
    assert first["binding_constraint_count"] == 1
    assert first["max_constraint_marginal_value"] == 500.0
    assert first["sa_high_price_dispatch_mw"] == 30.0
    assert first["sa_max_dispatched_offer_price"] == 12000.0
```

- [ ] **Step 2: Run tests and confirm failure**

```bash
python -m pytest tests/unit/test_diagnostics.py -v
```

Expected: import failure for `pec_lab.historical.diagnostics`.

- [ ] **Step 3: Implement diagnostic-only bid-stack exposure helpers**

Create `src/pec_lab/historical/diagnostics.py` with these core helpers and dataclass:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pandas as pd

from pec_lab.data.mms import EventTables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.time import EventWindow


class IntervalReader(Protocol):
    def read(self, interval) -> NemdeIntervalData: ...


@dataclass(frozen=True)
class EventDiagnostics:
    intervals: pd.DataFrame


def directional_headroom_mw(flow_mw: float, export_limit_mw: float, import_limit_mw: float) -> float:
    directional_limit = abs(export_limit_mw) if flow_mw >= 0 else abs(import_limit_mw)
    return max(directional_limit - abs(flow_mw), 0.0)


def _generator_direction_mask(frame: pd.DataFrame) -> pd.Series:
    if "DIRECTION" not in frame.columns:
        return pd.Series(True, index=frame.index, dtype=bool)
    return frame["DIRECTION"].eq("GENERATOR")


def _energy_bid_rows(data: NemdeIntervalData) -> tuple[pd.DataFrame, pd.DataFrame]:
    prices = data.price_bids.loc[
        data.price_bids["BIDTYPE"].eq("ENERGY") & _generator_direction_mask(data.price_bids)
    ].copy()
    volumes = data.volume_bids.loc[
        data.volume_bids["BIDTYPE"].eq("ENERGY") & _generator_direction_mask(data.volume_bids)
    ].copy()
    return prices, volumes


def _duid_bid_exposure(target_mw: float, prices: pd.Series, volumes: pd.Series, threshold: float) -> tuple[float, float | None]:
    remaining = max(float(target_mw), 0.0)
    high_price_mw = 0.0
    highest_price: float | None = None
    for band in range(1, 11):
        volume = float(volumes.get(f"BANDAVAIL{band}", 0.0) or 0.0)
        price = float(prices.get(f"PRICEBAND{band}", np.nan))
        used = min(remaining, max(volume, 0.0))
        if used > 0:
            highest_price = price
            if price >= threshold:
                high_price_mw += used
        remaining -= used
        if remaining <= 1e-9:
            break
    return high_price_mw, highest_price
```

Then implement `build_event_diagnostics()` so each interval row contains exactly these columns:

```text
interval
sa_rrp
nsw_rrp
vic_rrp
nsw_sa_abs_spread
heywood_flow_mw
heywood_headroom_mw
murraylink_flow_mw
murraylink_headroom_mw
vni_flow_mw
binding_constraint_count
max_constraint_marginal_value
sa_high_price_dispatch_mw
sa_max_dispatched_offer_price
```

Use these rules:

```python
# price pivot
price_rows = tables.prices.loc[tables.prices["settlementdate"].eq(interval)]
prices = price_rows.set_index("regionid")["rrp"]

# interconnectors used in the SA diagnostic
# V-SA = Heywood; V-S-MNSP1 = Murraylink; VIC1-NSW1 = VNI
ic_rows = tables.interconnectors.loc[tables.interconnectors["settlementdate"].eq(interval)]

# AEMO binding indicator
constraint_rows = tables.constraints.loc[tables.constraints["settlementdate"].eq(interval)]
binding = constraint_rows.loc[constraint_rows["marginalvalue"].fillna(0.0) > 1e-6]

# SA unit filter
sa_duids = set(tables.duid_regions.loc[tables.duid_regions["regionid"].eq("SA1"), "duid"])
actual = tables.dispatch.loc[
    tables.dispatch["settlementdate"].eq(interval)
    & tables.dispatch["duid"].isin(sa_duids)
]
```

For each SA DUID in `actual`, merge its energy price/volume bid row from `nemde_reader.read(interval)` and call `_duid_bid_exposure(totalcleared, ...)`. Sum `high_price_mw`; take the maximum non-null `highest_price` across dispatched SA DUIDs.

If a required price region or required SA interconnector is absent for an interval, raise `ValueError` with the interval and missing key rather than silently filling zero.

- [ ] **Step 4: Run diagnostic tests**

```bash
python -m pytest tests/unit/test_diagnostics.py -v
```

Expected: `2 passed`.

- [ ] **Step 5: Add a docstring that prevents misuse of high-price exposure**

Add to `build_event_diagnostics()`:

```python
"""Build event-selection diagnostics from AEMO actuals and interval bids.

`sa_high_price_dispatch_mw` and `sa_max_dispatched_offer_price` are ranking
features only. They approximate where each dispatched SA DUID sits within its
own energy offer volumes; they do not identify the NEMDE marginal unit or
reconstruct regional price formation.
"""
```

- [ ] **Step 6: Run all Milestone 1 unit tests so far and commit**

```bash
python -m pytest tests/unit -v
```

Expected: PASS.

```bash
git add src/pec_lab/historical/diagnostics.py tests/unit/test_diagnostics.py
git commit -m "feat: build event selection diagnostics"
```

---

### Task 7: Implement deterministic interval scoring and selection

**Files:**
- Create: `src/pec_lab/historical/interval_selector.py`
- Create: `tests/unit/test_interval_selector.py`

**Interfaces:**
- Consumes: `EventDiagnostics`.
- Produces: `SELECTOR_VERSION`, `SELECTOR_WEIGHTS`, `SelectionResult`, `select_diagnostic_interval()`.

- [ ] **Step 1: Write failing selector tests with a deliberately non-peak winner**

Create `tests/unit/test_interval_selector.py`:

```python
import pandas as pd

from pec_lab.domain.time import NEM_TZ
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SELECTOR_VERSION, select_diagnostic_interval


def test_selector_balances_price_and_network_diagnostic_value():
    intervals = pd.to_datetime([
        "2024-07-28 18:55:00",
        "2024-07-28 19:00:00",
        "2024-07-28 19:05:00",
    ]).tz_localize(NEM_TZ)
    frame = pd.DataFrame({
        "interval": intervals,
        "sa_rrp": [15000.0, 12000.0, 9000.0],
        "nsw_sa_abs_spread": [14500.0, 11800.0, 8800.0],
        "heywood_headroom_mw": [200.0, 5.0, 100.0],
        "murraylink_headroom_mw": [100.0, 5.0, 100.0],
        "binding_constraint_count": [1, 5, 1],
        "max_constraint_marginal_value": [10.0, 1000.0, 20.0],
        "sa_high_price_dispatch_mw": [5.0, 80.0, 10.0],
        "sa_max_dispatched_offer_price": [15000.0, 12000.0, 9000.0],
    })

    result = select_diagnostic_interval(EventDiagnostics(frame))

    assert SELECTOR_VERSION == "v1"
    assert result.selected_interval.strftime("%H:%M") == "19:00"
    assert result.top_candidates.iloc[0]["interval"].strftime("%H:%M") == "19:00"
    assert "network pressure" in result.reason


def test_selector_breaks_exact_score_ties_by_earliest_interval():
    intervals = pd.to_datetime(["2024-07-28 19:00:00", "2024-07-28 19:05:00"]).tz_localize(NEM_TZ)
    same = [1.0, 1.0]
    frame = pd.DataFrame({
        "interval": intervals,
        "sa_rrp": same,
        "nsw_sa_abs_spread": same,
        "heywood_headroom_mw": same,
        "murraylink_headroom_mw": same,
        "binding_constraint_count": same,
        "max_constraint_marginal_value": same,
        "sa_high_price_dispatch_mw": same,
        "sa_max_dispatched_offer_price": same,
    })

    result = select_diagnostic_interval(EventDiagnostics(frame))

    assert result.selected_interval.strftime("%H:%M") == "19:00"
```

- [ ] **Step 2: Run tests and confirm failure**

```bash
python -m pytest tests/unit/test_interval_selector.py -v
```

Expected: import failure.

- [ ] **Step 3: Implement versioned percentile-rank scoring**

Create `src/pec_lab/historical/interval_selector.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

import pandas as pd

from pec_lab.historical.diagnostics import EventDiagnostics

SELECTOR_VERSION = "v1"
SELECTOR_WEIGHTS = MappingProxyType({
    "sa_rrp": 0.30,
    "nsw_sa_abs_spread": 0.20,
    "network_pressure": 0.20,
    "constraint_pressure": 0.20,
    "bid_exposure": 0.10,
})


@dataclass(frozen=True)
class SelectionResult:
    selected_interval: datetime
    score: float
    top_candidates: pd.DataFrame
    reason: str


def _pct_rank(series: pd.Series, ascending: bool = True) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce").fillna(0.0)
    return numeric.rank(method="average", pct=True, ascending=ascending)


def select_diagnostic_interval(diagnostics: EventDiagnostics) -> SelectionResult:
    frame = diagnostics.intervals.copy()
    if frame.empty:
        raise ValueError("Cannot select an interval from empty diagnostics")

    frame["network_headroom_mw"] = frame[["heywood_headroom_mw", "murraylink_headroom_mw"]].min(axis=1)
    frame["network_pressure_rank"] = _pct_rank(frame["network_headroom_mw"], ascending=False)
    frame["constraint_pressure_raw"] = (
        frame["binding_constraint_count"].fillna(0.0)
        * (1.0 + frame["max_constraint_marginal_value"].fillna(0.0).clip(lower=0.0).pow(0.25))
    )
    frame["diagnostic_score"] = (
        SELECTOR_WEIGHTS["sa_rrp"] * _pct_rank(frame["sa_rrp"])
        + SELECTOR_WEIGHTS["nsw_sa_abs_spread"] * _pct_rank(frame["nsw_sa_abs_spread"])
        + SELECTOR_WEIGHTS["network_pressure"] * frame["network_pressure_rank"]
        + SELECTOR_WEIGHTS["constraint_pressure"] * _pct_rank(frame["constraint_pressure_raw"])
        + SELECTOR_WEIGHTS["bid_exposure"] * _pct_rank(frame["sa_high_price_dispatch_mw"])
    )
    ranked = frame.sort_values(["diagnostic_score", "interval"], ascending=[False, True]).reset_index(drop=True)
    selected = ranked.iloc[0]
    reason = (
        f"{selected['interval'].strftime('%Y-%m-%d %H:%M')} selected by {SELECTOR_VERSION}: "
        f"SA RRP ${selected['sa_rrp']:,.2f}, NSW-SA spread ${selected['nsw_sa_abs_spread']:,.2f}, "
        f"network pressure headroom {selected['network_headroom_mw']:,.1f} MW, "
        f"{int(selected['binding_constraint_count'])} binding constraints, and "
        f"{selected['sa_high_price_dispatch_mw']:,.1f} MW diagnostic high-price SA bid exposure."
    )
    return SelectionResult(
        selected_interval=selected["interval"].to_pydatetime(),
        score=float(selected["diagnostic_score"]),
        top_candidates=ranked.head(5).copy(),
        reason=reason,
    )
```

If the first test does not select 19:00, do not tune weights around the test by trial and error. Recalculate the synthetic fixture values so the intended row is unambiguously strongest on the documented dimensions while retaining the published weights above.

- [ ] **Step 4: Run selector tests**

```bash
python -m pytest tests/unit/test_interval_selector.py -v
```

Expected: `2 passed`.

- [ ] **Step 5: Commit deterministic selection**

```bash
git add src/pec_lab/historical/interval_selector.py tests/unit/test_interval_selector.py
git commit -m "feat: select diagnostic dispatch interval"
```

---

### Task 8: Freeze the selected interval into a compact scenario fixture

**Files:**
- Create: `src/pec_lab/historical/scenario_builder.py`
- Create: `tests/unit/test_scenario_builder.py`

**Interfaces:**
- Consumes: source manifest, event diagnostics, selection, event tables, selected `NemdeIntervalData`.
- Produces: one selected-interval directory with scenario metadata, provenance, diagnostics, historical inputs, and AEMO actual outputs.

- [ ] **Step 1: Write the failing fixture-structure test**

Create `tests/unit/test_scenario_builder.py` using the existing test data objects:

```python
import json
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from pec_lab.data.mms import load_event_tables
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.provenance import SourceManifest
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SelectionResult
from pec_lab.historical.scenario_builder import write_scenario_fixture

FIXTURES = Path("tests/fixtures/mms")


def test_scenario_builder_writes_compact_selected_interval_fixture(tmp_path: Path):
    window = EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05"))
    paths = {
        "DISPATCHPRICE": FIXTURES / "sample_dispatchprice.zip",
        "DISPATCHINTERCONNECTORRES": FIXTURES / "sample_dispatchinterconnectorres.zip",
        "DISPATCHCONSTRAINT": FIXTURES / "sample_dispatchconstraint.zip",
        "DISPATCHLOAD": FIXTURES / "sample_dispatchload.zip",
        "DISPATCHREGIONSUM": FIXTURES / "sample_dispatchregionsum.zip",
        "DUDETAILSUMMARY": FIXTURES / "sample_dudetailsummary.zip",
        "INTERCONNECTOR": FIXTURES / "sample_interconnector.zip",
    }
    tables = load_event_tables(paths, window)
    selected = window.intervals()[0]
    diagnostics_frame = pd.DataFrame({"interval": [selected], "sa_rrp": [10000.0], "diagnostic_score": [0.9]})
    diagnostics = EventDiagnostics(diagnostics_frame)
    selection = SelectionResult(selected, 0.9, diagnostics_frame.copy(), "test selection")
    nemde = NemdeIntervalData(
        interval=selected,
        price_bids=pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "PRICEBAND1": [100.0]}),
        volume_bids=pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "BANDAVAIL1": [100.0]}),
        initial_conditions=pd.DataFrame({"DUID": ["SAGEN1"], "INITIALMW": [80.0]}),
        uigf=pd.DataFrame(),
        constraint_rhs=pd.DataFrame({"set": ["H_TEST"], "rhs": [50.0]}),
        constraint_type=pd.DataFrame({"set": ["H_TEST"], "type": ["LE"], "cost": [1.0]}),
        constraint_unit_lhs=pd.DataFrame(),
        constraint_interconnector_lhs=pd.DataFrame(),
        constraint_region_lhs=pd.DataFrame(),
    )
    manifest = SourceManifest("2024-07-28-sa-scarcity", "0.1.0", None, ())

    folder = write_scenario_fixture(
        "2024-07-28-sa-scarcity", window, selection, diagnostics, tables, nemde, manifest, tmp_path
    )

    assert folder.name == "1700"
    scenario = yaml.safe_load((folder / "scenario.yaml").read_text(encoding="utf-8"))
    assert scenario["selected_interval"] == "2024-07-28T17:00:00+10:00"
    assert scenario["historical_solver_status"] == "not_run"
    assert scenario["pec_counterfactual_status"] == "not_run"
    assert (folder / "source_manifest.json").exists()
    assert (folder / "selection.json").exists()
    assert (folder / "diagnostics.parquet").exists()
    assert (folder / "historical" / "energy_price_bids.parquet").exists()
    assert (folder / "actual" / "prices.parquet").exists()
    selection_payload = json.loads((folder / "selection.json").read_text())
    assert selection_payload["selector_version"] == "v1"
    assert selection_payload["selected_interval"] == "2024-07-28T17:00:00+10:00"
```

- [ ] **Step 2: Run the test and confirm failure**

```bash
python -m pytest tests/unit/test_scenario_builder.py -v
```

Expected: import failure.

- [ ] **Step 3: Implement fixture writing with exact output names**

Create `src/pec_lab/historical/scenario_builder.py`. The writer must:

1. create `scenarios_root / event_id / HHMM`;
2. refuse to overwrite an existing non-empty selected-interval directory unless every file would be byte-identical;
3. write `scenario.yaml` with:

```yaml
event_id: 2024-07-28-sa-scarcity
window:
  day: '2024-07-28'
  start: '17:00'
  end: '21:00'
  timezone: 'NEM UTC+10'
selected_interval: '2024-07-28T19:00:00+10:00'
selector_version: v1
historical_solver_status: not_run
pec_counterfactual_status: not_run
```

The date/time values above are examples of formatting; the actual selected interval comes from `SelectionResult`.

4. copy the manifest by serialising `manifest.as_dict()` into `source_manifest.json`;
5. write `selection.json` with `selected_interval`, `selector_version`, `score`, `reason`, and top-five candidate records;
6. write the full event `diagnostics.intervals` to `diagnostics.parquet`;
7. write these selected NEMDE inputs under `historical/`:

```text
energy_price_bids.parquet
energy_volume_bids.parquet
initial_conditions.parquet
uigf.parquet
constraint_rhs.parquet
constraint_type.parquet
constraint_unit_lhs.parquet
constraint_interconnector_lhs.parquet
constraint_region_lhs.parquet
```

8. write these AEMO actual selected-interval slices under `actual/`:

```text
prices.parquet
interconnectors.parquet
constraints.parquet
dispatch.parquet
regions.parquet
```

Use this helper for actual filtering:

```python
def _slice(frame: pd.DataFrame, interval) -> pd.DataFrame:
    if "settlementdate" not in frame.columns:
        return frame.copy()
    return frame.loc[frame["settlementdate"].eq(interval)].copy()
```

Write Parquet with `index=False`. JSON output uses `indent=2`, `sort_keys=True`, and a trailing newline. YAML uses `yaml.safe_dump(..., sort_keys=False)`.

Use these helpers so timestamps are serialisable and existing frozen fixtures cannot be silently changed:

```python
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import pandas as pd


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


def _same_tree(left: Path, right: Path) -> bool:
    left_files = sorted(path.relative_to(left) for path in left.rglob("*") if path.is_file())
    right_files = sorted(path.relative_to(right) for path in right.rglob("*") if path.is_file())
    return left_files == right_files and all(_sha256(left / rel) == _sha256(right / rel) for rel in left_files)


def _install_frozen_tree(staged: Path, target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        if not _same_tree(staged, target):
            raise FileExistsError(f"Frozen scenario already exists with different bytes: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.rmdir()
    shutil.move(str(staged), str(target))
```

Within `write_scenario_fixture()`, write every output first to a temporary directory under `scenarios_root / event_id`, build `selection.json` as:

```python
selection_payload = {
    "selected_interval": selection.selected_interval.isoformat(),
    "selector_version": SELECTOR_VERSION,
    "score": selection.score,
    "reason": selection.reason,
    "top_candidates": _json_records(selection.top_candidates),
}
```

and call `_install_frozen_tree(staged, target)` only after all writes succeed. Use `try/finally` to delete an uninstalled staging directory after an exception. This makes reruns idempotent while refusing silent mutation of an accepted fixture.

- [ ] **Step 4: Run the scenario-builder test**

```bash
python -m pytest tests/unit/test_scenario_builder.py -v
```

Expected: `1 passed`.

- [ ] **Step 5: Commit fixture freezing**

```bash
git add src/pec_lab/historical/scenario_builder.py tests/unit/test_scenario_builder.py
git commit -m "feat: freeze selected historical scenario"
```

---

### Task 9: Orchestrate `prepare-event` and add an offline end-to-end integration test

**Files:**
- Create: `src/pec_lab/historical/event_loader.py`
- Create: `src/pec_lab/cli/prepare_event.py`
- Create: `tests/integration/test_prepare_event_pipeline.py`

**Interfaces:**
- Consumes: all earlier Milestone 1 modules.
- Produces: `PrepareEventConfig`, `prepare_event()`, and CLI command `python -m pec_lab.cli.prepare_event`.

- [ ] **Step 1: Write the failing offline integration test with injected source and NEMDE boundaries**

Create `tests/integration/test_prepare_event_pipeline.py`:

```python
import json
import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.download import archive_path
from pec_lab.data.nemde import NemdeIntervalData
from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.event_loader import PrepareEventConfig, prepare_event

MMS_FIXTURES = Path("tests/fixtures/mms")
NEMDE_FIXTURE = Path("tests/fixtures/nemde/sample_day.zip")


class FakeNemdeReader:
    def __init__(self, cache_dir):
        self.cache_dir = cache_dir

    def read(self, interval):
        price = 12000.0 if interval.strftime("%H:%M") == "17:00" else 6000.0
        return NemdeIntervalData(
            interval=interval,
            price_bids=pd.DataFrame({
                "DUID": ["SAGEN1"], "DIRECTION": ["GENERATOR"], "BIDTYPE": ["ENERGY"],
                "PRICEBAND1": [100.0], "PRICEBAND2": [price],
            }),
            volume_bids=pd.DataFrame({
                "DUID": ["SAGEN1"], "DIRECTION": ["GENERATOR"], "BIDTYPE": ["ENERGY"],
                "BANDAVAIL1": [50.0], "BANDAVAIL2": [100.0],
            }),
            initial_conditions=pd.DataFrame({"DUID": ["SAGEN1"], "INITIALMW": [80.0]}),
            uigf=pd.DataFrame(),
            constraint_rhs=pd.DataFrame({"set": ["H_TEST"], "rhs": [50.0]}),
            constraint_type=pd.DataFrame({"set": ["H_TEST"], "type": ["LE"], "cost": [1.0]}),
            constraint_unit_lhs=pd.DataFrame(),
            constraint_interconnector_lhs=pd.DataFrame(),
            constraint_region_lhs=pd.DataFrame(),
        )


def test_prepare_event_writes_selected_interval_fixture_without_network(tmp_path: Path):
    table_to_fixture = {
        "DISPATCHPRICE": MMS_FIXTURES / "sample_dispatchprice.zip",
        "DISPATCHINTERCONNECTORRES": MMS_FIXTURES / "sample_dispatchinterconnectorres.zip",
        "DISPATCHCONSTRAINT": MMS_FIXTURES / "sample_dispatchconstraint.zip",
        "DISPATCHLOAD": MMS_FIXTURES / "sample_dispatchload.zip",
        "DISPATCHREGIONSUM": MMS_FIXTURES / "sample_dispatchregionsum.zip",
        "DUDETAILSUMMARY": MMS_FIXTURES / "sample_dudetailsummary.zip",
        "INTERCONNECTOR": MMS_FIXTURES / "sample_interconnector.zip",
    }
    specs = [
        ArchiveSpec("AEMO NEMDE", "NemSpdOutputs_20240728_loaded.zip", "https://example.invalid/nemde.zip", "2024-07-28", "2024-07-28"),
        *[
            ArchiveSpec(
                "AEMO MMSDM",
                f"PUBLIC_DVD_{table}_202407010000.zip",
                f"https://example.invalid/{table}.zip",
                "2024-07-01",
                "2024-07-31",
            )
            for table in table_to_fixture
        ],
    ]

    def fake_downloader(spec, raw_root):
        target = archive_path(spec, raw_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        if spec.source_family == "AEMO NEMDE":
            source = NEMDE_FIXTURE
        else:
            table = spec.filename.removeprefix("PUBLIC_DVD_").removesuffix("_202407010000.zip")
            source = table_to_fixture[table]
        shutil.copyfile(source, target)
        return target

    config = PrepareEventConfig(
        event_id="2024-07-28-sa-scarcity",
        window=EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05")),
        raw_root=tmp_path / "data" / "raw",
        cache_root=tmp_path / "data" / "cache",
        scenarios_root=tmp_path / "scenarios",
    )

    folder = prepare_event(
        config,
        archive_specs=tuple(specs),
        downloader=fake_downloader,
        nemde_reader_factory=FakeNemdeReader,
    )

    selection = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
    scenario = yaml.safe_load((folder / "scenario.yaml").read_text(encoding="utf-8"))
    diagnostics = pd.read_parquet(folder / "diagnostics.parquet")

    assert scenario["selected_interval"] == selection["selected_interval"]
    assert len(diagnostics) == 2
    assert (folder / "historical" / "constraint_rhs.parquet").exists()
    assert (folder / "actual" / "interconnectors.parquet").exists()
    assert len(json.loads((folder / "source_manifest.json").read_text())["artifacts"]) == 8
```

- [ ] **Step 2: Run the integration test and confirm failure**

```bash
python -m pytest tests/integration/test_prepare_event_pipeline.py -v
```

Expected: import failure for `pec_lab.historical.event_loader`.

- [ ] **Step 3: Implement orchestration with a real no-download guard**

Create `src/pec_lab/historical/event_loader.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pec_lab.data.catalog import MILESTONE1_MMS_TABLES, milestone1_archive_specs, mms_monthly_archive
from pec_lab.data.download import archive_path, download_immutable
from pec_lab.data.manifest import build_source_artifact, build_source_manifest
from pec_lab.data.mms import load_event_tables
from pec_lab.data.nemde import NemdeIntervalReader, extract_nemde_loaded_files
from pec_lab.domain.time import EventWindow
from pec_lab.historical.diagnostics import build_event_diagnostics
from pec_lab.historical.interval_selector import select_diagnostic_interval
from pec_lab.historical.scenario_builder import write_scenario_fixture


@dataclass(frozen=True)
class PrepareEventConfig:
    event_id: str
    window: EventWindow
    raw_root: Path
    cache_root: Path
    scenarios_root: Path
    allow_download: bool = True


def prepare_event(
    config: PrepareEventConfig,
    *,
    archive_specs=None,
    downloader=download_immutable,
    nemde_reader_factory=NemdeIntervalReader,
) -> Path:
    specs = tuple(archive_specs or milestone1_archive_specs(config.window.day))
    paths_by_filename: dict[str, Path] = {}
    artifacts = []

    for spec in specs:
        cached = archive_path(spec, config.raw_root)
        if cached.exists():
            path = cached
        elif config.allow_download:
            path = downloader(spec, config.raw_root)
        else:
            raise FileNotFoundError(f"Required cached source is missing: {cached}")
        paths_by_filename[spec.filename] = path
        artifacts.append(build_source_artifact(spec, path, config.raw_root))

    manifest = build_source_manifest(config.event_id, artifacts)

    nemde_spec = next(spec for spec in specs if spec.source_family == "AEMO NEMDE")
    nemde_archive = paths_by_filename[nemde_spec.filename]
    nemde_cache = config.cache_root / "nemde" / config.window.day.isoformat()
    extract_nemde_loaded_files(nemde_archive, nemde_cache)
    nemde_reader = nemde_reader_factory(nemde_cache)

    mms_paths = {}
    for table in MILESTONE1_MMS_TABLES:
        expected_filename = mms_monthly_archive(table, config.window.day.year, config.window.day.month).filename
        if expected_filename not in paths_by_filename:
            raise KeyError(f"Required MMS source missing from archive specs: {expected_filename}")
        mms_paths[table] = paths_by_filename[expected_filename]

    tables = load_event_tables(mms_paths, config.window)
    diagnostics = build_event_diagnostics(config.window, tables, nemde_reader)
    selection = select_diagnostic_interval(diagnostics)
    selected_nemde = nemde_reader.read(selection.selected_interval)

    return write_scenario_fixture(
        event_id=config.event_id,
        window=config.window,
        selection=selection,
        diagnostics=diagnostics,
        tables=tables,
        nemde_interval=selected_nemde,
        manifest=manifest,
        scenarios_root=config.scenarios_root,
    )
```

This module may orchestrate components but may not add pricing, dispatch, or PEC equations.

- [ ] **Step 4: Implement the CLI with explicit default paths and a no-download mode**

Create `src/pec_lab/cli/prepare_event.py`:

```python
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from pec_lab.domain.time import EventWindow, parse_hhmm
from pec_lab.historical.event_loader import PrepareEventConfig, prepare_event


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare a reproducible historical NEM event fixture")
    parser.add_argument("--date", required=True, help="Market date, YYYY-MM-DD")
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--start", default="17:00")
    parser.add_argument("--end", default="21:00")
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--cache-root", type=Path, default=Path("data/cache"))
    parser.add_argument("--scenarios-root", type=Path, default=Path("scenarios"))
    parser.add_argument("--no-download", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    window = EventWindow(date.fromisoformat(args.date), parse_hhmm(args.start), parse_hhmm(args.end))
    folder = prepare_event(PrepareEventConfig(
        event_id=args.event_id,
        window=window,
        raw_root=args.raw_root,
        cache_root=args.cache_root,
        scenarios_root=args.scenarios_root,
        allow_download=not args.no_download,
    ))
    print(f"Scenario fixture: {folder}")
    print((folder / "selection.json").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Run the offline integration test and all unit tests**

```bash
python -m pytest tests/unit tests/integration/test_prepare_event_pipeline.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit the working offline Milestone 1 pipeline**

```bash
git add src/pec_lab/historical/event_loader.py src/pec_lab/cli/prepare_event.py tests/integration/test_prepare_event_pipeline.py
git commit -m "feat: orchestrate historical event preparation"
```

---

### Task 10: Run the real 28 July 2024 acceptance workflow and freeze the first real scenario

**Files:**
- Modify: `README.md`
- Create: `tests/integration/test_real_aemo_catalog_smoke.py`
- Create dynamically and commit compact outputs under: `scenarios/2024-07-28-sa-scarcity/<selected-HHMM>/`
- Do not commit: `data/raw/**`, `data/cache/**`

**Interfaces:**
- Consumes: the completed Milestone 1 pipeline.
- Produces: the first real AEMO-backed selected interval fixture and reproducibility instructions.

- [ ] **Step 1: Add a live-source smoke test that is skipped unless explicitly enabled**

Create `tests/integration/test_real_aemo_catalog_smoke.py`:

```python
import os
from datetime import date
from pathlib import Path

import pytest

from pec_lab.data.catalog import nemde_daily_archive
from pec_lab.data.download import download_immutable


@pytest.mark.real_aemo
def test_real_28_july_nemde_archive_downloads_to_immutable_cache(tmp_path: Path):
    if os.environ.get("PEC_LAB_RUN_REAL_AEMO") != "1":
        pytest.skip("set PEC_LAB_RUN_REAL_AEMO=1 to use live AEMO data")

    spec = nemde_daily_archive(date(2024, 7, 28))
    path = download_immutable(spec, tmp_path)

    assert path.name == "NemSpdOutputs_20240728_loaded.zip"
    assert path.stat().st_size > 100_000_000
```

- [ ] **Step 2: Run all offline tests before any large download**

```bash
python -m pytest -m "not real_aemo" -v
```

Expected: PASS with no failures.

- [ ] **Step 3: Run the real event preparation**

Run from the repository root:

```bash
python -m pec_lab.cli.prepare_event \
  --date 2024-07-28 \
  --event-id 2024-07-28-sa-scarcity \
  --start 17:00 \
  --end 21:00
```

Expected source downloads are the one 28 July NEMDE daily archive plus the seven July MMS table archives listed in the Global Constraints. The command should create exactly one selected-interval folder under `scenarios/2024-07-28-sa-scarcity/` and print the selection rationale.

- [ ] **Step 4: Verify provenance and scientific acceptance mechanically**

Run this validation script without editing its assertions:

```bash
python - <<'PY'
import json
from pathlib import Path

import pandas as pd
import yaml

root = Path("scenarios/2024-07-28-sa-scarcity")
folders = sorted(path for path in root.iterdir() if path.is_dir())
assert len(folders) == 1, folders
folder = folders[0]
scenario = yaml.safe_load((folder / "scenario.yaml").read_text(encoding="utf-8"))
manifest = json.loads((folder / "source_manifest.json").read_text(encoding="utf-8"))
selection = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
diagnostics = pd.read_parquet(folder / "diagnostics.parquet")

assert scenario["event_id"] == "2024-07-28-sa-scarcity"
assert scenario["historical_solver_status"] == "not_run"
assert scenario["pec_counterfactual_status"] == "not_run"
assert len(manifest["artifacts"]) == 8
assert all(len(item["sha256"]) == 64 for item in manifest["artifacts"])
assert all(item["size_bytes"] > 0 for item in manifest["artifacts"])
assert len(diagnostics) == 49
assert diagnostics["interval"].min().strftime("%H:%M") == "17:00"
assert diagnostics["interval"].max().strftime("%H:%M") == "21:00"
assert selection["selector_version"] == "v1"
assert scenario["selected_interval"] == selection["selected_interval"]
assert float(diagnostics["sa_rrp"].max()) > 5000.0
assert (folder / "historical" / "energy_price_bids.parquet").exists()
assert (folder / "historical" / "constraint_rhs.parquet").exists()
assert (folder / "actual" / "prices.parquet").exists()
assert (folder / "actual" / "dispatch.parquet").exists()
assert (folder / "actual" / "interconnectors.parquet").exists()
assert (folder / "actual" / "constraints.parquet").exists()

print("Milestone 1 acceptance PASS")
print("Selected interval:", scenario["selected_interval"])
print("Selection reason:", selection["reason"])
PY
```

If this fails because a source schema differs from the synthetic test fixtures, fix the AEMO adapter and add a regression fixture for the discovered schema difference. Do not modify raw source data and do not weaken the acceptance assertion merely to obtain PASS.

- [ ] **Step 5: Re-run the same command with downloads disabled to prove reproducibility from cache**

```bash
python -m pec_lab.cli.prepare_event \
  --date 2024-07-28 \
  --event-id 2024-07-28-sa-scarcity \
  --start 17:00 \
  --end 21:00 \
  --no-download
```

Expected: it selects the same interval and produces byte-equivalent JSON/YAML/Parquet content for the compact fixture, except manifest `downloaded_at_utc` values remain those of the immutable cached source files rather than the rerun time.

- [ ] **Step 6: Add exact usage and data-volume notes to README**

Append:

```markdown
## Milestone 1: prepare the 28 July 2024 event

```bash
python -m pec_lab.cli.prepare_event \
  --date 2024-07-28 \
  --event-id 2024-07-28-sa-scarcity \
  --start 17:00 \
  --end 21:00
```

The command downloads one AEMO NEMDE daily archive plus selected July MMSDM table archives, stores those bytes under `data/raw/`, extracts NEMDE interval files under `data/cache/`, calculates event-selection diagnostics for all 49 five-minute intervals, and writes one compact selected-interval fixture under `scenarios/`.

Raw AEMO archives and extraction caches are intentionally excluded from Git. The selected scenario manifest, selection metadata, and compact interval Parquet files are committed so the analytical input is reviewable without checking large archives into version control.

Use `--no-download` to require the immutable raw cache to already exist.
```

When inserting the nested code fence into README, use a four-space indented shell example instead of nested triple backticks if the surrounding Markdown renderer treats the snippet above literally.

- [ ] **Step 7: Run the full Milestone 1 verification suite**

```bash
python -m pytest -m "not real_aemo" -v
PEC_LAB_RUN_REAL_AEMO=1 python -m pytest tests/integration/test_real_aemo_catalog_smoke.py -v
```

Expected: all offline tests PASS; the live NEMDE smoke test PASSes when AEMO is reachable.

- [ ] **Step 8: Inspect Git status to ensure raw/cache data is excluded**

```bash
git status --short
```

Expected: source code, tests, README, and compact `scenarios/2024-07-28-sa-scarcity/<selected-HHMM>/` files may appear. No file under `data/raw/` or `data/cache/` appears.

- [ ] **Step 9: Commit the accepted real scenario**

```bash
git add README.md tests/integration/test_real_aemo_catalog_smoke.py scenarios/2024-07-28-sa-scarcity
git commit -m "data: freeze 28 July 2024 diagnostic interval"
```

---

## Milestone 1 completion checklist

Milestone 1 is complete only when every item below is true:

- [ ] `python -m pytest -m "not real_aemo" -v` passes.
- [ ] The live NEMDE smoke test passes when AEMO is reachable.
- [ ] Eight source artifacts are recorded in `source_manifest.json` with SHA-256 hashes.
- [ ] The 17:00–21:00 event contains exactly 49 interval diagnostics.
- [ ] The selector version is `v1` and selection is deterministic on a cached rerun.
- [ ] The selected fixture contains interval-specific NEMDE bids/constraint inputs plus AEMO actual prices, dispatch, interconnector and constraint outputs.
- [ ] `historical_solver_status` is `not_run`.
- [ ] `pec_counterfactual_status` is `not_run`.
- [ ] No raw AEMO archive or NEMDE extraction cache is tracked by Git.
- [ ] The selection rationale explicitly distinguishes diagnostic high-price bid exposure from true marginal-price reconstruction.
- [ ] The accepted real scenario is committed as a compact regression input for the Milestone 2 historical solver plan.

## Explicit non-goals of this plan

This plan does not create `engine/`, `validation/`, `pec/`, `analysis/`, or `web/` implementation beyond what is necessary to prepare the selected historical interval. It does not construct a `SpotMarket`, dispatch Nempy, derive a historical validation grade, calculate a PEC flow, alter a constraint for PEC, estimate counterfactual RRP, or build any dashboard.

The next plan begins only after this milestone is accepted and should cover **Milestone 2 — whole-NEM historical reconstruction and validation of the selected 28 July 2024 interval**.
