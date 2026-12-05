"""Test the saved-in build reader with synthetic file bytes and fake Revit objects."""

import json
import os
import struct
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import file_build_report as fbr  # noqa: E402
import read_file_builds as rfb  # noqa: E402

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def header_bytes(fmt="2024", build="20230405_1134_fb02163c5b4b", pad=18000, tail=0):
    text = u"Autodesk Revit\r\nFormat: %s\r\nBuild: %s\r\nAuthor: Someone\r\n" % (fmt, build)
    return OLE + b"\x00" * pad + text.encode("utf-16le") + b"\x00" * tail


def make_rvt(folder, name, **kwargs):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(header_bytes(**kwargs))
    return path


def test_scan_reads_format_and_build():
    hit = fbr.scan_header_bytes(header_bytes())
    assert hit == {"format": "2024", "build": "20230405_1134_fb02163c5b4b"}


def test_scan_reads_old_style_build_with_arch():
    hit = fbr.scan_header_bytes(header_bytes(fmt="2019", build="20180216_1515(x64)"))
    assert hit["build"] == "20180216_1515(x64)"


def test_scan_keeps_non_numeric_build_text():
    hit = fbr.scan_header_bytes(header_bytes(build="Development Build"))
    assert hit["build"] == "Development Build"


def test_scan_ignores_ascii_build_text_and_noise():
    assert fbr.scan_header_bytes(OLE + b"Build: 20230405_1134" + b"\x00" * 50) is None
    assert fbr.scan_header_bytes(b"") is None


def test_scan_hit_without_format_needs_a_build_code():
    text = (u"Build: 20230405_1134").encode("utf-16le")
    assert fbr.scan_header_bytes(OLE + text)["build"] == "20230405_1134"
    assert fbr.scan_header_bytes(OLE + u"Build: nothing useful".encode("utf-16le")) is None


def test_read_header_ok(tmp_path):
    path = make_rvt(tmp_path, "a.rvt")
    result = fbr.read_build_header(str(path))
    assert result["status"] == "ok"
    assert result["format"] == "2024"
    assert result["build"].startswith("20230405_1134")


def test_read_header_across_chunk_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(fbr, "CHUNK", 1000)
    for pad in (990, 995, 1001, 2990):
        path = make_rvt(tmp_path, "b%d.rvt" % pad, pad=pad)
        assert fbr.read_build_header(str(path))["build"].startswith("20230405_1134")


def test_read_header_limit_is_reported_not_guessed(tmp_path):
    path = make_rvt(tmp_path, "late.rvt", pad=200000)
    result = fbr.read_build_header(str(path), max_bytes=50000)
    assert result["status"] == "not_found_in_limit"
    assert result["build"] is None
    assert result["bytes_scanned"] <= 50000


def test_read_header_statuses(tmp_path):
    (tmp_path / "plain.rvt").write_bytes(b"not an ole file")
    (tmp_path / "empty.rvt").write_bytes(OLE + b"\x00" * 100)
    assert fbr.read_build_header(str(tmp_path / "plain.rvt"))["status"] == "not_ole"
    assert fbr.read_build_header(str(tmp_path / "empty.rvt"))["status"] == "not_found"
    assert fbr.read_build_header(str(tmp_path / "missing.rvt"))["status"] == "unreadable"


def test_max_bytes_is_bounded(tmp_path):
    path = make_rvt(tmp_path, "a.rvt")
    assert fbr.read_build_header(str(path), max_bytes="bad")["status"] == "ok"


