# -*- coding: utf-8 -*-
import pytest


@pytest.fixture
def mods(parts):
    return parts["city"], parts["world"], parts["geom"]


def make(mods, kind="R", level=2, at=(3, 3)):
    city, world, _ = mods
    c = city.City(seed=1)
    c.zone[at[1]][at[0]] = kind
    c.level[at[1]][at[0]] = level
    return c, world.World(c)


def test_building_boxes_follow_setback_and_floors(mods):
    city, world, _ = mods
    for kind, level in (("R", 2), ("C", 3), ("V", 0)):
        c, w = make(mods, kind, level)
        fl = c.floors(3, 3)
        assert fl > 0
        s = city.SETBACK[kind]
        assert w.building_box(3, 3) == (90 + s, 90 + s, 0.0, 120 - s, 120 - s, fl * city.STOREY)
        assert w.index.ray((105, 60, 1.0), (0, 1, 0))[1] == w.building_id(3, 3)
    c, w = make(mods, "R", 0)
    assert w.building_box(3, 3) is None
    assert w.building_box(0, 0) is None
    assert w.plot_of_id(w.building_id(7, 9)) == (7, 9)


def test_sync_handles_level_change_new_building_and_trees(mods):
    city, world, _ = mods
    c, w = make(mods, "R", 1)
    w.cache.take(1000)
    c.level[3][3] = 4
    c.zone[5][5] = "C"
    c.level[5][5] = 1
    c.zone[6][6] = "G"
    c.trees[6][6] = 5
    for p in ((3, 3), (5, 5), (6, 6)):
        c._touch(*p)
    w.sync()
    assert w.building_box(3, 3)[5] == 6 * city.STOREY
    t, i = w.index.ray((105, 60, 20.0), (0, 1, 0))
    assert i == w.building_id(3, 3)
    assert w.index.ray((165, 120, 1.0), (0, 1, 0))[1] == w.building_id(5, 5)
    assert len(w.tree_boxes(6, 6)) == 5
    assert w.cache.pending() == 1                  # all three plots are in chunk (0, 0)
    assert c.take_changes() == set()


def test_damage_to_one_building_dirties_exactly_one_chunk(mods):
    _, world, _ = mods
    c, w = make(mods)
    w.cache.take(1000)
    assert w.cache.pending() == 0
    assert w.damage_building(3, 3, 10, "shot") is False
    assert w.cache.pending() == 1
    assert w.cache.take() == [(0, 0)]


def test_chunk_cache_rebuild_budget(mods):
    _, world, _ = mods
    cc = world.ChunkCache()
    for i in range(10):
        cc.mark((i, 0))
    cc.mark((0, 0))
    assert cc.pending() == 10
    got = []
    sizes = []
    while cc.pending():
        part = cc.take()
        sizes.append(len(part))
        got += part
    assert sizes == [2, 2, 2, 2, 2]
    assert got == [(i, 0) for i in range(10)]
    assert cc.take() == []
    cc.mark((1, 1))
    cc.mark((2, 2))
    cc.mark((3, 3))
    assert cc.take(budget=3) == [(1, 1), (2, 2), (3, 3)]
    assert world.chunk_of(17, 8) == (2, 1)


def test_new_world_marks_every_chunk_dirty(mods):
    c, w = make(mods)
    assert w.cache.pending() == 4                  # 16 x 16 plots = 2 x 2 chunks


def test_ruin_removes_the_box_from_the_index(mods):
    _, world, _ = mods
    c, w = make(mods)
    ray = ((105, 60, 1.0), (0, 1, 0))
    assert w.index.ray(*ray)[1] == w.building_id(3, 3)
    assert w.damage_building(3, 3, 1000, "monster") is True
    assert c.ruin[3][3] is True
    assert w.index.ray(*ray) == (None, -1)
    assert (3, 3) not in w.hp
    w.sync()
    assert w.index.ray(*ray) == (None, -1)
    assert w.damage_building(3, 3, 5, "car") is False


