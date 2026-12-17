"""The hand-off helper copy in this skill (source: scripts/lib/handoff.py). Offline, synthetic data."""
import importlib.util
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
COPY = SKILL / "scripts" / "handoff.py"


def _load():
    spec = importlib.util.spec_from_file_location("handoff_copy", str(COPY))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_round_trip_show_latest(tmp_path, monkeypatch):
    monkeypatch.setenv("AM_RUNS_DIR", str(tmp_path / "runs"))
    h = _load()
    items = [{"id": 1, "sheet": "A101", "ref": "r", "text_hash": "sha256:x", "status": "open"}]
    path = h.write("am-markup-intake", "tracker", items, document_id="Project A",
                   next_skills="am-safe-change am-issue-board")
    data, problems = h.read(path)
    assert problems == [] and data["items"] == items
    assert "Project A" not in Path(path).read_text(encoding="utf-8")
    assert h.latest(kind="tracker") == path
    assert "kind:     tracker" in h.show_text(data)


def test_copy_matches_source_when_source_exists():
    src = SKILL.parents[1] / "scripts" / "lib" / "handoff.py"
    if src.is_file():
        assert COPY.read_bytes() == src.read_bytes()


def test_bad_file_is_refused(tmp_path):
    h = _load()
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"schema": "x"}))
    data, problems = h.read(p)
    assert problems
