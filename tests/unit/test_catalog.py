from datetime import date

from pec_lab.data.catalog import (
    milestone1_archive_specs,
    mms_monthly_archive,
    nemde_daily_archive,
)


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


def test_mms_monthly_archive_matches_aemo_july_2024_path():
    spec = mms_monthly_archive("DISPATCHPRICE", 2024, 7)

    assert spec.filename == "PUBLIC_DVD_DISPATCHPRICE_202407010000.zip"
    assert spec.url == (
        "https://www.nemweb.com.au/Data_Archive/Wholesale_Electricity/"
        "MMSDM/2024/MMSDM_2024_07/MMSDM_Historical_Data_SQLLoader/DATA/"
        "PUBLIC_DVD_DISPATCHPRICE_202407010000.zip"
    )
    assert spec.coverage_start == "2024-07-01"
    assert spec.coverage_end == "2024-07-31"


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
