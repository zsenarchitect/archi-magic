# -*- coding: utf-8 -*-
"""Tests for scripts/extend_check.py. Test images are made in the test. No binary files are committed."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import extend_check as ec  # noqa: E402

Image = pytest.importorskip("PIL.Image")


def original(w=8, h=6):
    img = Image.new("RGB", (w, h))
    img.putdata([((x * 30) % 256, (y * 40) % 256, (x + y) * 10 % 256) for y in range(h) for x in range(w)])
    return img


def extended_with(orig, offset, size=(14, 9), fill=(200, 10, 10)):
    ext = Image.new("RGB", size, fill)
    ext.paste(orig, offset)
    return ext


def save(img, tmp_path, name):
    path = str(tmp_path / name)
    img.save(path)
    return path


def test_parse_offset():
    assert ec.parse_offset("3, 2") == (3, 2)
    with pytest.raises(ec.InputError):
        ec.parse_offset("3")
    with pytest.raises(ec.InputError):
        ec.parse_offset("a,b")


def test_exact_paste_gives_zero_difference():
    o = original()
    r = ec.compare(o, extended_with(o, (3, 2)), (3, 2))
    assert r["max_diff"] == 0
    assert r["diff_pixels"] == 0
    assert r["borders"] == {"left": 3, "top": 2, "right": 3, "bottom": 1}


def test_one_changed_pixel_is_found():
    o = original()
    ext = extended_with(o, (3, 2))
    px = ext.getpixel((5, 4))
    ext.putpixel((5, 4), (px[0], min(255, px[1] + 7) if px[1] < 200 else px[1] - 7, px[2]))
    r = ec.compare(o, ext, (3, 2))
    assert r["max_diff"] == 7
    assert r["diff_pixels"] == 1


def test_wrong_offset_fails():
    o = original()
    r = ec.compare(o, extended_with(o, (3, 2)), (2, 2))
    assert r["max_diff"] > 0


def test_original_must_fit():
    o = original()
    with pytest.raises(ec.InputError):
        ec.compare(o, extended_with(o, (3, 2)), (10, 2))
    with pytest.raises(ec.InputError):
        ec.compare(o, extended_with(o, (3, 2)), (-1, 0))


def test_main_exit_codes(tmp_path, capsys):
    o = original()
    a = save(o, tmp_path, "a.png")
    good = save(extended_with(o, (3, 2)), tmp_path, "good.png")
    bad_img = extended_with(o, (3, 2))
    bad_img.putpixel((4, 3), (0, 0, 0))
    bad = save(bad_img, tmp_path, "bad.png")
    assert ec.main([a, good, "--offset", "3,2"]) == 0
    assert "PASS" in capsys.readouterr().out
    diff_path = str(tmp_path / "diff.png")
    assert ec.main([a, bad, "--offset", "3,2", "--save-diff", diff_path]) == 1
    assert os.path.exists(diff_path)
    assert ec.main([a, good, "--offset", "30,2"]) == 2
    assert ec.main([a, str(tmp_path / "missing.png"), "--offset", "3,2"]) == 2


def test_main_json(tmp_path, capsys):
    o = original()
    a = save(o, tmp_path, "a.png")
    good = save(extended_with(o, (3, 2)), tmp_path, "good.png")
    assert ec.main([a, good, "--offset", "3,2", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["max_diff"] == 0 and data["offset"] == [3, 2]
