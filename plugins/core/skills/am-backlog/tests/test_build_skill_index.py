"""Tests for scripts/build-skill-index.py (the provider-neutral skills index).

CI runs Python tests only in skills/*/tests, so this file lives here, next to
the other repo-maintenance tests of am-backlog. Run with pytest or with
    python -m unittest discover -s tests -v
No network is needed.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("build_skill_index", str(REPO / "scripts" / "build-skill-index.py"))
bsi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bsi)


def write_skill(root, rel, name, desc):
    d = root / rel
    d.mkdir(parents=True)
    meta = 'metadata:\n  layer: "L2"\n  app: "none"\n  mode: "read"\n  consumes: ""\n  produces: ""\n  next: ""\n'
    (d / "SKILL.md").write_bytes(
        ("---\nname: %s\ndescription: %s\n%s---\n\n# %s\n" % (name, desc, meta, name)).encode("utf-8"))


class BuildSkillIndexTests(unittest.TestCase):
    def make_root(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write_skill(root, "skills/am-zeta", "am-zeta", "Last skill. Use for | pipes.")
        write_skill(root, "skills/am-alpha", "am-alpha", "First skill.")
        write_skill(root, "plugins/revit/skills/am-mid", "am-mid", "Moved — skill with “quotes”.")
        return root

    def test_sorted_and_deterministic(self):
        root = self.make_root()
        text = bsi.build(root)
        rows = [l for l in text.split("\n") if l.startswith("| `am-")]
        self.assertEqual([r.split("`")[1] for r in rows], ["am-alpha", "am-mid", "am-zeta"])
        self.assertEqual(text, bsi.build(root))
        self.assertIn("`plugins/revit/skills/am-mid/SKILL.md`", text)

    def test_pipe_escaped_and_ascii(self):
        text = bsi.build(self.make_root())
        self.assertIn("Use for \\| pipes.", text)
        text.encode("ascii")

    def test_description_cut_at_fixed_length(self):
        long = "word " * 100
        cut = bsi.clean_description(long)
        self.assertEqual(len(cut), bsi.MAX_DESC)
        self.assertTrue(cut.endswith("..."))
        self.assertEqual(bsi.clean_description("short"), "short")

    def test_quoted_description_unquoted(self):
        self.assertEqual(bsi.clean_description('"Quoted text."'), "Quoted text.")

    def test_check_detects_stale_and_missing(self):
        root = self.make_root()
        self.assertEqual(bsi.main(["--check", "--root", str(root)]), 1)  # missing file
        self.assertEqual(bsi.main(["--root", str(root)]), 0)
        self.assertEqual(bsi.main(["--check", "--root", str(root)]), 0)
        write_skill(root, "skills/am-new", "am-new", "New.")
        self.assertEqual(bsi.main(["--check", "--root", str(root)]), 1)  # stale
        (root / bsi.INDEX).write_bytes(bsi.build(root).replace("\n", "\r\n").encode("utf-8"))
        (root / bsi.TREE).write_bytes(bsi.build_tree(bsi.find_skills(root)).encode("utf-8"))  # the tree is stale too
        self.assertEqual(bsi.main(["--check", "--root", str(root)]), 0)  # CRLF checkout is fine

    def test_repo_index_is_current(self):
        self.assertEqual(bsi.main(["--check", "--root", str(REPO)]), 0)


if __name__ == "__main__":
    unittest.main()
