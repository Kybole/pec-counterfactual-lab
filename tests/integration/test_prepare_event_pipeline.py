import json
import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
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


def test_prepare_event_rejects_dirty_generation_inputs_before_processing(
    tmp_path: Path, monkeypatch
):
    config = PrepareEventConfig(
        event_id="2024-07-28-sa-scarcity",
        window=EventWindow(date(2024, 7, 28), parse_hhmm("17:00"), parse_hhmm("17:05")),
        raw_root=tmp_path / "data" / "raw",
        cache_root=tmp_path / "data" / "cache",
        scenarios_root=tmp_path / "scenarios",
    )

    def reject_dirty_inputs():
        raise RuntimeError("Cannot freeze with dirty generation inputs")

    def processing_must_not_start(*args, **kwargs):
        raise AssertionError("dirty generation inputs must fail before source processing")

    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs",
        reject_dirty_inputs,
    )

    with pytest.raises(RuntimeError, match="dirty generation inputs"):
        prepare_event(
            config,
            archive_specs=(object(),),
            downloader=processing_must_not_start,
        )


def test_prepare_event_writes_selected_interval_fixture_without_network(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        "pec_lab.data.manifest.assert_clean_generation_inputs",
        lambda: None,
    )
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
