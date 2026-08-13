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


def _duid_bid_exposure(
    target_mw: float, prices: pd.Series, volumes: pd.Series, threshold: float
) -> tuple[float, float | None]:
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


def _required_row(frame: pd.DataFrame, key_column: str, key: str, interval) -> pd.Series:
    matches = frame.loc[frame[key_column].eq(key)]
    if matches.empty:
        raise ValueError(f"Missing {key} for interval {interval}")
    return matches.iloc[0]


def _optional_row(frame: pd.DataFrame, key_column: str, key: str) -> pd.Series | None:
    matches = frame.loc[frame[key_column].eq(key)]
    return None if matches.empty else matches.iloc[0]


def build_event_diagnostics(
    window: EventWindow,
    tables: EventTables,
    nemde_reader: IntervalReader,
    high_price_threshold: float = 1000.0,
) -> EventDiagnostics:
    """Build event-selection diagnostics from AEMO actuals and interval bids.

    `sa_high_price_dispatch_mw` and `sa_max_dispatched_offer_price` are ranking
    features only. They approximate where each dispatched SA DUID sits within its
    own energy offer volumes; they do not identify the NEMDE marginal unit or
    reconstruct regional price formation.
    """
    rows: list[dict[str, object]] = []
    for interval in window.intervals():
        price_rows = tables.prices.loc[tables.prices["settlementdate"].eq(interval)]
        prices = price_rows.set_index("regionid")["rrp"]
        missing_regions = {"SA1", "NSW1", "VIC1"}.difference(prices.index)
        if missing_regions:
            raise ValueError(f"Missing {min(missing_regions)} for interval {interval}")
        sa_rrp = prices["SA1"]
        nsw_rrp = prices["NSW1"]
        vic_rrp = prices["VIC1"]

        ic_rows = tables.interconnectors.loc[tables.interconnectors["settlementdate"].eq(interval)]
        heywood = _required_row(ic_rows, "interconnectorid", "V-SA", interval)
        murraylink = _optional_row(ic_rows, "interconnectorid", "V-S-MNSP1")
        vni = _optional_row(ic_rows, "interconnectorid", "VIC1-NSW1")

        constraint_rows = tables.constraints.loc[tables.constraints["settlementdate"].eq(interval)]
        binding = constraint_rows.loc[constraint_rows["marginalvalue"].fillna(0.0) > 1e-6]

        sa_duids = set(tables.duid_regions.loc[tables.duid_regions["regionid"].eq("SA1"), "duid"])
        actual = tables.dispatch.loc[
            tables.dispatch["settlementdate"].eq(interval)
            & tables.dispatch["duid"].isin(sa_duids)
        ]
        bid_prices, bid_volumes = _energy_bid_rows(nemde_reader.read(interval))
        prices_by_duid = bid_prices.set_index("DUID")
        volumes_by_duid = bid_volumes.set_index("DUID")
        high_price_mw = 0.0
        dispatched_prices: list[float] = []
        for dispatch in actual.itertuples(index=False):
            duid = dispatch.duid
            if duid not in prices_by_duid.index or duid not in volumes_by_duid.index:
                continue
            price_bands = prices_by_duid.loc[duid]
            volume_bands = volumes_by_duid.loc[duid]
            if isinstance(price_bands, pd.DataFrame) or isinstance(volume_bands, pd.DataFrame):
                raise ValueError(f"Expected one energy bid row for {duid} at interval {interval}")
            exposure, highest_price = _duid_bid_exposure(
                dispatch.totalcleared, price_bands, volume_bands, high_price_threshold
            )
            high_price_mw += exposure
            if highest_price is not None and pd.notna(highest_price):
                dispatched_prices.append(highest_price)

        rows.append({
            "interval": interval,
            "sa_rrp": sa_rrp,
            "nsw_rrp": nsw_rrp,
            "vic_rrp": vic_rrp,
            "nsw_sa_abs_spread": abs(nsw_rrp - sa_rrp),
            "heywood_flow_mw": heywood["mwflow"],
            "heywood_headroom_mw": directional_headroom_mw(
                heywood["mwflow"], heywood["exportlimit"], heywood["importlimit"]
            ),
            "murraylink_flow_mw": murraylink["mwflow"] if murraylink is not None else np.nan,
            "murraylink_headroom_mw": (
                directional_headroom_mw(
                    murraylink["mwflow"], murraylink["exportlimit"], murraylink["importlimit"]
                )
                if murraylink is not None
                else np.nan
            ),
            "vni_flow_mw": vni["mwflow"] if vni is not None else np.nan,
            "binding_constraint_count": len(binding),
            "max_constraint_marginal_value": binding["marginalvalue"].max() if not binding.empty else 0.0,
            "sa_high_price_dispatch_mw": high_price_mw,
            "sa_max_dispatched_offer_price": max(dispatched_prices, default=None),
        })
    return EventDiagnostics(pd.DataFrame(rows, columns=[
        "interval",
        "sa_rrp",
        "nsw_rrp",
        "vic_rrp",
        "nsw_sa_abs_spread",
        "heywood_flow_mw",
        "heywood_headroom_mw",
        "murraylink_flow_mw",
        "murraylink_headroom_mw",
        "vni_flow_mw",
        "binding_constraint_count",
        "max_constraint_marginal_value",
        "sa_high_price_dispatch_mw",
        "sa_max_dispatched_offer_price",
    ]))
