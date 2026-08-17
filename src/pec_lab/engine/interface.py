from typing import Protocol

from pec_lab.domain.results import DispatchResult, HistoricalCaseSource


class DispatchEngine(Protocol):
    def solve_historical(self, case: HistoricalCaseSource) -> DispatchResult: ...