def build_ole(stream, mini, gap_sectors=0, name="BasicFileInfo"):
    """Write a small OLE compound file (512-byte sectors) that holds one stream."""
    ssz = 512
    end, free = 0xFFFFFFFE, 0xFFFFFFFF
    fat = [0xFFFFFFFD, end] + ([end] if mini else [])
    first_free = len(fat) + gap_sectors
    fat.extend([free] * gap_sectors)
    blocks = {}
    if mini:
        padded = stream + b"\x00" * (-len(stream) % 64)
        count = len(padded) // 64
        minifat = [i + 1 for i in range(count - 1)] + [end]
        blocks[2] = struct.pack("<128I", *(minifat + [free] * (128 - len(minifat))))
        container = padded + b"\x00" * (-len(padded) % ssz)
    else:
        container = stream + b"\x00" * (-len(stream) % ssz)
    n = len(container) // ssz
    ids = list(range(first_free, first_free + n))
    for index, sid in enumerate(ids):
        fat.append(ids[index + 1] if index + 1 < n else end)
    data = b"".join(container[i * ssz:(i + 1) * ssz] for i in range(n))
    blocks[0] = struct.pack("<128I", *(fat + [free] * (128 - len(fat))))

    def entry(label, kind, start, size):
        raw = label.encode("utf-16le")
        return (raw + b"\x00" * (64 - len(raw)) + struct.pack("<HBB", len(raw) + 2, kind, 1)
                + struct.pack("<III", free, free, free) + b"\x00" * 36
                + struct.pack("<IQ", start, size))

    if mini:
        root = entry("Root Entry", 5, ids[0], len(container))
        target = entry(name, 2, 0, len(stream))
    else:
        root = entry("Root Entry", 5, end, 0)
        target = entry(name, 2, ids[0], len(stream))
    blocks[1] = (root + target).ljust(ssz, b"\x00")
    header = bytearray(512)
    header[:8] = OLE
    struct.pack_into("<HHHHH", header, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<I", header, 0x2C, 1)
    struct.pack_into("<I", header, 0x30, 1)
    struct.pack_into("<I", header, 0x38, 4096)
    struct.pack_into("<II", header, 0x3C, 2 if mini else end, 1 if mini else 0)
    struct.pack_into("<II", header, 0x44, end, 0)
    struct.pack_into("<109I", header, 0x4C, *([0] + [free] * 108))
    body = b"".join(blocks.get(i, b"\x00" * ssz) for i in range(first_free)) + data
    return bytes(header) + body


def stream_text(fmt="2024", build="20230405_1134_fb02163c5b4b"):
    text = u"Autodesk Revit\r\nFormat: %s\r\nBuild: %s\r\nAuthor: A\r\n" % (fmt, build)
    return b"\x10\x00\x00\x00" + text.encode("utf-16le")


@pytest.mark.parametrize("mini", [True, False])
@pytest.mark.parametrize("gap", [0, 40])
def test_ole_reader_finds_stream_anywhere(tmp_path, mini, gap):
    stream = stream_text()
    if not mini:
        stream += b"\x00" * 4500  # at or above the 4096-byte cutoff: regular sectors
    path = tmp_path / "m.rvt"
    path.write_bytes(build_ole(stream, mini, gap_sectors=gap))
    result = fbr.read_build_header(str(path), max_bytes=1024)
    assert result["status"] == "ok"
    assert result["method"] == "ole"
    assert result["build"] == "20230405_1134_fb02163c5b4b"
    assert result["format"] == "2024"


def test_ole_reader_missing_stream_falls_back_to_scan(tmp_path):
    path = tmp_path / "m.rvt"
    path.write_bytes(build_ole(stream_text(), True, name="Other"))
    result = fbr.read_build_header(str(path))
    assert result["method"] == "scan"  # the raw scan still finds the text in the file
    assert result["status"] == "ok"


def test_ole_reader_corrupt_header_does_not_raise(tmp_path):
    data = bytearray(build_ole(stream_text(), True))
    struct.pack_into("<I", data, 0x30, 9999)  # directory sector out of range
    path = tmp_path / "m.rvt"
    path.write_bytes(bytes(data))
    result = fbr.read_build_header(str(path))
    assert result["status"] == "ok" and result["method"] == "scan"
    struct.pack_into("<H", data, 0x1E, 7)  # sector size not allowed
    path.write_bytes(bytes(data))
    assert fbr.read_build_header(str(path))["method"] == "scan"


@pytest.mark.parametrize("text,kind,value", [
    ("20230405_1134", "build", "20230405_1134"),
    ("Build: 20230405_1134_fb02163c5b4b", "build", "20230405_1134"),
    ("20230531_1515(x64)", "build", "20230531_1515"),
    ("2024", "year", "2024"),
    ("2024.2", "text", "2024.2"),
])
def test_parse_expected(text, kind, value):
    parsed = fbr.parse_expected(text)
    assert (parsed["kind"], parsed["value"]) == (kind, value)


def test_parse_expected_empty():
    assert fbr.parse_expected("") is None
    assert fbr.parse_expected(None) is None


def test_compare_build():
    exp = fbr.parse_expected("20230405_1134")
    assert fbr.compare_build("20230405_1134_fb02163c5b4b", "2024", exp) == "match"
    assert fbr.compare_build("20230405_1134(x64)", "2024", exp) == "match"
    assert fbr.compare_build("20230531_1515(x64)", "2024", exp) == "mismatch"
    assert fbr.compare_build("Development Build", "2024", exp) == "mismatch"
    assert fbr.compare_build(None, None, exp) == "unknown"
    assert fbr.compare_build("20230405_1134", "2024", None) == "not_checked"


def test_compare_year_and_text():
    year = fbr.parse_expected("2025")
    assert fbr.compare_build("20230405_1134", "2024", year) == "mismatch"
    assert fbr.compare_build("20240411_1000", "2025", year) == "match"
    assert fbr.compare_build("20240411_1000", None, year) == "unknown"
    text = fbr.parse_expected("Development Build")
    assert fbr.compare_build("development build", None, text) == "match"


def row(name, build, fmt="2024", role="link", source="path", status="ok"):
    return {"name": name, "role": role, "source": source, "format": fmt,
            "build": build, "status": status}


def test_shape_report_flags_each_file_and_mixed_builds():
    rows = [row("host.rvt", "20230405_1134_aa", role="host"),
            row("a.rvt", "20230531_1515(x64)"),
            row("b.rvt", "20240215_1200", fmt="2025"),
            row("c.rvt", None, fmt=None, status="no_file", source="none")]
    report = fbr.shape_report(rows, "20230405_1134", running={"year": "2024", "build": "x"})
    flags = dict((f["name"], f["flag"]) for f in report["files"])
    assert flags == {"host.rvt": "match", "a.rvt": "mismatch", "b.rvt": "mismatch",
                     "c.rvt": "unknown"}
    summary = report["summary"]
    assert (summary["total"], summary["match"], summary["mismatch"], summary["unknown"]) == (4, 1, 2, 1)
    assert summary["mixed_builds"] is True
    assert summary["distinct_builds"] == ["20230405_1134", "20230531_1515", "20240215_1200"]
    assert report["status"] == "incomplete"
    json.dumps(report)


def test_shape_report_without_bep_build_still_shows_mixed_builds():
    report = fbr.shape_report([row("a.rvt", "20230405_1134"), row("b.rvt", "20230531_1515")], "")
    assert report["expected"] is None
    assert [f["flag"] for f in report["files"]] == ["not_checked", "not_checked"]
    assert report["summary"]["mixed_builds"] is True
    assert report["status"] == "complete"


def test_shape_report_all_match_is_complete():
    report = fbr.shape_report([row("a.rvt", "20230405_1134")], "20230405_1134")
    assert report["status"] == "complete"
    assert report["summary"]["mixed_builds"] is False


# Cache discovery. Every folder is under tmp_path. No real user folder is read.

def test_default_cache_roots(tmp_path):
    base = tmp_path / "Autodesk" / "Revit"
    for year in ("2024", "2026"):
        (base / ("Autodesk Revit " + year) / "CollaborationCache").mkdir(parents=True)
    (base / "Autodesk Revit 2025").mkdir()  # no cache folder
    (base / "Other").mkdir()
    roots = fbr.default_cache_roots(str(tmp_path))
    assert [os.path.basename(os.path.dirname(r)) for r in roots] == [
        "Autodesk Revit 2024", "Autodesk Revit 2026"]
    only = fbr.default_cache_roots(str(tmp_path), years=[2026])
    assert len(only) == 1 and "2026" in only[0]
    assert fbr.default_cache_roots(None) == []
    assert fbr.default_cache_roots(str(tmp_path / "missing")) == []


def test_find_cache_copies_by_name_and_newest_first(tmp_path):
    root = tmp_path / "CollaborationCache"
    old = make_rvt(root / "u1" / "h1", "Model A.rvt")
    new = make_rvt(root / "u1" / "h2", "model a.RVT")
    make_rvt(root / "u1" / "h3", "Other.rvt")
    make_rvt(root / "u1" / "h4_backup", "Model A.rvt")
    os.utime(str(old), (1000, 1000))
    os.utime(str(new), (2000, 2000))
    found = fbr.find_cache_copies([str(root)], model_name="Model A")
    assert [f["path"] for f in found] == [str(new), str(old)]
    assert fbr.find_cache_copies([str(root)], model_name="Model A.rvt")[0]["path"] == str(new)
    assert len(fbr.find_cache_copies([str(root)])) == 3


def test_find_cache_copies_guid_match_comes_first(tmp_path):
    guid = "0f8fad5b-d9cb-469f-a165-70867728950e"
    root = tmp_path / "cache"
    other = make_rvt(root / "x", "Model.rvt")
    hit = make_rvt(root / guid, "Renamed.rvt")
    os.utime(str(hit), (1000, 1000))
    os.utime(str(other), (5000, 5000))
    found = fbr.find_cache_copies([str(root)], model_name="Model", guids=[guid.upper()])
    assert found[0]["path"] == str(hit) and found[0]["guid_match"] is True
    assert found[1]["path"] == str(other)
    only = fbr.find_cache_copies([str(root)], guids=[guid])
    assert [f["path"] for f in only] == [str(hit)]


def test_find_cache_copies_limits(tmp_path):
    root = tmp_path / "cache"
    for index in range(5):
        make_rvt(root, "m%d.rvt" % index)
    assert len(fbr.find_cache_copies([str(root)], max_files=3)) <= 3
    deep = root
    for index in range(4):
        deep = deep / ("d%d" % index)
    make_rvt(deep, "deep.rvt")
    assert fbr.find_cache_copies([str(root)], model_name="deep", max_depth=2) == []
    assert len(fbr.find_cache_copies([str(root)], model_name="deep", max_depth=8)) == 1
    assert fbr.find_cache_copies([str(tmp_path / "none")]) == []
    assert fbr.find_cache_copies(None) == []


def test_cli_exit_code_and_json(tmp_path, capsys):
    good = make_rvt(tmp_path, "good.rvt", build="20230405_1134_x")
    bad = make_rvt(tmp_path, "bad.rvt", build="20230531_1515(x64)")
    assert fbr.cli(["--bep-build", "20230405_1134", str(good)]) == 0
    capsys.readouterr()
    assert fbr.cli(["--bep-build", "20230405_1134", str(good), str(bad)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["mismatch"] == 1


# Revit entry point with fakes.

class Extractor:
    def __init__(self):
        self.paths = []

    def Extract(self, path):
        self.paths.append(path)
        return NS(Format="2024")


class Link:
    def __init__(self, name, model_path, nested=False):
        self.Name = name
        self.IsNestedLink = nested
        self._model_path = model_path

    def GetExternalFileReference(self):
        return NS(GetAbsolutePath=lambda: self._model_path)


def fake_db(links, visible):
    class Collector:
        def __init__(self, doc):
            pass

        def OfClass(self, cls):
            return links

    info = Extractor()
    db = NS(FilteredElementCollector=Collector, RevitLinkType=object, BasicFileInfo=info,
            ModelPathUtils=NS(ConvertModelPathToUserVisiblePath=lambda mp: visible[id(mp)]))
    return db, info


def test_build_report_reads_host_disk_links_cache_and_flags(tmp_path):
    disk = make_rvt(tmp_path / "disk", "Link Disk.rvt", build="20230531_1515(x64)")
    host = make_rvt(tmp_path / "disk", "Host.rvt", build="20230405_1134_x")
    guid = "0f8fad5b-d9cb-469f-a165-70867728950e"
    make_rvt(tmp_path / "cache" / guid, "Cloud Link.rvt", build="20240215_1200")
    disk_path = NS(CloudPath=False)
    cloud_path = NS(CloudPath=True, GetModelGUID=lambda: guid)
    links = [Link("Link Disk", disk_path), Link("Cloud Link", cloud_path),
             Link("Nested", disk_path, nested=True)]
    visible = {id(disk_path): str(disk),
               id(cloud_path): "Autodesk Docs://Project A/Cloud Link.rvt"}
    db, info = fake_db(links, visible)
    doc = NS(IsFamilyDocument=False, IsModelInCloud=False, PathName=str(host), Title="Host")
    app = NS(VersionNumber="2024", VersionBuild="20230405_1134")
    result = rfb.build_report(doc, app, db, {
        "bep_build": "20230405_1134", "cache_roots": [str(tmp_path / "cache")]})
    by_name = dict((f["name"], f) for f in result["files"])
    assert set(by_name) == {"Host.rvt", "Link Disk.rvt", "Cloud Link.rvt"}
    assert by_name["Host.rvt"]["flag"] == "match"
    assert by_name["Link Disk.rvt"]["flag"] == "mismatch"
    assert by_name["Link Disk.rvt"]["source"] == "path"
    assert by_name["Cloud Link.rvt"]["flag"] == "mismatch"
    assert by_name["Cloud Link.rvt"]["source"] == "cache"
    assert by_name["Cloud Link.rvt"]["api_format"] == "2024"
    assert result["summary"]["mismatch"] == 2
    assert result["running"] == {"year": "2024", "build": "20230405_1134"}
    assert result["status"] == "complete"
    text = json.dumps(result)
    assert str(tmp_path) not in text  # no folder path in the output
    assert len(info.paths) == 3


def test_build_report_reports_unreadable_link(tmp_path):
    path = NS(CloudPath=False)
    db, _ = fake_db([Link("Gone", path)], {id(path): str(tmp_path / "Gone.rvt")})
    doc = NS(IsFamilyDocument=False, IsModelInCloud=False, PathName="", Title="Unsaved")
    app = NS(VersionNumber="2024", VersionBuild="b")
    result = rfb.build_report(doc, app, db, {"cache_roots": [], "include_host": False,
                                             "bep_build": "20230405_1134"})
    assert result["files"][0]["flag"] == "unknown"
    assert result["files"][0]["status"] == "no_file"
    assert result["status"] == "incomplete"
    assert "file_build_unreadable" in result["issues"]


def test_build_report_rejects_family_document():
    doc = NS(IsFamilyDocument=True)
    assert rfb.build_report(doc, None, None, {})["error"] == "no_project_document"


def test_build_report_survives_api_failures(tmp_path):
    class Broken:
        IsNestedLink = False
        Name = "Broken"

        def GetExternalFileReference(self):
            raise RuntimeError("no reference")

    db, _ = fake_db([Broken()], {})
    doc = NS(IsFamilyDocument=False, IsModelInCloud=False, PathName="", Title="T")
    app = NS(VersionNumber="2024", VersionBuild="b")
    result = rfb.build_report(doc, app, db, {"cache_roots": [], "include_host": False})
    assert "link_path_unavailable" in result["issues"]
    assert result["files"][0]["name"] == "Broken.rvt"


@pytest.mark.skipif(sys.platform != "win32", reason="Autodesk sample files exist only on Windows")
def test_autodesk_sample_header_if_installed():
    samples = sorted(Path(r"C:\Program Files\Autodesk").glob("Revit 20*/Samples/Snowdon Towers Sample Site.rvt"))
    if not samples:
        pytest.skip("no Autodesk sample installed")
    result = fbr.read_build_header(str(samples[0]))
    assert result["status"] == "ok"
    assert fbr.build_key(result["build"])
