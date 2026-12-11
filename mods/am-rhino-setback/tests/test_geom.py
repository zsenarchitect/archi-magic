# -*- coding: utf-8 -*-
import random

import pytest


@pytest.fixture
def g(parts):
    return parts["geom"]


def test_ray_box_hit_miss_and_inside(g):
    box = (2, -1, 0, 3, 1, 2)
    assert g.ray_box((0, 0, 1), (1, 0, 0), box) == pytest.approx(2.0)
    assert g.ray_box((0, 0, 1), (-1, 0, 0), box) is None
    assert g.ray_box((0, 5, 1), (1, 0, 0), box) is None
    assert g.ray_box((2.5, 0, 1), (1, 0, 0), box) == 0.0


def test_segment_blocked_by_wall_but_clear_over_a_planter(g):
    wall = (2, -1, 0, 3, 1, 3.0)
    planter = (2, -1, 0, 3, 1, 0.5)
    a, b = (0, 0, 1.6), (5, 0, 1.6)
    assert not g.segment_clear(a, b, [wall])
    assert g.segment_clear(a, b, [planter])


def test_walking_never_enters_a_wall(g):
    box = (1, -5, 0, 2, 5, 3)
    x, y = 0.0, 0.0
    for _ in range(100):
        x, y = g.move_circle(x, y, 0.1, 0.02, 0.3, [box])
        assert not g.circle_hits_box(x, y, 0.3, box)
    assert x < 1 - 0.3 + 1e-9
    assert y > 1.0                                  # it slides along the wall


def test_bfs_path_and_angle_diff(g):
    assert g.bfs_path(set(), 3, 3, (0, 0), (0, 0)) == [(0, 0)]
    path = g.bfs_path({(1, 0), (1, 1)}, 3, 3, (0, 0), (2, 0))
    assert path[0] == (0, 0) and path[-1] == (2, 0) and len(path) == 7
    assert g.bfs_path({(1, 0), (1, 1), (1, 2)}, 3, 3, (0, 0), (2, 0)) == []
    assert g.angle_diff(0.1, 2 * 3.141592653589793 - 0.1) == pytest.approx(0.2)


def random_boxes(rng, n, size):
    boxes = []
    for _ in range(n):
        x, y = rng.uniform(-60, size + 60), rng.uniform(-60, size + 60)
        w, h = rng.uniform(1, 40), rng.uniform(1, 40)
        z = rng.uniform(0, 30)
        boxes.append((x, y, 0.0, x + w, y + h, z + 1))
    return boxes


def test_grid_ray_equals_brute_force(g):
    rng = random.Random(7)
    size = 32 * 30.0
    boxes = random_boxes(rng, 300, size)
    grid = g.GridIndex(30.0, 32, 32)
    for i, b in enumerate(boxes):
        grid.add(i, b)
    hits = 0
    for _ in range(500):
        # some rays start inside the grid, some outside it
        o = (rng.uniform(-150, size + 150), rng.uniform(-150, size + 150), rng.uniform(0, 40))
        d = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 0.3))
        max_t = rng.choice([float("inf"), 200.0, 1000.0])
        t0, i0 = g.first_hit(o, d, boxes, max_t)
        t1, i1 = grid.ray(o, d, max_t)
        assert i1 == i0
        if t0 is None:
            assert t1 is None
        else:
            hits += 1
            assert t1 == pytest.approx(t0, abs=1e-9)
    assert hits > 100


def test_grid_ray_axis_aligned_and_vertical(g):
    boxes = [(100.0, 100.0, 0.0, 110.0, 110.0, 5.0), (200.0, 100.0, 0.0, 210.0, 110.0, 5.0)]
    grid = g.GridIndex(30.0, 32, 32)
    for i, b in enumerate(boxes):
        grid.add(i, b)
    for o, d in (((0, 105, 1), (1, 0, 0)), ((300, 105, 1), (-1, 0, 0)),
                 ((105, 0, 1), (0, 1, 0)), ((105, 105, 50), (0, 0, -1)),
                 ((105, 105, 1), (0, 0, 1))):
        t0, i0 = g.first_hit(o, d, boxes)
        t1, i1 = grid.ray(o, d)
        assert i1 == i0
        assert (t1 is None) == (t0 is None)
        if t0 is not None:
            assert t1 == pytest.approx(t0, abs=1e-9)


