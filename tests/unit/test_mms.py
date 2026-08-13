from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from pec_lab.data.mms import load_event_tables, parse_mms_zip
from pec_lab.domain.time import EventWindow, parse_hhmm

FIXTURES = Path("tests/fixtures/mms")


LIVE_MMSDM_CONTRACTS = {
    "DISPATCHPRICE": ("DISPATCH", "PRICE"),
    "DISPATCHINTERCONNECTORRES": ("DISPATCH", "INTERCONNECTORRES"),
    "DISPATCHCONSTRAINT": ("DISPATCH", "CONSTRAINT"),
    "DISPATCHLOAD": ("DISPATCH", "UNIT_SOLUTION"),
    "DISPATCHREGIONSUM": ("DISPATCH", "REGIONSUM"),
    "DUDETAILSUMMARY": ("PARTICIPANT_REGISTRATION", "DUDETAILSUMMARY"),
    "INTERCONNECTOR": ("MARKET_CONFIG", "INTERCONNECTOR"),
}


def _write_mms_zip(path: Path, record_class: str, record_type: str) -> None:
    archive_member = f"PUBLIC_DVD_{path.stem.removeprefix('live_')}.CSV"
    contents = "\n".join(
        [
            f"I,{record_class},{record_type},1,ID,REGIONFROM,REGIONTO",
            f"D,{record_class},{record_type},1,TEST,NSW1,SA1",
        ]
    )
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(archive_member, contents)


@pytest.mark.parametrize("table_name,record_class,record_type", [
    (table_name, *contract) for table_name, contract in LIVE_MMSDM_CONTRACTS.items()
])
def test_parse_mms_zip_accepts_live_mmsdm_record_contracts(
    tmp_path: Path,
    table_name: str,
    record_class: str,
    record_type: str,
):
    path = tmp_path / f"live_{table_name}.zip"
    _write_mms_zip(path, record_class, record_type)

    frame = parse_mms_zip(path, table_name)

    assert list(frame.columns) == ["ID", "REGIONFROM", "REGIONTO"]
    assert frame.to_dict("records") == [{"ID": "TEST", "REGIONFROM": "NSW1", "REGIONTO": "SA1"}]


@pytest.mark.parametrize("table_name,record_class,record_type", [
    ("DUDETAILSUMMARY", "DISPATCH", "DUDETAILSUMMARY"),
    ("INTERCONNECTOR", "DISPATCH", "INTERCONNECTOR"),
])
def test_parse_mms_zip_rejects_a_matching_record_type_in_the_wrong_section(
    tmp_path: Path,
    table_name: str,
    record_class: str,
    record_type: str,
):
    path = tmp_path / f"wrong_section_{table_name}.zip"
    _write_mms_zip(path, record_class, record_type)

    with pytest.raises(ValueError, match=f"No I record found for {table_name}"):
        parse_mms_zip(path, table_name)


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
