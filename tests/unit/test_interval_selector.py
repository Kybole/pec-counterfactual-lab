import pandas as pd

from pec_lab.domain.time import NEM_TZ
from pec_lab.historical.diagnostics import EventDiagnostics
from pec_lab.historical.interval_selector import SELECTOR_VERSION, select_diagnostic_interval


def test_selector_balances_price_and_network_diagnostic_value():
    intervals = pd.to_datetime([
        "2024-07-28 18:55:00",
        "2024-07-28 19:00:00",
        "2024-07-28 19:05:00",
    ]).tz_localize(NEM_TZ)
    frame = pd.DataFrame({
        "interval": intervals,
        "sa_rrp": [15000.0, 12000.0, 9000.0],
        "nsw_sa_abs_spread": [14500.0, 11800.0, 8800.0],
        "heywood_headroom_mw": [200.0, 5.0, 100.0],
        "murraylink_headroom_mw": [100.0, 5.0, 100.0],
        "binding_constraint_count": [1, 5, 1],
        "max_constraint_marginal_value": [10.0, 1000.0, 20.0],
        "sa_high_price_dispatch_mw": [5.0, 80.0, 10.0],
        "sa_max_dispatched_offer_price": [15000.0, 12000.0, 9000.0],
    })

    result = select_diagnostic_interval(EventDiagnostics(frame))

    assert SELECTOR_VERSION == "v1"
    assert result.selected_interval.strftime("%H:%M") == "19:00"
    assert result.top_candidates.iloc[0]["interval"].strftime("%H:%M") == "19:00"
    assert "network pressure" in result.reason


def test_selector_breaks_exact_score_ties_by_earliest_interval():
    intervals = pd.to_datetime(["2024-07-28 19:00:00", "2024-07-28 19:05:00"]).tz_localize(NEM_TZ)
    same = [1.0, 1.0]
    frame = pd.DataFrame({
        "interval": intervals,
        "sa_rrp": same,
        "nsw_sa_abs_spread": same,
        "heywood_headroom_mw": same,
        "murraylink_headroom_mw": same,
        "binding_constraint_count": same,
        "max_constraint_marginal_value": same,
        "sa_high_price_dispatch_mw": same,
        "sa_max_dispatched_offer_price": same,
    })

    result = select_diagnostic_interval(EventDiagnostics(frame))

    assert result.selected_interval.strftime("%H:%M") == "19:00"
