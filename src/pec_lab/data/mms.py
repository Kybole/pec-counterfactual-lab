from __future__ import annotations

import csv
from dataclasses import dataclass
from io import TextIOWrapper
from pathlib import Path
from typing import Mapping
from zipfile import ZipFile

import pandas as pd

from pec_lab.domain.time import EventWindow, NEM_TZ


MMS_RECORD_CONTRACTS = {
    "DISPATCHPRICE": ("DISPATCH", "PRICE"),
    "DISPATCHINTERCONNECTORRES": ("DISPATCH", "INTERCONNECTORRES"),
    "DISPATCHCONSTRAINT": ("DISPATCH", "CONSTRAINT"),
    "DISPATCHLOAD": ("DISPATCH", "UNIT_SOLUTION"),
    "DISPATCHREGIONSUM": ("DISPATCH", "REGIONSUM"),
    "DUDETAILSUMMARY": ("PARTICIPANT_REGISTRATION", "DUDETAILSUMMARY"),
    "INTERCONNECTOR": ("MARKET_CONFIG", "INTERCONNECTOR"),
    "MNSP_INTERCONNECTOR": ("PARTICIPANT_REGISTRATION", "MNSP_INTERCONNECTOR"),
    "INTERCONNECTORCONSTRAINT": ("MARKET_CONFIG", "INTERCONNECTORCONSTRAINT"),
    "LOSSMODEL": ("MARKET_CONFIG", "LOSSMODEL"),
    "LOSSFACTORMODEL": ("MARKET_CONFIG", "LOSSFACTORMODEL"),
}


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
    record_contract = MMS_RECORD_CONTRACTS[table_name]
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
                if row[0] == "I" and (row[1], row[2]) == record_contract:
                    header = row[4:]
                elif row[0] == "D" and (row[1], row[2]) == record_contract:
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
        raw[name] = raw[name].drop(columns=["SETTLEMENTDATE"])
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

    interconnector_definitions = raw["INTERCONNECTOR"].rename(
        columns={"REGIONFROM": "FROMREGION", "REGIONTO": "TOREGION"}
    ).rename(columns=str.lower)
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
