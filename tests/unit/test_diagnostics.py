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
