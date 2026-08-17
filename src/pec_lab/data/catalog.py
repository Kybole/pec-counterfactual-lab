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

MILESTONE2_MMS_TABLES: tuple[str, ...] = (
    "MNSP_INTERCONNECTOR",
    "INTERCONNECTORCONSTRAINT",
    "LOSSMODEL",
    "LOSSFACTORMODEL",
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


def milestone2_archive_specs(day: date) -> tuple[ArchiveSpec, ...]:
    tables = (
        "DUDETAILSUMMARY",
        "DISPATCHLOAD",
        "MNSP_INTERCONNECTOR",
        "INTERCONNECTORCONSTRAINT",
        "INTERCONNECTOR",
        "DISPATCHREGIONSUM",
        "LOSSMODEL",
        "LOSSFACTORMODEL",
    )
    return tuple(mms_monthly_archive(table, day.year, day.month) for table in tables)