def test_defense_cuts_monster_damage_only(mods):
    _, world, _ = mods
    c, w = make(mods, "R", 4)                      # 6 floors, 600 hp
    d = c.district_of(3, 3)
    c.budget = 10000
    assert w.buy_defense(d) and w.buy_defense(d)
    assert w.defense[d] == 2
    w.damage_building(3, 3, 100, "monster")
    assert w.hp[(3, 3)] == pytest.approx(550.0)    # defense 2 halves 100 to 50
    w.damage_building(3, 3, 100, "car")
    assert w.hp[(3, 3)] == pytest.approx(450.0)    # not cut
    w.damage_building(3, 3, 100, "shot")
    assert w.hp[(3, 3)] == pytest.approx(350.0)    # not cut
    assert w.damage_log == {"monster": 1, "car": 1, "shot": 1}
    with pytest.raises(ValueError):
        w.damage_building(3, 3, 1, "rain")


def test_defense_costs_and_caps(mods):
    world = mods[1]
    c, w = make(mods)
    c.budget = world.DEFENSE_COST * 3 + 1
    assert [w.buy_defense((0, 0)) for _ in range(4)] == [True, True, True, False]
    assert c.budget == 1
    c.budget = 10
    assert w.buy_defense((1, 1)) is False


def test_repair_costs_budget_and_restores(mods):
    _, world, _ = mods
    c, w = make(mods, "V", 0)
    w.damage_building(3, 3, 1000, "shot")
    assert c.ruin[3][3]
    before = c.budget
    assert w.repair(3, 3) is True
    assert c.budget == before - world.REPAIR_COST
    assert not c.ruin[3][3]
    assert w.hp[(3, 3)] == world.BUILDING_HP * c.floors(3, 3)
    assert w.index.ray((105, 60, 1.0), (0, 1, 0))[1] == w.building_id(3, 3)
    assert w.repair(3, 3) is False                 # nothing left to repair


def test_repair_refused_without_budget(mods):
    _, world, _ = mods
    c, w = make(mods, "V", 0)
    w.damage_building(3, 3, 1000, "shot")
    c.budget = world.REPAIR_COST - 1
    assert w.repair(3, 3) is False
    assert c.ruin[3][3]
    assert c.budget == world.REPAIR_COST - 1


def test_intact_share_is_one_before_any_building(mods):
    c, w = make(mods, "R", 0)
    assert w.intact_share() == 1.0


def test_intact_share_drops_with_ruins(mods):
    city, world, _ = mods
    c = city.City(seed=1)
    for q in (3, 4, 5, 6):
        c.zone[3][q] = "R"
        c.level[3][q] = 1
    w = world.World(c)
    assert w.intact_share() == 1.0
    w.damage_building(3, 3, 1000, "monster")
    assert w.intact_share() == pytest.approx(0.75)


def test_trees_boxes_and_hit_tree(mods):
    city, world, _ = mods
    c, w = make(mods, "G", 0, at=(2, 2))
    c.trees[2][2] = 5
    c._touch(2, 2)
    w.sync()
    boxes = w.tree_boxes(2, 2)
    assert len(boxes) == 5
    ids = [i for i, _ in boxes]
    assert ids == [world.TREE_ID0 + (2 * world.MAX_SIZE + 2) * 8 + k for k in range(5)]
    assert all(w.tree_plot(i) == (2, 2) for i in ids)
    for _, b in boxes:                             # inside the plot
        assert 60 <= b[0] and b[3] <= 90 and 60 <= b[1] and b[4] <= 90
    w.cache.take(1000)
    w.hit_tree(ids[1])
    assert c.trees[2][2] == 4
    assert [i for i, _ in w.tree_boxes(2, 2)] == [ids[0]] + ids[2:]
    assert w.cache.pending() == 1
    w.sync()                                       # the city change must not bring it back
    assert ids[1] not in [i for i, _ in w.tree_boxes(2, 2)]
    w.hit_tree(ids[1])                             # second hit on the same tree: no-op
    assert c.trees[2][2] == 4
    c.restore_trees(2, 2)
    w.sync()
    assert len(w.tree_boxes(2, 2)) == 5


