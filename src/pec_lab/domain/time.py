from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

NEM_TZ = timezone(timedelta(hours=10), name="NEM")
FIVE_MINUTES = timedelta(minutes=5)


def parse_hhmm(value: str) -> time:
    parsed = datetime.strptime(value, "%H:%M").time()
    if parsed.minute % 5 != 0 or parsed.second != 0:
        raise ValueError("NEM event boundaries must fall on five-minute boundaries")
    return parsed


@dataclass(frozen=True)
class EventWindow:
    day: date
    start: time
    end: time

    def __post_init__(self) -> None:
        if any(
            boundary.minute % 5 != 0
            or boundary.second != 0
            or boundary.microsecond != 0
            for boundary in (self.start, self.end)
        ):
            raise ValueError("NEM event boundaries must fall on five-minute boundaries")
        if self.end < self.start:
            raise ValueError("EventWindow end must not precede start")

    def intervals(self) -> tuple[datetime, ...]:
        current = datetime.combine(self.day, self.start, tzinfo=NEM_TZ)
        end = datetime.combine(self.day, self.end, tzinfo=NEM_TZ)
        values: list[datetime] = []
        while current <= end:
            values.append(current)
            current += FIVE_MINUTES
        return tuple(values)
