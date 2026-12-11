# -*- coding: utf-8 -*-
import pytest


@pytest.fixture
def city(parts):
    return parts["city"]


def fill_all(c, kind="R"):
    """Force every plot except the south street to a zone."""
    for r in range(1, c.h):
        for q in range(c.w):
            c.zone[r][q] = kind


def test_new_city_is_16_by_16_with_a_south_street(city):
    c = city.City(seed=1)
    assert (c.w, c.h) == (16, 16)
    assert len(c.zone) == 16 and all(len(row) == 16 for row in c.zone)
    assert all(c.zone[0][q] == city.ROAD for q in range(16))
    assert all(c.zone[r][q] == city.EMPTY for r in range(1, 16) for q in range(16))
    assert c.bias[(0, 0)] == "housing"
    assert c.take_changes() == set()


def test_constants(city):
    assert (city.CELL, city.STOREY, city.START_SIZE, city.MAX_SIZE) == (30.0, 3.5, 16, 32)
    assert (city.GROW_STEP, city.DISTRICT, city.EXPAND_FILL) == (8, 8, 0.8)
    assert city.BIASES == ("housing", "shops", "civic_park")


def test_plot_name_works_past_column_16(city):
    assert city.plot_name(0, 0) == "A-1"
    assert city.plot_name(25, 0) == "Z-1"
    assert city.plot_name(26, 31) == "AA-32"
    assert city.plot_name(31, 31) == "AF-32"


def test_growth_zones_plots_by_itself(city):
    c = city.City(seed=3)
    c.seed_town(24)
    assert c.population() > 0
    net = set(c.cells(city.ROAD))
    zoned = c.cells(city.RES) + c.cells(city.COM)
    assert zoned
    for (q, r) in zoned:
        assert c.access(q, r, net), (q, r)


def test_growth_is_deterministic_for_a_seed(city):
    a, b = city.City(seed=7), city.City(seed=7)
    a.seed_town(30)
    b.seed_town(30)
    assert a.zone == b.zone and a.level == b.level and a.budget == b.budget


def test_growth_is_limited_per_month(city):
    c = city.City(seed=2)
    c.seed_town(20)
    before = [row[:] for row in c.level]
    c.grow_month()
    rises = sum(1 for r in range(c.h) for q in range(c.w) if c.level[r][q] > before[r][q])
    assert rises <= city.GROW_PER_TICK
    zoned_now = sum(1 for r in range(c.h) for q in range(c.w) if c.zone[r][q] != city.EMPTY)
    c2 = city.City(seed=2)
    c2.grow_month()
    zoned_first = sum(1 for r in range(c2.h) for q in range(c2.w) if c2.zone[r][q] != city.EMPTY)
    assert zoned_first - 16 <= city.GROW_PER_TICK and zoned_now >= zoned_first


def test_bias_changes_the_mix(city):
    plain, shops = city.City(seed=5), city.City(seed=5)
    shops.bias[(0, 0)] = "shops"
    plain.seed_town(36)
    shops.seed_town(36)

    def com_in_district(c):
        return sum(1 for (q, r) in c.cells(city.COM) if c.district_of(q, r) == (0, 0))

    assert com_in_district(shops) > com_in_district(plain)


def test_plan_for_district_layout(city):
    c = city.City(seed=1)
    plan = c.plan_for_district((1, 1))
    assert len(plan) == 64 and len({(q, r) for _, q, r in plan}) == 64
    roads = {(q, r) for k, q, r in plan if k == city.ROAD}
    assert roads == {(q, r) for r in (8, 11, 14) for q in range(8, 16)}
    assert plan[0][0] == city.ROAD
    assert plan == c.plan_for_district((1, 1))


def test_city_expands_east_and_north_to_32_and_stops(city):
    c = city.City(seed=4)
    c.zone[3][5] = city.CIV
    fill_all(c)
    c.zone[3][5] = city.CIV
    c.take_changes()
    c.grow_month()
    assert (c.w, c.h) == (24, 24)
    assert c.zone[3][5] == city.CIV and c.zone[0][0] == city.ROAD
    assert all(len(row) == 24 for row in c.zone) and len(c.zone) == 24
    assert c.zone[0][23] == city.ROAD
    assert (20, 3) in c.take_changes()
    for r in range(c.h):
        for q in range(c.w):
            if c.zone[r][q] == city.EMPTY:
                c.zone[r][q] = city.RES
    c.grow_month()
    assert (c.w, c.h) == (32, 32)
    assert c.zone[3][5] == city.CIV
    for r in range(c.h):
        for q in range(c.w):
            if c.zone[r][q] == city.EMPTY:
                c.zone[r][q] = city.RES
    for _ in range(3):
        c.grow_month()
    assert (c.w, c.h) == (32, 32)
    assert all(len(row) == 32 for row in c.zone) and len(c.zone) == 32
    assert c.inside(31, 31) and not c.inside(32, 0)


