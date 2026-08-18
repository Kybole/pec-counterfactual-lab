"""Nempy-backed implementation of the :class:`DispatchEngine` protocol.

All direct nempy solve imports live in this module only (AGENTS.md rule 7).
The pipeline mirrors nempy 3.0.3's documented "Recreating Historical
Dispatch" example (the detailed example shipped in the nempy distribution
and published at https://nempy.readthedocs.io/en/latest/examples.html),
adapted to read from the project's immutable local XML cache and the
sqlite database produced by ``build_solver_database``.
"""

from __future__ import annotations

import sqlite3
from importlib.metadata import version as _distribution_version
from pathlib import Path

import pandas as pd
from nempy import markets
from nempy.historical_inputs import (
    constraints,
    demand,
    interconnectors,
    loaders,
    mms_db,
    units,
    xml_cache,
)

from pec_lab.domain.results import DispatchResult, HistoricalCaseSource

# Values used by nempy's documented historical dispatch example for the
# over-constrained dispatch rerun. They are only applied when AEMO itself
# used the rerun process for the interval.
_ENERGY_MARKET_FLOOR_PRICE = -1000.0
_ENERGY_MARKET_CEILING_PRICE = 17500.0
_FCAS_MARKET_CEILING_PRICE = 1000.0

_FAST_START_COMMITMENT_COLUMNS = [
    "unit",
    "end_mode",
    "time_in_end_mode",
    "mode_two_length",
    "mode_four_length",
    "min_loading",
]
_FAST_START_RAMP_COLUMNS = [
    "unit",
    "end_mode",
    "time_since_end_of_mode_two",
    "min_loading",
]


def nempy_version() -> str:
    """Installed nempy distribution version.

    Exposed from the engine adapter so provenance writers outside
    ``engine/`` never touch nempy directly (AGENTS.md rule 7).
    """
    return _distribution_version("nempy")


def xml_cache_file_name(cache_dir: Path, interval_string: str) -> str:
    """NEMDE XML cache file name nempy resolves for an interval.

    Returns the on-disk name when present (which may be the ``_OCD``
    variant), otherwise the canonical plain ``.loaded`` name the solve
    would require. Never downloads.
    """
    manager = xml_cache.XMLCacheManager(str(cache_dir))
    manager.interval = interval_string
    name = manager.get_file_name()
    if not (Path(cache_dir) / name).exists():
        name = name.replace("_OCD.loaded", ".loaded")
    return name


def _net_interconnector_flows(
    link_flows: pd.DataFrame, interconnector_definitions: pd.DataFrame
) -> pd.DataFrame:
    """Net per-link solved flows into one AEMO-convention row per interconnector.

    nempy's SpotMarket returns MNSP interconnectors as one row per link
    (e.g. Basslink T-V-MNSP1 as BLNKTAS and BLNKVIC, one per direction),
    which is a solver-internal representation. The domain-level
    ``DispatchResult`` reports each interconnector's net flow in the AEMO
    MWFLOW sign convention (positive from the registered from-region to the
    registered to-region).

    The mapping from a link's flow to the interconnector's convention is the
    ``generic_constraint_factor`` nempy carries from the AEMO
    ``MNSP_INTERCONNECTOR.LHSFACTOR`` field (+1 for links aligned with the
    registered direction and for all regulated interconnectors, -1 for
    reverse links such as BLNKVIC). This is the same factor NEMDE uses to
    evaluate interconnector terms of generic constraints, so netted flows
    remain consistent with the constraint LHS coefficient tables.

    Losses are physical MW per link and are summed unsigned.
    """
    factors = interconnector_definitions.set_index("link")[
        "generic_constraint_factor"
    ].astype(float)
    signed = link_flows.copy()
    signed["flow"] = signed["flow"] * signed["link"].map(factors)
    return (
        signed.groupby("interconnector", as_index=False)
        .agg(flow=("flow", "sum"), losses=("losses", "sum"))
        .loc[:, ["interconnector", "flow", "losses"]]
    )


def _make_xml_cache_manager(
    cache_dir: Path, interval_string: str
) -> xml_cache.XMLCacheManager:
    """Open the pre-populated NEMDE XML cache without ever downloading.

    Raises FileNotFoundError naming the interval and the expected cache
    file if the interval's ``.loaded`` file is absent, so a missing local
    cache can never silently trigger nempy's NEMWeb download path.
    """
    manager = xml_cache.XMLCacheManager(str(cache_dir))
    manager.interval = interval_string
    if not manager.interval_inputs_in_cache():
        # get_file_name falls back to the "_OCD" variant when the plain
        # file is absent; report the canonical name in the error.
        expected_name = manager.get_file_name().replace("_OCD.loaded", ".loaded")
        raise FileNotFoundError(
            f"NEMDE XML cache file '{expected_name}' for interval "
            f"'{interval_string}' not found in '{cache_dir}'. The XML cache "
            "is a read-only input; populate it before solving."
        )
    return manager


