from statistics import median

import numpy as np

from openbb_cftc.utils.fx_vol import (
    ObservationCurve,
    _median_leaving,
    observation_curve,
)

YEARS = (0.0, 0.002, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 3.0)
DAYS = (1, 2, 3, 5, 9, 10, 20, 45, 90, 200)


def _obs(days, rate):
    return {"days": days, "rate": rate}


def _reference(observations):
    observations = [o for o in observations if o["days"] > 2]

    if not observations:
        return None, None, 0

    by_day = {}

    for o in observations:
        by_day.setdefault(o["days"], []).append(o["rate"])

    nodes = sorted((days, median(rates)) for days, rates in by_day.items())
    days = [node[0] for node in nodes]
    near = [rate for day, rates in by_day.items() if day <= 9 for rate in rates]
    spot = median(near) if near else nodes[0][1]

    def forward(years):
        from bisect import bisect_right

        target = years * 365.0

        if target <= days[0]:
            return nodes[0][1]

        if target >= days[-1]:
            return nodes[-1][1]

        upper = bisect_right(days, target)
        day_low, rate_low = nodes[upper - 1]
        day_high, rate_high = nodes[upper]

        return rate_low + (target - day_low) / (day_high - day_low) * (
            rate_high - rate_low
        )

    return spot, forward, len(nodes)


def _random_observations(rng):
    return [
        _obs(
            int(rng.choice(DAYS)),
            round(float(rng.uniform(1400.0, 1500.0)), int(rng.choice((0, 1, 3)))),
        )
        for _ in range(int(rng.integers(1, 41)))
    ]


def _same(actual, expected):
    spot, forward, count = actual
    ref_spot, ref_forward, ref_count = expected

    assert spot == ref_spot
    assert count == ref_count

    if ref_forward is None:
        assert forward is None
        return

    for years in YEARS:
        assert forward(years) == ref_forward(years)


def _entry(observation):
    return observation["days"], observation["rate"]


def test_observation_curve_matches_the_reference_on_random_observations():
    rng = np.random.default_rng(20261110)

    for _ in range(400):
        observations = _random_observations(rng)
        spot, forward = observation_curve(observations)
        ref_spot, ref_forward, _ = _reference(observations)

        assert spot == ref_spot

        if ref_forward is None:
            assert forward is None
        else:
            assert all(forward(y) == ref_forward(y) for y in YEARS)


def test_leaving_an_entry_out_equals_rebuilding_without_it():
    rng = np.random.default_rng(7)
    checked = 0

    for _ in range(600):
        observations = _random_observations(rng)
        curve = ObservationCurve(observations)

        for index, target in enumerate(observations):
            rest = observations[:index] + observations[index + 1 :]

            _same(curve.curve(_entry(target)), _reference(rest))
            assert curve.near_rates(_entry(target)) == sorted(
                o["rate"] for o in rest if o["days"] <= 9
            )
            checked += 1

    assert checked > 5_000


def test_an_entry_the_curve_does_not_hold_leaves_it_whole():
    curve = ObservationCurve([_obs(5, 1.0), _obs(30, 2.0), _obs(60, 3.0)])

    assert curve.curve(None) is curve.curve()
    assert curve.curve((30, 9.0)) is curve.curve()
    assert curve.curve((31, 2.0)) is curve.curve()
    assert curve.curve((2, 2.0)) is curve.curve()
    assert curve.curve((500, 2.0)) is curve.curve()
    assert curve.near_rates((5, 9.0)) == [1.0]
    assert curve.near_rates((30, 2.0)) == [1.0]
    assert curve.near_rates(None) == [1.0]
    assert curve.near_rates((7, 9.0)) == [1.0]


def test_an_entry_between_the_held_rates_leaves_the_curve_whole():
    curve = ObservationCurve([_obs(5, 1.0), _obs(5, 3.0), _obs(30, 2.0), _obs(30, 4.0)])

    assert curve.curve((30, 3.0)) is curve.curve()
    assert curve.curve((5, 2.0)) is curve.curve()
    assert curve.near_rates((5, 2.0)) == [1.0, 3.0]
    assert curve.near_rates((5, 0.5)) == [1.0, 3.0]


def test_a_spot_dated_print_does_not_move_the_curve():
    curve = ObservationCurve([_obs(1, 9.0), _obs(5, 1.0), _obs(30, 2.0)])

    assert curve.curve((1, 9.0)) is curve.curve()
    assert curve.near_rates() == [1.0, 9.0]
    assert curve.near_rates((1, 9.0)) == [1.0]


def test_the_spot_is_the_median_of_the_near_nodes_without_the_print():
    curve = ObservationCurve([_obs(4, 1.0), _obs(6, 2.0), _obs(8, 9.0), _obs(30, 5.0)])

    assert curve.curve()[0] == 2.0
    assert curve.curve((8, 9.0))[0] == 1.5
    assert curve.curve((4, 1.0))[0] == 5.5


def test_the_spot_falls_back_to_the_shortest_node_without_near_prints():
    curve = ObservationCurve([_obs(30, 1.0), _obs(60, 2.0)])

    assert curve.curve()[0] == 1.0
    assert curve.curve((30, 1.0))[0] == 2.0
    assert curve.curve((60, 2.0))[0] == 1.0


def test_a_far_print_keeps_the_spot_of_the_near_nodes():
    curve = ObservationCurve([_obs(5, 1.0), _obs(30, 2.0), _obs(60, 3.0)])
    spot, _, count = curve.curve((60, 3.0))

    assert spot == curve.curve()[0] == 1.0
    assert count == 2


def test_the_last_print_leaves_no_curve():
    curve = ObservationCurve([_obs(1, 1.0), _obs(30, 2.0)])

    assert curve.curve((30, 2.0)) == (None, None, 0)
    assert curve.curve((1, 1.0)) is curve.curve()


def test_an_empty_curve():
    curve = ObservationCurve([])

    assert curve.curve() == (None, None, 0)
    assert curve.near_rates() == []
    assert observation_curve([]) == (None, None)


def test_a_twin_entry_stays_when_one_of_two_equal_entries_is_left_out():
    observations = [_obs(30, 1.0), _obs(30, 1.0), _obs(60, 3.0), _obs(5, 4.0)]
    curve = ObservationCurve(observations)

    _same(curve.curve((30, 1.0)), _reference(observations[1:]))
    assert curve.curve((30, 1.0))[2] == 3
    assert curve.curve((60, 3.0))[2] == 2
    assert curve.near_rates((5, 4.0)) == []


def test_median_leaving_equals_the_median_of_the_rest():
    rng = np.random.default_rng(3)

    for _ in range(500):
        values = sorted(
            round(float(rng.uniform(0.0, 10.0)), int(rng.choice((0, 1, 6))))
            for _ in range(int(rng.integers(0, 12)))
        )

        assert _median_leaving(values) == (median(values) if values else None)

        for index in range(len(values)):
            rest = values[:index] + values[index + 1 :]

            assert _median_leaving(values, index) == (median(rest) if rest else None)


def test_median_leaving_has_nothing_to_return_from_an_empty_or_single_list():
    assert _median_leaving([]) is None
    assert _median_leaving([], None) is None
    assert _median_leaving([2.0], 0) is None
    assert _median_leaving([2.0]) == 2.0
