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
