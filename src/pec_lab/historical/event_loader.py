from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pec_lab.data import manifest as manifest_provenance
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
    manifest_provenance.assert_clean_generation_inputs()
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
        nemde=selected_nemde,
        manifest=manifest,
        scenarios_root=config.scenarios_root,
    )
