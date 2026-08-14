from datetime import date, time, timedelta

import pytest

from pec_lab.domain.time import EventWindow, NEM_TZ, parse_hhmm


def test_event_window_returns_49_inclusive_five_minute_intervals():
    window = EventWindow(
        day=date(2024, 7, 28),
        start=parse_hhmm("17:00"),
        end=parse_hhmm("21:00"),
    )

    intervals = window.intervals()

    assert len(intervals) == 49
    assert intervals[0].strftime("%Y-%m-%d %H:%M") == "2024-07-28 17:00"
    assert intervals[-1].strftime("%Y-%m-%d %H:%M") == "2024-07-28 21:00"
    assert all(interval.utcoffset() == timedelta(hours=10) for interval in intervals)


def test_event_window_rejects_non_five_minute_boundaries():
    with pytest.raises(ValueError, match="five-minute"):
        EventWindow(
            day=date(2024, 7, 28),
            start=parse_hhmm("17:02"),
            end=parse_hhmm("21:00"),
        )


@pytest.mark.parametrize("boundary", [time(17, 0, 1), time(17, 0, 0, 1)])
def test_event_window_rejects_sub_minute_boundaries(boundary):
    with pytest.raises(ValueError, match="five-minute"):
        EventWindow(
            day=date(2024, 7, 28),
            start=boundary,
            end=parse_hhmm("21:00"),
        )
