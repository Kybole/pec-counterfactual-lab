from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

import pandas as pd

from pec_lab.historical.diagnostics import EventDiagnostics

SELECTOR_VERSION = "v1"
SELECTOR_WEIGHTS = MappingProxyType({
    "sa_rrp": 0.30,
    "nsw_sa_abs_spread": 0.20,
    "network_pressure": 0.20,
    "constraint_pressure": 0.20,
    "bid_exposure": 0.10,
})


@dataclass(frozen=True)
class SelectionResult:
    selected_interval: datetime
    score: float
    top_candidates: pd.DataFrame
    reason: str


def _pct_rank(series: pd.Series, ascending: bool = True) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce").fillna(0.0)
    return numeric.rank(method="average", pct=True, ascending=ascending)


def select_diagnostic_interval(diagnostics: EventDiagnostics) -> SelectionResult:
    frame = diagnostics.intervals.copy()
    if frame.empty:
        raise ValueError("Cannot select an interval from empty diagnostics")

    frame["network_headroom_mw"] = frame[["heywood_headroom_mw", "murraylink_headroom_mw"]].min(axis=1)
    frame["network_pressure_rank"] = _pct_rank(frame["network_headroom_mw"], ascending=False)
    frame["constraint_pressure_raw"] = (
        frame["binding_constraint_count"].fillna(0.0)
        * (1.0 + frame["max_constraint_marginal_value"].fillna(0.0).clip(lower=0.0).pow(0.25))
    )
    frame["diagnostic_score"] = (
        SELECTOR_WEIGHTS["sa_rrp"] * _pct_rank(frame["sa_rrp"])
        + SELECTOR_WEIGHTS["nsw_sa_abs_spread"] * _pct_rank(frame["nsw_sa_abs_spread"])
        + SELECTOR_WEIGHTS["network_pressure"] * frame["network_pressure_rank"]
        + SELECTOR_WEIGHTS["constraint_pressure"] * _pct_rank(frame["constraint_pressure_raw"])
        + SELECTOR_WEIGHTS["bid_exposure"] * _pct_rank(frame["sa_high_price_dispatch_mw"])
    )
    ranked = frame.sort_values(["diagnostic_score", "interval"], ascending=[False, True]).reset_index(drop=True)
    selected = ranked.iloc[0]
    reason = (
        f"{selected['interval'].strftime('%Y-%m-%d %H:%M')} selected by {SELECTOR_VERSION}: "
        f"SA RRP ${selected['sa_rrp']:,.2f}, NSW-SA spread ${selected['nsw_sa_abs_spread']:,.2f}, "
        f"network pressure headroom {selected['network_headroom_mw']:,.1f} MW, "
        f"{int(selected['binding_constraint_count'])} binding constraints, and "
        f"{selected['sa_high_price_dispatch_mw']:,.1f} MW diagnostic high-price SA bid exposure."
    )
    return SelectionResult(
        selected_interval=selected["interval"].to_pydatetime(),
        score=float(selected["diagnostic_score"]),
        top_candidates=ranked.head(5).copy(),
        reason=reason,
    )