def test_expansion_adds_boxes_without_moving_old_ones(mods):
    city, world, _ = mods
    c, w = make(mods)
    old_box = w.building_box(3, 3)
    old_id = w.building_id(3, 3)
    w.sync()
    c._expand()
    c.zone[20][20] = "C"
    c.level[20][20] = 1
    c._touch(20, 20)
    w.sync()
    assert (c.w, c.h) == (24, 24)
    assert w.building_box(3, 3) == old_box
    assert w.building_id(3, 3) == old_id
    assert w.index.ray((105, 60, 1.0), (0, 1, 0))[1] == old_id
    assert w.index.ray((615, 400, 1.0), (0, 1, 0))[1] == w.building_id(20, 20)
    # new south street plots are street points
    assert (20 * 30 + 15.0, 15.0) in w.street_points()


def test_street_points_and_nearest(mods):
    city, world, _ = mods
    c, w = make(mods)
    pts = w.street_points()
    assert len(pts) == 16 and all(y == 15.0 for _, y in pts)
    assert w.nearest_street(100.0, 200.0) == (105.0, 15.0)
    c.zone[2][2] = "#"
    c._touch(2, 2)
    w.sync()
    assert w.nearest_street(75.0, 80.0) == (75.0, 75.0)


def test_grown_town_stays_consistent_with_a_fresh_world(mods):
    city, world, _ = mods
    c = city.City(seed=7)
    w = world.World(c)
    for _ in range(40):
        c.grow_month()
        w.sync()
    fresh = world.World(c)
    assert len(w.index) == len(fresh.index)
    for r in range(c.h):
        for q in range(c.w):
            assert w.building_box(q, r) == fresh.building_box(q, r)
            assert w.tree_boxes(q, r) == fresh.tree_boxes(q, r)
    assert w.street_points() == fresh.street_points()
    assert w.intact_share() == fresh.intact_share()


def test_repair_restores_the_old_height_and_box(mods):
    _, world, _ = mods
    c, w = make(mods, "R", 3)
    box = w.building_box(3, 3)
    ray = ((105, 60, 1.0), (0, 1, 0))
    w.damage_building(3, 3, 10000, "monster")
    assert w.index.ray(*ray) == (None, -1)
    w.cache.take(1000)
    assert w.repair(3, 3) is True
    assert c.level[3][3] == 3
    assert w.building_box(3, 3) == box
    assert w.index.ray(*ray)[1] == w.building_id(3, 3)
    assert w.hp[(3, 3)] == world.BUILDING_HP * c.floors(3, 3)
    assert w.cache.pending() == 1
    w.sync()
    assert w.building_box(3, 3) == box


def test_repair_refused_after_the_ruin_cleared_itself(mods):
    city, world, _ = mods
    c, w = make(mods, "R", 3)
    w.damage_building(3, 3, 10000, "shot")
    for _ in range(city.RUIN_MONTHS):
        c.month += 1
    c.clear_ruin(3, 3)                             # the city's own auto-clear
    w.sync()
    before = c.budget
    assert w.repair(3, 3) is False
    assert c.budget == before


def test_repair_heals_a_damaged_building(mods):
    _, world, _ = mods
    c, w = make(mods, "R", 2)
    full = w.hp[(3, 3)]
    assert w.repair(3, 3) is False                 # undamaged: nothing to do, no charge
    w.damage_building(3, 3, 30, "car")
    before = c.budget
    assert w.repair(3, 3) is True
    assert w.hp[(3, 3)] == full
    assert c.budget == before - world.REPAIR_COST
