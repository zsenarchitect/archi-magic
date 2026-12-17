"""Recipe pack checks for am-safe-change (Phase 5 of the skill family tree).

Every recipe sits in exactly one pack and is listed in that pack's INDEX.md.
Every relative markdown link in the skill resolves. No file links to the old
flat recipe path of a moved recipe.
"""
import os
import re
import subprocess

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECIPES = os.path.join(SKILL, "recipes")
REPO = os.path.dirname(os.path.dirname(SKILL))
ROOT_PAGES = {"check-and-verify.md", "plan-graphics.md", "rule-from-examples.md"}
PACKS = ["sheets-and-views", "annotation-and-dimensions", "graphics-and-materials",
         "datums-and-geometry", "families-and-content", "data-and-parameters"]
LINK = re.compile(r"\]\(([^)\s]+)\)")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _pack_recipes():
    found = {}
    for pack in PACKS:
        folder = os.path.join(RECIPES, pack)
        assert os.path.isdir(folder), pack
        found[pack] = sorted(n for n in os.listdir(folder)
                             if n.endswith(".md") and n != "INDEX.md")
    return found


def test_recipes_root_has_only_protocol_pages_and_packs():
    for name in os.listdir(RECIPES):
        path = os.path.join(RECIPES, name)
        if os.path.isdir(path):
            assert name in PACKS, "unknown pack folder: " + name
        else:
            assert name in ROOT_PAGES, "recipe outside a pack: " + name
    for name in ROOT_PAGES:
        assert os.path.isfile(os.path.join(RECIPES, name)), name


def test_each_recipe_is_in_exactly_one_pack_index():
    packs = _pack_recipes()
    indexes = {p: _read(os.path.join(RECIPES, p, "INDEX.md")) for p in PACKS}
    seen = {}
    for pack, names in packs.items():
        assert names, "empty pack: " + pack
        for name in names:
            assert name not in seen, "%s is in two packs" % name
            seen[name] = pack
            for other, text in indexes.items():
                listed = ("](%s)" % name) in text
                assert listed == (other == pack), \
                    "%s must be listed in %s INDEX.md only" % (name, pack)


def test_index_lists_only_files_in_its_pack():
    packs = _pack_recipes()
    for pack in PACKS:
        text = _read(os.path.join(RECIPES, pack, "INDEX.md"))
        rows = re.findall(r"^\| \[[^\]]+\]\(([^)]+\.md)\)", text, re.M)
        assert sorted(rows) == packs[pack], pack


def test_skill_md_lists_every_pack_index():
    text = _read(os.path.join(SKILL, "SKILL.md"))
    for pack in PACKS:
        assert "recipes/%s/INDEX.md" % pack in text, pack


def _skill_markdown_files():
    out = [os.path.join(SKILL, "SKILL.md")]
    for folder, _dirs, files in os.walk(SKILL):
        rel = os.path.relpath(folder, SKILL).replace("\\", "/")
        if rel.split("/")[0] in ("recipes", "references"):
            out.extend(os.path.join(folder, n) for n in files if n.endswith(".md"))
    return out


def _unresolved(path):
    bad = []
    in_fence = False
    for line in _read(path).splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if in_fence:
            continue
        for target in LINK.findall(line):
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            file_part = target.split("#")[0]
            if not file_part:
                continue
            resolved = os.path.normpath(os.path.join(os.path.dirname(path), file_part))
            if not os.path.exists(resolved):
                bad.append(target)
    return bad


def test_relative_links_in_skill_resolve():
    problems = []
    for path in _skill_markdown_files():
        for target in _unresolved(path):
            problems.append("%s -> %s" % (os.path.relpath(path, SKILL), target))
    assert not problems, "\n".join(problems)


def _tracked_text_files():
    try:
        out = subprocess.check_output(["git", "-C", REPO, "ls-files"], text=True,
                                      stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [n for n in out.splitlines() if n.endswith((".md", ".json", ".ps1", ".yml"))]


def test_no_file_links_to_old_flat_recipe_path():
    files = _tracked_text_files()
    if files is None:
        return  # not a git checkout: nothing to scan
    moved = [n[:-3] for names in _pack_recipes().values() for n in names]
    pattern = re.compile(r"am-safe-change/recipes/(%s)\.md" % "|".join(map(re.escape, moved)))
    problems = []
    for name in files:
        path = os.path.join(REPO, name)
        if not os.path.isfile(path):
            continue
        try:
            text = _read(path)
        except UnicodeDecodeError:
            continue
        for m in pattern.finditer(text):
            problems.append("%s: %s" % (name, m.group(0)))
    assert not problems, "\n".join(problems)


def test_other_skills_link_to_existing_recipe_files():
    files = _tracked_text_files()
    if files is None:
        return
    pattern = re.compile(r"\]\(([^)\s#]*am-safe-change/recipes/[^)\s#]+\.md)")
    problems = []
    for name in files:
        if not name.endswith(".md"):
            continue
        path = os.path.join(REPO, name)
        if not os.path.isfile(path):
            continue
        for target in pattern.findall(_read(path)):
            resolved = os.path.normpath(os.path.join(os.path.dirname(path), target))
            if not os.path.exists(resolved):
                problems.append("%s -> %s" % (name, target))
    assert not problems, "\n".join(problems)


def test_recipe_index_lists_every_recipe_and_links_exist():
    index = os.path.join(SKILL, "references", "recipe-index.md")
    text = _read(index)
    expected = set(ROOT_PAGES)
    for pack, names in _pack_recipes().items():
        expected.update("%s/%s" % (pack, n) for n in names)
    linked = set()
    missing_files = []
    for target in LINK.findall(text):
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
            continue
        file_part = target.split("#")[0]
        if not file_part:
            continue
        resolved = os.path.normpath(os.path.join(os.path.dirname(index), file_part))
        if not os.path.exists(resolved):
            missing_files.append(target)
        rel = os.path.relpath(resolved, RECIPES).replace("\\", "/")
        if not rel.startswith(".."):
            linked.add(rel)
    assert not missing_files, "recipe-index.md links to missing files: %s" % missing_files
    assert not (expected - linked), \
        "recipe-index.md misses: %s" % sorted(expected - linked)
