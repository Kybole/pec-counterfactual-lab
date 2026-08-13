from datetime import date
from pathlib import Path

import pandas as pd

from pec_lab.data.nemde import NemdeIntervalReader, extract_nemde_loaded_files
from pec_lab.domain.time import EventWindow, parse_hhmm


class FakeManager:
    def __init__(self):
        self.loaded = None

    def load_interval(self, interval):
        self.loaded = interval

    def get_unit_price_bids(self):
        return pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "PRICEBAND1": [100.0]})

    def get_unit_volume_bids(self):
        return pd.DataFrame({"DUID": ["SAGEN1"], "BIDTYPE": ["ENERGY"], "BANDAVAIL1": [100.0]})

    def get_unit_initial_conditions(self):
        return pd.DataFrame({"DUID": ["SAGEN1"], "INITIALMW": [80.0]})

    def get_UIGF_values(self):
        return pd.DataFrame({"DUID": [], "UIGF": []})

    def get_constraint_rhs(self):
        return pd.DataFrame({"set": ["H_TEST"], "rhs": [50.0]})

    def get_constraint_type(self):
        return pd.DataFrame({"set": ["H_TEST"], "type": ["LE"], "cost": [1.0]})

    def get_constraint_unit_lhs(self):
        return pd.DataFrame({"set": ["H_TEST"], "unit": ["SAGEN1"], "service": ["energy"], "coefficient": [1.0]})

    def get_constraint_interconnector_lhs(self):
        return pd.DataFrame({"set": [], "interconnector": [], "coefficient": []})

    def get_constraint_region_lhs(self):
        return pd.DataFrame({"set": [], "region": [], "service": [], "coefficient": []})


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
