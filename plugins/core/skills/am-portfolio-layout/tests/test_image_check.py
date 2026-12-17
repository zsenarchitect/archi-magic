# -*- coding: utf-8 -*-
"""Tests for scripts/image_check.py. Test images are made in the test. No binary files are committed."""
import json
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import image_check as ic  # noqa: E402

# Pillow makes the test images. Skip the whole file when it is missing.
Image = pytest.importorskip("PIL.Image")

A4_LANDSCAPE = (297.0, 210.0)


def busy_image(width, height, seed=1):
    """A noisy picture, so no row is flat."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (width, height))
    img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(width * height)])
    return img


def save(img, tmp_path, name, **kw):
    path = str(tmp_path / name)
    img.save(path, **kw)
    return path


def check(path, dpi=100.0, page=A4_LANDSCAPE, placed=None):
    return ic.check_image(path, page, placed or page, dpi, 0.10, 70, 200)


def test_parse_size_mm_and_inch():
    assert ic.parse_size("297x210", "x") == (297.0, 210.0)
    w, h = ic.parse_size("11x8.5in", "x")
    assert (round(w, 1), round(h, 1)) == (279.4, 215.9)


@pytest.mark.parametrize("text", ["", "297", "axb", "0x10", "10x-5"])
def test_parse_size_bad(text):
    with pytest.raises(ic.InputError):
        ic.parse_size(text, "--page-size")


def test_effective_dpi_cover_rule():
    # 2970 x 2100 px on a 297 x 210 mm box is exactly 254 dpi.
    assert ic.effective_dpi(2970, 2100, 297, 210) == pytest.approx(254.0)
    # A tall image on a wide box: the width is the weak side.
    assert ic.effective_dpi(1000, 4000, 254, 254) == pytest.approx(100.0)


def test_good_image_is_ok(tmp_path):
    path = save(busy_image(400, 300), tmp_path, "good.png")
    r = check(path, dpi=30)
    assert r["findings"] == []
    assert r["px"] == [400, 300]


def test_low_dpi_is_reported(tmp_path):
    path = save(busy_image(100, 70), tmp_path, "small.png")
    r = check(path, dpi=150)
    assert any(f.startswith("LOW DPI") for f in r["findings"])


def test_placed_size_changes_the_dpi(tmp_path):
    path = save(busy_image(400, 300), tmp_path, "mid.png")
    whole_page = check(path, dpi=100)
    small_box = check(path, dpi=100, placed=(100.0, 75.0))
    assert any(f.startswith("LOW DPI") for f in whole_page["findings"])
    assert small_box["findings"] == []


def test_truncated_png_is_unreadable(tmp_path):
    path = save(busy_image(200, 200), tmp_path, "cut.png")
    with open(path, "rb") as fh:
        data = fh.read()
    with open(path, "wb") as fh:
        fh.write(data[: len(data) // 2])
    r = check(path, dpi=10)
    assert r["findings"][0].startswith("UNREADABLE")


def test_truncated_jpeg_is_unreadable(tmp_path):
    path = save(busy_image(200, 200), tmp_path, "cut.jpg", quality=90)
    with open(path, "rb") as fh:
        data = fh.read()
    with open(path, "wb") as fh:
        fh.write(data[: len(data) // 2])
    r = check(path, dpi=10)
    assert r["findings"][0].startswith("UNREADABLE")


def test_not_an_image_is_unreadable(tmp_path):
    path = str(tmp_path / "fake.png")
    with open(path, "wb") as fh:
        fh.write(b"this is not a picture")
    r = check(path)
    assert r["findings"][0].startswith("UNREADABLE")
    assert r["px"] is None


def test_half_grey_image_is_reported(tmp_path):
    img = busy_image(300, 300)
    img.paste((128, 128, 128), (0, 150, 300, 300))  # the bottom half is flat grey
    r = check(save(img, tmp_path, "half.png"), dpi=10)
    grey = [f for f in r["findings"] if f.startswith("GREY BAND")]
    assert grey and "rows" in grey[0]


def test_grey_columns_are_reported(tmp_path):
    img = busy_image(300, 300)
    img.paste((128, 128, 128), (200, 0, 300, 300))  # the right third is flat grey
    r = check(save(img, tmp_path, "side.png"), dpi=10)
    grey = [f for f in r["findings"] if f.startswith("GREY BAND")]
    assert grey and "columns" in grey[0]


def test_grey_band_survives_jpeg_noise(tmp_path):
    img = busy_image(300, 300)
    img.paste((128, 128, 128), (0, 150, 300, 300))
    r = check(save(img, tmp_path, "half.jpg", quality=85), dpi=10)
    assert any(f.startswith("GREY BAND") for f in r["findings"])


@pytest.mark.parametrize("colour", [(255, 255, 255), (0, 0, 0), (250, 250, 250)])
def test_white_and_black_bands_are_normal(tmp_path, colour):
    img = busy_image(300, 300)
    img.paste(colour, (0, 150, 300, 300))
    r = check(save(img, tmp_path, "band.png"), dpi=10)
    assert not any(f.startswith("GREY BAND") for f in r["findings"])


def test_small_grey_strip_below_limit_is_not_reported(tmp_path):
    img = busy_image(300, 300)
    img.paste((128, 128, 128), (0, 0, 300, 15))  # 5 percent
    r = check(save(img, tmp_path, "strip.png"), dpi=10)
    assert not any(f.startswith("GREY BAND") for f in r["findings"])


def test_coloured_flat_band_is_not_grey(tmp_path):
    img = busy_image(300, 300)
    img.paste((200, 60, 60), (0, 150, 300, 300))
    r = check(save(img, tmp_path, "red.png"), dpi=10)
    assert not any(f.startswith("GREY BAND") for f in r["findings"])


def test_find_files_filters_and_sorts(tmp_path):
    for name in ("b.png", "a.jpg", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.png").write_bytes(b"x")
    flat = [os.path.basename(p) for p in ic.find_files([str(tmp_path)])]
    assert flat == ["a.jpg", "b.png"]
    deep = [os.path.basename(p) for p in ic.find_files([str(tmp_path)], recursive=True)]
    assert deep == ["a.jpg", "b.png", "c.png"]


def test_find_files_missing_path(tmp_path):
    with pytest.raises(ic.InputError):
        ic.find_files([str(tmp_path / "nope")])


def test_main_table_and_exit_codes(tmp_path, capsys):
    busy_image(400, 300).save(str(tmp_path / "ok.png"))
    broken = busy_image(300, 300)
    broken.paste((128, 128, 128), (0, 150, 300, 300))
    broken.save(str(tmp_path / "broken.png"))
    rc = ic.main([str(tmp_path), "--page-size", "297x210", "--dpi", "10"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "| ok.png | 400x300 |" in out and "| OK |" in out
    assert "broken.png" in out and "GREY BAND" in out
    assert "2 image(s) checked, 1 with findings." in out


def test_main_all_ok_returns_zero(tmp_path, capsys):
    busy_image(400, 300).save(str(tmp_path / "ok.png"))
    assert ic.main([str(tmp_path), "--page-size", "297x210", "--dpi", "10"]) == 0
    capsys.readouterr()


def test_main_json(tmp_path, capsys):
    busy_image(400, 300).save(str(tmp_path / "ok.png"))
    rc = ic.main([str(tmp_path / "ok.png"), "--page-size", "297x210", "--dpi", "10", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 0 and data[0]["px"] == [400, 300] and data[0]["findings"] == []


def test_main_bad_input_returns_two(tmp_path, capsys):
    assert ic.main([str(tmp_path), "--page-size", "bad"]) == 2
    assert "error:" in capsys.readouterr().err
    assert ic.main([str(tmp_path), "--page-size", "297x210"]) == 2  # no images in the folder
    capsys.readouterr()