class NempyDispatchEngine:
    """Solves one historical NEM dispatch interval with nempy's SpotMarket."""

    def __init__(self, solver_name: str = "CBC") -> None:
        self.solver_name = solver_name

    def solve_historical(self, case: HistoricalCaseSource) -> DispatchResult:
        interval_string = case.interval_string()
        xml_cache_manager = _make_xml_cache_manager(
            case.xml_cache_dir, interval_string
        )
        connection = sqlite3.connect(str(case.mms_db_path))
        try:
            mms_db_manager = mms_db.DBManager(connection=connection)
            raw_inputs_loader = loaders.RawInputsLoader(
                nemde_xml_cache_manager=xml_cache_manager,
                market_management_system_database=mms_db_manager,
            )
            raw_inputs_loader.set_interval(interval_string)

            unit_inputs = units.UnitData(raw_inputs_loader)
            interconnector_inputs = interconnectors.InterconnectorData(
                raw_inputs_loader
            )
            constraint_inputs = constraints.ConstraintData(raw_inputs_loader)
            demand_inputs = demand.DemandData(raw_inputs_loader)

            market = markets.SpotMarket(
                market_regions=list(case.regions),
                unit_info=unit_inputs.get_unit_info(),
            )
            market.solver_name = self.solver_name

            violation_prices = constraint_inputs.get_constraint_violation_prices()

            self._apply_bids(market, unit_inputs)
            self._apply_unit_capacity_constraints(
                market, unit_inputs, violation_prices
            )
            fast_start_profiles = self._apply_ramp_rates_first_run(
                market, unit_inputs, violation_prices
            )
            self._apply_fcas(
                market, unit_inputs, fast_start_profiles, violation_prices
            )
            interconnector_definitions = (
                interconnector_inputs.get_interconnector_definitions()
            )
            self._apply_network(
                market, interconnector_inputs, interconnector_definitions
            )
            generic_rhs = self._apply_generic_constraints(market, constraint_inputs)
            self._apply_demand_and_tie_breaks(
                market, demand_inputs, violation_prices
            )

            # First dispatch without fast start constraints; its unit
            # dispatch drives the fast start commitment decisions.
            market.dispatch()
            self._apply_fast_start_second_run(market, unit_inputs, violation_prices)

            over_constrained_rerun = (
                constraint_inputs.is_over_constrained_dispatch_rerun()
            )
            if over_constrained_rerun:
                market.dispatch(
                    allow_over_constrained_dispatch_re_run=True,
                    energy_market_floor_price=_ENERGY_MARKET_FLOOR_PRICE,
                    energy_market_ceiling_price=_ENERGY_MARKET_CEILING_PRICE,
                    fcas_market_ceiling_price=_FCAS_MARKET_CEILING_PRICE,
                )
            else:
                market.dispatch(allow_over_constrained_dispatch_re_run=False)

            return self._assemble_result(
                market,
                case,
                generic_rhs,
                interconnector_definitions,
                over_constrained_rerun=over_constrained_rerun,
            )
        finally:
            connection.close()

    @staticmethod
    def _apply_bids(market: markets.SpotMarket, unit_inputs: units.UnitData) -> None:
        volume_bids, price_bids = unit_inputs.get_processed_bids()
        market.set_unit_volume_bids(volume_bids)
        market.set_unit_price_bids(price_bids)

    @staticmethod
    def _apply_unit_capacity_constraints(
        market: markets.SpotMarket,
        unit_inputs: units.UnitData,
        violation_prices: dict,
    ) -> None:
        market.set_unit_bid_capacity_constraints(
            unit_inputs.get_unit_bid_availability(),
            violation_cost=violation_prices["unit_capacity"],
        )
        market.set_unconstrained_intermittent_generation_forecast_constraint(
            unit_inputs.get_unit_uigf_limits(),
            violation_cost=violation_prices["uigf"],
        )

    @staticmethod
    def _apply_ramp_rates_first_run(
        market: markets.SpotMarket,
        unit_inputs: units.UnitData,
        violation_prices: dict,
    ) -> pd.DataFrame:
        fast_start_profiles = unit_inputs.get_fast_start_profiles_for_dispatch()
        market.set_unit_ramp_rate_constraints(
            unit_inputs.get_bid_ramp_rates(),
            unit_inputs.get_scada_ramp_rates(),
            fast_start_profiles,
            run_type="fast_start_first_run",
            violation_cost=violation_prices["ramp_rate"],
        )
        return fast_start_profiles

    @staticmethod
    def _apply_fcas(
        market: markets.SpotMarket,
        unit_inputs: units.UnitData,
        fast_start_profiles: pd.DataFrame,
        violation_prices: dict,
    ) -> None:
        unit_inputs.add_fcas_trapezium_constraints()
        market.set_fcas_max_availability(
            unit_inputs.get_fcas_max_availability(),
            violation_cost=violation_prices["fcas_max_avail"],
        )
        market.set_energy_and_regulation_capacity_constraints(
            unit_inputs.get_fcas_regulation_trapeziums(),
            violation_cost=violation_prices["fcas_profile"],
        )
        market.set_joint_ramping_constraints_reg(
            unit_inputs.get_scada_ramp_rates(inlude_initial_output=True),
            fast_start_profiles,
            run_type="fast_start_first_run",
            violation_cost=violation_prices["fcas_profile"],
        )
        market.set_joint_capacity_constraints(
            unit_inputs.get_contingency_services(),
            violation_cost=violation_prices["fcas_profile"],
        )

    @staticmethod
    def _apply_network(
        market: markets.SpotMarket,
        interconnector_inputs: interconnectors.InterconnectorData,
        interconnector_definitions: pd.DataFrame,
    ) -> None:
        market.set_interconnectors(interconnector_definitions)
        loss_functions, interpolation_break_points = (
            interconnector_inputs.get_interconnector_loss_model()
        )
        market.set_interconnector_losses(loss_functions, interpolation_break_points)

    @staticmethod
    def _apply_generic_constraints(
        market: markets.SpotMarket,
        constraint_inputs: constraints.ConstraintData,
    ) -> pd.DataFrame:
        violation_costs = constraint_inputs.get_violation_costs()
        market.set_fcas_requirements_constraints(
            constraint_inputs.get_fcas_requirements(),
            violation_cost=violation_costs,
        )
        generic_rhs = (
            constraint_inputs.get_rhs_and_type_excluding_regional_fcas_constraints()
        )
        market.set_generic_constraints(generic_rhs, violation_cost=violation_costs)
        market.link_units_to_generic_constraints(constraint_inputs.get_unit_lhs())
        market.link_interconnectors_to_generic_constraints(
            constraint_inputs.get_interconnector_lhs()
        )
        return generic_rhs

    @staticmethod
    def _apply_demand_and_tie_breaks(
        market: markets.SpotMarket,
        demand_inputs: demand.DemandData,
        violation_prices: dict,
    ) -> None:
        market.set_demand_constraints(
            demand_inputs.get_operational_demand(),
            violation_cost=violation_prices["regional_demand"],
        )
        market.set_tie_break_constraints(violation_prices["tiebreak"])

    @staticmethod
    def _apply_fast_start_second_run(
        market: markets.SpotMarket,
        unit_inputs: units.UnitData,
        violation_prices: dict,
    ) -> None:
        unconstrained_dispatch = market.get_unit_dispatch()
        fast_start_profiles = unit_inputs.get_fast_start_profiles_for_dispatch(
            unconstrained_dispatch
        )
        market.set_fast_start_constraints(
            fast_start_profiles.loc[:, _FAST_START_COMMITMENT_COLUMNS],
            violation_cost=violation_prices["fast_start"],
        )
        second_run_profiles = fast_start_profiles.loc[:, _FAST_START_RAMP_COLUMNS]
        market.set_unit_ramp_rate_constraints(
            unit_inputs.get_bid_ramp_rates(),
            unit_inputs.get_scada_ramp_rates(),
            second_run_profiles,
            run_type="fast_start_second_run",
            violation_cost=violation_prices["ramp_rate"],
        )
        market.set_joint_ramping_constraints_reg(
            unit_inputs.get_scada_ramp_rates(inlude_initial_output=True),
            second_run_profiles,
            run_type="fast_start_second_run",
            violation_cost=violation_prices["fcas_profile"],
        )

    def _assemble_result(
        self,
        market,
        case: HistoricalCaseSource,
        generic_rhs: pd.DataFrame,
        interconnector_definitions: pd.DataFrame,
        *,
        over_constrained_rerun: bool,
    ) -> DispatchResult:
        return DispatchResult(
            interval=case.interval,
            energy_prices=market.get_energy_prices(),
            unit_dispatch=market.get_unit_dispatch(),
            interconnector_flows=_net_interconnector_flows(
                market.get_interconnector_flows(), interconnector_definitions
            ),
            region_summary=market.get_region_dispatch_summary(),
            fcas_prices=market.get_fcas_prices(),
            generic_constraint_sets=generic_rhs,
            solver_name=self.solver_name,
            over_constrained_rerun=over_constrained_rerun,
        )
