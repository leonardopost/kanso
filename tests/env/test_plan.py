"""The lane formula, against hand-computed cases."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.env import Detected, Plan, plan_for
from kanso.env.envelope import MIN_DECLARED_CORES_PER_LANE, MIN_DECLARED_MEM_PER_LANE_GB


def detected(cores_total: int, mem_gb: int) -> Detected:
    """A host with only the two fields the formula reads varying."""
    return Detected(
        os="linux",
        os_version="22.04",
        arch="x86_64",
        chip="test",
        cores_perf=cores_total,
        cores_eff=0,
        cores_total=cores_total,
        mem_gb=mem_gb,
        disk_free_gb=100,
        on_ac_power=True,
        python="3.12.13",
        nautilus_version="1.231.0",
        nautilus_wheel_ok=True,
    )


def test_defaults_reserve_one_core_and_four_gigabytes() -> None:
    plan = plan_for(detected(16, 64))
    assert plan.live_colocated is False
    assert plan.reserved_cores == 1
    assert plan.reserved_mem_gb == 4
    assert plan.cores_per_lane == 2
    assert plan.mem_per_lane_gb == 4.0
    # min((16 - 1) // 2, (64 - 4) // 4) = min(7, 15) = 7
    assert plan.lanes == 7


def test_the_core_bound_branch() -> None:
    # min((16 - 1) // 2, (64 - 4) // 4) = min(7, 15): cores bind.
    assert plan_for(detected(16, 64)).lanes == 7


def test_the_memory_bound_branch() -> None:
    # min((64 - 1) // 2, (16 - 4) // 4) = min(31, 3): memory binds.
    assert plan_for(detected(64, 16)).lanes == 3


def test_a_host_too_small_for_the_formula_still_gets_one_lane() -> None:
    # min((2 - 1) // 2, (4 - 4) // 4) = min(0, 0) = 0, floored to one lane.
    assert plan_for(detected(2, 4)).lanes == 1


def test_a_host_smaller_than_the_reservation_still_gets_one_lane() -> None:
    # min((1 - 1) // 2, floor((2 - 4) / 4)) = min(0, -1) = -1, floored to one lane.
    assert plan_for(detected(1, 2)).lanes == 1


def test_the_plan_reserves_one_core_and_four_gb_and_runs_no_stage_beside_research() -> None:
    alone = plan_for(detected(16, 16))
    assert (alone.reserved_cores, alone.reserved_mem_gb) == (1, 4)
    # min((16 - 1) // 2, (16 - 4) // 4) = min(7, 3)
    assert alone.lanes == 3
    assert alone.live_colocated is False


def test_a_measured_baseline_peak_widens_each_lane() -> None:
    plan = plan_for(detected(32, 64), baseline_peak_mem_gb=6.0)
    # 1.5 x 6 = 9 GB per lane; min((32 - 1) // 2, floor(60 / 9)) = min(15, 6) = 6
    assert plan.mem_per_lane_gb == 9.0
    assert plan.lanes == 6


def test_a_small_baseline_peak_keeps_the_four_gigabyte_floor() -> None:
    plan = plan_for(detected(32, 64), baseline_peak_mem_gb=2.0)
    assert plan.mem_per_lane_gb == 4.0
    assert plan.lanes == 15


def test_the_written_memory_per_lane_reproduces_the_lane_count() -> None:
    plan = plan_for(detected(64, 64), baseline_peak_mem_gb=2.9)
    assert plan.mem_per_lane_gb == 4.35
    # min((64 - 1) // 2, floor(60 / 4.35)) = min(31, 13) = 13
    assert plan.lanes == 13
    assert plan.lanes == max(1, min(31, math.floor(60 / plan.mem_per_lane_gb)))


def test_cards_per_turn_divides_the_lane_share() -> None:
    plan = plan_for(detected(8, 16), mem_per_lane_gb=2.5, cards_per_turn=4)
    assert plan.cards_per_turn == 4
    assert plan.mem_per_lane_gb == 2.5
    assert plan.mem_per_card_gb == 0.62


@pytest.mark.parametrize(
    "cores_per_lane, cards_per_turn, lane_cores, lanes",
    [(None, 1, 2, 7), (None, 4, 5, 3), (1, 1, 1, 15), (1, 8, 8, 1), (1, 3, 3, 5)],
)
def test_a_lane_is_charged_a_core_for_every_card_its_turn_runs(
    cores_per_lane: int | None, cards_per_turn: int, lane_cores: int, lanes: int
) -> None:
    """A turn of several cards runs that many children at once. Before this the width only
    divided a lane's memory, so a host declared at one core a lane planned fifteen lanes of
    eight cards: a hundred and twenty children on fifteen cores."""
    plan = plan_for(detected(16, 256), cores_per_lane=cores_per_lane, cards_per_turn=cards_per_turn)
    assert plan.lane_cores == lane_cores
    assert plan.lanes == lanes
    assert plan.cores_per_lane == (2 if cores_per_lane is None else cores_per_lane)


def test_a_declared_memory_per_lane_replaces_the_derived_figure() -> None:
    """Measured: a 4.3 GB overlay peak charges every lane 6.45 GB, and a 16 GB machine
    then plans one lane while the hypothesis actually researching peaks at 0.25 GB."""
    derived = plan_for(detected(16, 16), baseline_peak_mem_gb=4.3)
    assert (derived.mem_per_lane_gb, derived.lanes) == (6.45, 1)

    declared = plan_for(detected(16, 16), baseline_peak_mem_gb=4.3, mem_per_lane_gb=2.0)

    # The declaration is used whole, under the recorded peak as well as over it:
    # min((16 - 1) // 2, floor(12 / 2)) = min(7, 6) = 6.
    assert declared.mem_per_lane_gb == 2.0
    assert declared.lanes == 6
    assert plan_for(detected(32, 64), mem_per_lane_gb=12.0).mem_per_lane_gb == 12.0


@pytest.mark.parametrize("declared", [0.0, -1.0, 0.25])
def test_a_declared_memory_per_lane_is_clamped_and_never_zero(declared: float) -> None:
    plan = plan_for(detected(8, 16), mem_per_lane_gb=declared)
    assert plan.mem_per_lane_gb == 0.5
    assert plan.lanes == 3  # min((8 - 1) // 2, floor(12 / 0.5)) = min(3, 24)


@pytest.mark.parametrize(
    "baseline_peak_mem_gb, per_lane, lanes", [(None, 4.0, 15), (2.0, 4.0, 15), (6.0, 9.0, 6)]
)
def test_leaving_it_unset_derives_the_figure_as_before(
    baseline_peak_mem_gb: float | None, per_lane: float, lanes: int
) -> None:
    """The figures the derivation gave before the override existed, on one host: the
    floor, the floor again under a small peak, and 1.5x a peak that clears it."""
    plan = plan_for(detected(32, 64), baseline_peak_mem_gb=baseline_peak_mem_gb)
    assert (plan.mem_per_lane_gb, plan.lanes) == (per_lane, lanes)
    assert plan == plan_for(
        detected(32, 64), baseline_peak_mem_gb=baseline_peak_mem_gb, mem_per_lane_gb=None
    )


def test_overrides_replace_every_default() -> None:
    plan = plan_for(
        detected(32, 64),
        reserved_cores=4,
        reserved_mem_gb=16,
        cores_per_lane=4,
    )
    assert (plan.reserved_cores, plan.reserved_mem_gb, plan.cores_per_lane) == (4, 16, 4)
    # min((32 - 4) // 4, (64 - 16) // 4) = min(7, 12) = 7
    assert plan.lanes == 7


def test_one_override_leaves_the_other_reservation_at_its_default() -> None:
    plan = plan_for(detected(32, 64), reserved_cores=0)
    assert plan.reserved_cores == 0
    assert plan.reserved_mem_gb == 4


@pytest.mark.parametrize(
    "cores_per_lane, charged, lanes",
    [
        (0.66, 0.66, 12),
        (0.5, 0.5, 16),
        (0.8, 0.8, 10),
        (1.0, 1, 8),
        (1.5, 1.5, 5),
        (0.01, 0.25, 32),
    ],
)
def test_a_lane_may_be_charged_part_of_a_core(
    cores_per_lane: float, charged: float, lanes: int
) -> None:
    """Measured: eight forecast lanes on eight cores used 1.2 between them, waiting on a model."""
    plan = plan_for(
        detected(8, 64), reserved_cores=0, cores_per_lane=cores_per_lane, mem_per_lane_gb=1
    )
    assert (plan.cores_per_lane, plan.lanes) == (charged, lanes)
    assert isinstance(plan.cores_per_lane, int) == (charged == int(charged))


def test_the_documented_part_core_plan_is_the_plan() -> None:
    """The figures `docs/workspace.md` gives for eight cores and 16 GB."""
    host = detected(8, 16)
    fraction = {"reserved_cores": 0, "cores_per_lane": 0.66}
    assert plan_for(host, **fraction, mem_per_lane_gb=1).lanes == 12
    assert plan_for(host, **fraction).lanes == 3


def test_a_part_core_lane_is_still_charged_a_core_for_every_card_beside_the_first() -> None:
    plan = plan_for(
        detected(8, 64), reserved_cores=0, cores_per_lane=0.5, mem_per_lane_gb=1, cards_per_turn=3
    )
    assert (plan.lane_cores, plan.lanes) == (2.5, 3)


@given(
    cores_total=st.integers(min_value=1, max_value=1024),
    hundredths=st.integers(min_value=25, max_value=800),
)
def test_a_declared_fraction_divides_the_cores_exactly(cores_total: int, hundredths: int) -> None:
    """As many lanes as fit and not one fewer to a rounding error, whatever the fraction."""
    plan = plan_for(
        detected(cores_total, 1 << 20),
        reserved_cores=0,
        cores_per_lane=hundredths / 100,
        mem_per_lane_gb=0.5,
    )
    assert plan.lanes == max(1, cores_total * 100 // hundredths)


@pytest.mark.parametrize("cores_per_lane", [0, -1])
def test_a_lane_always_gets_at_least_one_core(cores_per_lane: int) -> None:
    plan = plan_for(detected(8, 64), cores_per_lane=cores_per_lane)
    assert plan.cores_per_lane == 1
    assert plan.lanes == 7


def test_a_negative_reservation_is_clamped_to_zero() -> None:
    plan = plan_for(detected(8, 16), reserved_cores=-5, reserved_mem_gb=-5)
    assert (plan.reserved_cores, plan.reserved_mem_gb) == (0, 0)
    assert plan.lanes == 4


@given(
    cores_total=st.integers(min_value=1, max_value=1024),
    mem_gb=st.integers(min_value=1, max_value=4096),
    reserved_cores=st.one_of(st.none(), st.integers(min_value=-4, max_value=64)),
    reserved_mem_gb=st.one_of(st.none(), st.integers(min_value=-4, max_value=256)),
    cores_per_lane=st.one_of(
        st.none(),
        st.integers(min_value=-4, max_value=64),
        st.floats(min_value=-4, max_value=64, allow_nan=False),
    ),
    baseline_peak_mem_gb=st.one_of(
        st.none(), st.floats(min_value=0.01, max_value=512, allow_nan=False)
    ),
    mem_per_lane_gb=st.one_of(st.none(), st.floats(min_value=-4, max_value=1024, allow_nan=False)),
)
def test_every_plan_is_usable(
    cores_total: int,
    mem_gb: int,
    reserved_cores: int | None,
    reserved_mem_gb: int | None,
    cores_per_lane: float | None,
    baseline_peak_mem_gb: float | None,
    mem_per_lane_gb: float | None,
) -> None:
    plan = plan_for(
        detected(cores_total, mem_gb),
        reserved_cores=reserved_cores,
        reserved_mem_gb=reserved_mem_gb,
        cores_per_lane=cores_per_lane,
        baseline_peak_mem_gb=baseline_peak_mem_gb,
        mem_per_lane_gb=mem_per_lane_gb,
    )
    assert isinstance(plan, Plan)
    assert plan.lanes >= 1
    assert plan.cores_per_lane >= MIN_DECLARED_CORES_PER_LANE
    # Undeclared, a lane is never charged under the 4 GB floor; declared, never under the
    # floor a declaration is read at, which is the only way the figure falls below 4.
    floor = MIN_DECLARED_MEM_PER_LANE_GB if mem_per_lane_gb is not None else 4.0
    assert plan.mem_per_lane_gb >= floor
    assert plan.reserved_cores >= 0
    assert plan.reserved_mem_gb >= 0
    assert plan.live_colocated is False


@given(
    cores_total=st.integers(min_value=1, max_value=1024),
    mem_gb=st.integers(min_value=1, max_value=4096),
    cards_per_turn=st.integers(min_value=1, max_value=8),
)
def test_the_plan_never_exceeds_what_the_machine_holds(
    cores_total: int, mem_gb: int, cards_per_turn: int
) -> None:
    host = detected(cores_total, mem_gb)
    plan = plan_for(host, cards_per_turn=cards_per_turn)
    fits_cores = plan.lanes * plan.lane_cores + plan.reserved_cores <= host.cores_total
    fits_memory = plan.lanes * plan.mem_per_lane_gb + plan.reserved_mem_gb <= host.mem_gb
    # Exactly one lane is the floor, and a machine may be too small even for that.
    assert (fits_cores and fits_memory) or plan.lanes == 1
