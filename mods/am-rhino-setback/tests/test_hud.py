# -*- coding: utf-8 -*-
import pytest

SIZES = []
for _w in range(600, 1921, 40):
    for _h in (int(_w * 0.6), int(_w * 0.75), 1080):
        SIZES.append((_w, _h))
SIZES += [(615, 360), (615, 420)]
CASES = [(w, h, s) for (w, h) in SIZES for s in ("plan", "street", "ground")]


@pytest.mark.parametrize("w,h,scale", CASES)
def test_every_box_is_inside_the_view(parts, w, h, scale):
    hud = parts["hud"]
    boxes = hud.layout(w, h, scale)
    assert {"status", "scale", "party", "note"} <= set(boxes)
    extra = {"ground": "crosshair", "street": "speed", "plan": "pick"}[scale]
    assert extra in boxes
    items = list(boxes.items())
    for name, (x, y, bw, bh) in items:
        assert bw > 0 and bh > 0, name
        assert x >= hud.MARGIN and y >= hud.MARGIN, name
        assert x + bw <= w - hud.MARGIN, name
        assert y + bh <= h - hud.BAR_H, name
    for i, (na, a) in enumerate(items):
        for nb, b in items[i + 1:]:
            apart = (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                     or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])
            assert apart, (na, nb)


def test_crosshair_is_centered(parts):
    x, y, bw, bh = parts["hud"].layout(800, 480, "ground")["crosshair"]
    assert abs(x + bw / 2.0 - 400) <= 1 and abs(y + bh / 2.0 - 240) <= 1


def test_text_size_scales_with_width(parts):
    hud = parts["hud"]
    assert hud.text_size(300) == hud.MIN_TEXT_PX
    assert hud.text_size(600) >= hud.MIN_TEXT_PX
    assert hud.text_size(1920) > hud.text_size(600)


@pytest.mark.parametrize("size", [7, 10, 20])
@pytest.mark.parametrize("max_w", [0, 5, 20, 50, 133, 400])
def test_fit_text_never_exceeds_width(parts, size, max_w):
    hud = parts["hud"]
    for text in ("", "ab", "Health 100  Month 12  Budget 500", "x" * 200):
        out = hud.fit_text(text, size, max_w)
        assert hud.text_px(size, out) <= max_w
        if hud.text_px(size, text) <= max_w:
            assert out == text
    assert hud.fit_text("x" * 200, 10, 100).endswith("...")


def test_wrap_lines_keeps_last_rows(parts):
    rows = parts["hud"].wrap_lines(["aaa bbb ccc", "dd"], 7, 2)
    assert rows == [("aaa bbb", False), ("ccc", False)][-1:] + [("dd", True)]


def test_end_screen_shows_months_peak_population_and_recruited(parts):
    text = "\n".join(parts["hud"].end_screen_lines(14, 2300, 5))
    assert "14" in text and "2300" in text and "5" in text
    assert "month" in text.lower() and "population" in text.lower()
    assert "recruited" in text.lower()