def test_grid_move_circle_equals_brute_force(g):
    rng = random.Random(11)
    size = 32 * 30.0
    boxes = random_boxes(rng, 300, size)
    grid = g.GridIndex(30.0, 32, 32)
    for i, b in enumerate(boxes):
        grid.add(i, b)
    blocked = 0
    for _ in range(500):
        x, y = rng.uniform(-80, size + 80), rng.uniform(-80, size + 80)
        dx, dy = rng.uniform(-3, 3), rng.uniform(-3, 3)
        r = rng.choice([0.3, 1.0, 2.5])
        want = g.move_circle(x, y, dx, dy, r, boxes)
        if want != (x + dx, y + dy):
            blocked += 1
        assert grid.move_circle(x, y, dx, dy, r) == want
    assert blocked > 10


def test_grid_near_lists_close_boxes_only(g):
    grid = g.GridIndex(30.0, 32, 32)
    grid.add(1, (10, 10, 0, 12, 12, 3))
    grid.add(2, (500, 500, 0, 502, 502, 3))
    assert grid.near(11, 11, 1) == [1]
    assert grid.near(501, 501, 1) == [2]
    assert grid.near(300, 300, 1) == []


def test_grid_ray_tests_few_boxes(g):
    grid = g.GridIndex(30.0, 32, 32)
    boxes = []
    for cx in range(32):
        for cy in range(32):
            b = (cx * 30 + 6.0, cy * 30 + 6.0, 0.0, cx * 30 + 24.0, cy * 30 + 24.0, 20.0)
            boxes.append(b)
            grid.add(len(boxes) - 1, b)
    assert len(boxes) == 1024
    # a ray across the whole grid along a street (no hit), then one through a row of plots
    for o, d in (((-10.0, 30.0, 1.5), (1.0, 0.0, 0.0)), ((-10.0, 45.0, 1.5), (1.0, 0.0, 0.0))):
        grid.reset_counter()
        t, bid = grid.ray(o, d)
        assert grid.tests_done <= 200
        t0, i0 = g.first_hit(o, d, boxes)
        assert bid == i0
    assert bid >= 0


def test_grid_remove_and_move(g):
    grid = g.GridIndex(30.0, 32, 32)
    grid.add(5, (100, 100, 0, 110, 110, 10))
    o, d = (0.0, 105.0, 1.0), (1.0, 0.0, 0.0)
    assert grid.ray(o, d)[1] == 5
    grid.remove(5)
    assert grid.ray(o, d) == (None, -1)
    assert grid.near(105, 105, 1) == []
    grid.add(5, (100, 100, 0, 110, 110, 10))
    grid.move(5, (400, 400, 0, 410, 410, 10))
    assert grid.ray(o, d) == (None, -1)
    t, bid = grid.ray((0.0, 405.0, 1.0), d)
    assert bid == 5 and t == pytest.approx(400.0)
    assert len(grid) == 1


def test_grid_equal_distance_prefers_smaller_id(g):
    grid = g.GridIndex(30.0, 32, 32)
    grid.add(9, (100, 100, 0, 110, 110, 10))
    grid.add(3, (100, 100, 0, 120, 110, 10))
    t, bid = grid.ray((0.0, 105.0, 1.0), (1.0, 0.0, 0.0))
    assert bid == 3 and t == pytest.approx(100.0)


def test_grid_ray_keeps_walking_past_a_far_hit_in_the_first_cell(g):
    # A long, high box is stored in the first cells but hit late; a nearer box lies further on.
    far = (0.0, -5.0, 20.0, 200.0, 5.0, 30.0)
    near = (60.0, -5.0, 10.0, 70.0, 5.0, 15.0)
    grid = g.GridIndex(30.0, 32, 32)
    grid.add(0, far)
    grid.add(1, near)
    o, d = (1.0, 0.0, 0.0), (1.0, 0.0, 0.2)
    t0, i0 = g.first_hit(o, d, [far, near])
    t1, i1 = grid.ray(o, d)
    assert i0 == 1 and i1 == 1
    assert t1 == pytest.approx(t0, abs=1e-9)