def test_road_network_uses_current_edge(city):
    c = city.City(seed=1)
    c.zone[0] = [city.EMPTY] * 16
    c.zone[5][15] = city.ROAD
    c.zone[5][14] = city.ROAD
    assert c.road_network() == {(15, 5), (14, 5)}       # (15, 5) is on the east edge
    c._expand()
    for q in range(c.w):
        c.zone[0][q] = city.EMPTY                          # drop the extended south street
    assert c.road_network() == set()                       # no longer on an edge
    for q in range(16, 24):
        c.zone[5][q] = city.ROAD                           # reaches the new east edge
    assert (15, 5) in c.road_network()


def test_no_win_no_deadline_no_debt_loss(city):
    c = city.City(seed=6)
    c.budget = -5000.0
    for _ in range(300):
        c.grow_month()
    assert c.month == 300
    assert getattr(c, "state", None) not in ("won", "lost")


def test_happiness_scores(city):
    c = city.City(seed=1)
    for q in range(16):
        c.zone[3][q] = city.ROAD
    c.zone[2][1] = city.RES
    c.level[2][1] = 2
    assert c.happiness() == 25
    c.zone[2][3] = city.GRN
    c.trees[2][3] = 5
    assert c.happiness() == 60
    c.zone[2][4] = city.CIV
    assert c.happiness() == 100
    c.zone[2][3] = city.EMPTY
    assert c.happiness() == 60


def test_park_without_trees_gives_no_reach(city):
    c = city.City(seed=1)
    for q in range(16):
        c.zone[3][q] = city.ROAD
    c.zone[2][1] = city.RES
    c.level[2][1] = 2
    c.zone[2][3] = city.GRN
    c.trees[2][3] = 1
    assert c.happiness() == 60
    c.remove_tree(3, 2)
    assert c.trees[2][3] == 0
    assert c.happiness() == 25
    c.restore_trees(3, 2)
    assert c.trees[2][3] == city.PARK_TREES
    assert c.happiness() == 60


def test_floors_and_ruin(city):
    c = city.City(seed=1)
    c.zone[2][1] = city.RES
    c.level[2][1] = 3
    assert c.floors(1, 2) == 4
    c.zone[2][2] = city.CIV
    assert c.floors(2, 2) == city.CIVIC_FLOORS
    c.take_changes()
    assert c.set_ruin(1, 2)
    assert c.floors(1, 2) == 0 and c.ruin[2][1] and c.level[2][1] == 0
    assert c.take_changes() == {(1, 2)}
    assert c.clear_ruin(1, 2)
    assert not c.ruin[2][1] and c.take_changes() == {(1, 2)}
    assert not c.clear_ruin(1, 2)


def test_ruin_clears_by_itself_after_a_year(city):
    c = city.City(seed=1)
    c.zone[2][1] = city.RES
    c.set_ruin(1, 2)
    for _ in range(city.RUIN_MONTHS - 1):
        c.grow_month()
    assert c.ruin[2][1]
    c.grow_month()
    assert not c.ruin[2][1]


def test_new_park_plot_has_five_trees(city):
    c = city.City(seed=1)
    c.seed_town(60)
    parks = c.cells(city.GRN)
    assert parks and all(c.trees[r][q] == 5 for (q, r) in parks)


def test_take_changes_lists_only_changed_plots(city):
    c = city.City(seed=1)
    assert c.take_changes() == set()
    c.grow_month()
    first = c.take_changes()
    assert 0 < len(first) <= city.GROW_PER_TICK + city.GROW_PER_TICK
    for (q, r) in first:
        assert c.zone[r][q] != city.EMPTY
    assert c.take_changes() == set()
    c.zone[0][0] = city.ROAD
    assert c.take_changes() == set()
