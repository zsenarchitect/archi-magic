"""Offline tests for scripts/rhino_texture_check.py (no Rhino needed)."""
import importlib.util
import io
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rhino_texture_check", os.path.join(HERE, "..", "scripts", "rhino_texture_check.py"))
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)

NEW_A = "C:\\Projects\\Project A\\textures\\model-a"
NEW_B = "C:\\Projects\\Project A\\textures\\model-b"


class Paths(unittest.TestCase):
    def test_in_folder_ignores_case_and_separators(self):
        self.assertTrue(t.in_folder("c:/projects/project a/TEXTURES/model-a/wood.jpg", NEW_A + "\\"))

    def test_sibling_folder_with_same_prefix_is_outside(self):
        self.assertFalse(t.in_folder(NEW_A + "-old\\wood.jpg", NEW_A))

    def test_repeated_names_from_two_models_clash_in_one_folder(self):
        paths = [NEW_A + "\\Unnamed-0-3.png", NEW_B + "\\Unnamed-0-3.png", NEW_A + "\\wood.jpg"]
        self.assertEqual(t.name_clashes(paths), ["unnamed-0-3.png"])

    def test_same_file_twice_is_not_a_clash(self):
        self.assertEqual(t.name_clashes([NEW_A + "\\wood.jpg", NEW_A.upper() + "\\WOOD.jpg"]), [])


class Summary(unittest.TestCase):
    def test_clean_after_repath(self):
        entries = [{"material": "Wood", "path": NEW_A + "\\wood.jpg"},
                   {"material": "Floor", "path": NEW_A + "\\wood.jpg"},
                   {"material": "Glass", "path": NEW_A + "\\Unnamed-0-3.png"}]
        s = t.summarize_textures(entries, NEW_A, lambda p: True, 0)
        self.assertTrue(s["ok"])
        self.assertEqual((s["texture_count"], s["unique_files"]), (3, 2))

    def test_texture_left_in_another_models_folder_is_reported(self):
        # The leftover-materials pitfall: a material from the previous file still points elsewhere.
        entries = [{"material": "Wood", "path": NEW_A + "\\wood.jpg"},
                   {"material": "Old", "path": NEW_B + "\\Unnamed-0-3.png"}]
        s = t.summarize_textures(entries, NEW_A, lambda p: True, 0)
        self.assertFalse(s["ok"])
        self.assertEqual(s["outside_folder"]["paths"], [NEW_B + "\\Unnamed-0-3.png"])

    def test_missing_and_embedded_are_problems(self):
        entries = [{"material": "Wood", "path": NEW_A + "\\wood.jpg"}]
        s = t.summarize_textures(entries, NEW_A, lambda p: False, 12)
        self.assertEqual(s["missing"]["count"], 1)
        self.assertEqual(len(s["problems"]), 2)

    def test_embedded_unknown_is_not_a_problem(self):
        s = t.summarize_textures([], "", lambda p: True, None)
        self.assertTrue(s["ok"])
        self.assertIsNone(s["embedded_files"])

    def test_no_folder_given_skips_outside_check(self):
        s = t.summarize_textures([{"material": "W", "path": "D:\\any\\w.jpg"}], "", lambda p: True, 0)
        self.assertEqual(s["outside_folder"]["count"], 0)


class Fakes(unittest.TestCase):
    class Tex(object):
        def __init__(self, f):
            self.FileName = f

    def test_material_without_get_textures_uses_slots(self):
        class Old(object):
            def GetBitmapTexture(self):
                return Fakes.Tex("a.jpg")

            def GetBumpTexture(self):
                return None
        self.assertEqual(t.material_textures(Old()), ["a.jpg"])

    def test_embedded_count_from_count_or_len_or_unknown(self):
        class WithCount(object):
            class EmbeddedFiles(object):
                Count = 4

        class WithList(object):
            EmbeddedFiles = [1, 2]

        self.assertEqual(t.embedded_file_count(WithCount()), 4)
        self.assertEqual(t.embedded_file_count(WithList()), 2)
        self.assertIsNone(t.embedded_file_count(object()))


class StaleBytes(unittest.TestCase):
    """The #292 follow-up: old unpack paths stay in the render-material data."""

    DATA = (b"\x00head" + b"C:\\Temp\\UnpackedFiles\\a.png" + b"\x00" * 7
            + "D:\\old-textures\\unpackedfiles\\b.png".encode("utf-16-le") + b"tail")

    def hits(self, data, texts, chunk):
        return t.count_text_hits(io.BytesIO(data), texts, chunk)

    def test_ascii_and_utf16_hits_ignore_case(self):
        h = self.hits(self.DATA, ["UnpackedFiles", "old-textures"], 1 << 20)
        self.assertEqual(h["UnpackedFiles"], {"ascii": 1, "utf16": 1})
        self.assertEqual(h["old-textures"], {"ascii": 0, "utf16": 1})

    def test_every_chunk_size_gives_the_same_counts(self):
        # A hit across a chunk border is counted once, never twice and never zero times.
        expected = self.hits(self.DATA, ["UnpackedFiles", "old-textures"], 1 << 20)
        for chunk in range(1, 40):
            self.assertEqual(self.hits(self.DATA, ["UnpackedFiles", "old-textures"], chunk), expected, chunk)

    def test_repeated_hits_back_to_back(self):
        h = self.hits(b"abab" * 5, ["ab"], 3)
        self.assertEqual(h["ab"]["ascii"], 10)

    def test_non_ascii_folder_names_hit_in_both_encodings(self):
        # Many CJK characters have a UTF-16 high byte in A-Z; bytes.lower() changes it.
        names = [u"\u4e2d\u6587\u7eb9\u7406", u"Textur\u00e9s-Alt", u"Pl\u00c4ne"]
        for name in names:
            data = (b"x" + ("D:\\" + name + "\\a.png").encode("utf-8") + b"\x00"
                    + ("D:\\" + name + "\\b.png").encode("utf-16-le"))
            for chunk in (3, 7, 1 << 20):
                h = self.hits(data, [name], chunk)
                self.assertEqual(h[name], {"ascii": 1, "utf16": 1}, (name, chunk))

    def test_default_text_is_not_searched_twice(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.3dm")
            with open(p, "wb") as fh:
                fh.write(b"UnpackedFiles")
            out, _ = t.check_saved(p, "", ["unpackedfiles"], 50, lambda path: ([], 0))
        self.assertEqual(list(out["stale_text_hits"]), ["UnpackedFiles"])
        self.assertEqual(len(out["problems"]), 1)

    def test_clean_file_has_no_problems(self):
        h = self.hits(b"\x00" * 100 + b"textures\\model-a\\wood.jpg", ["UnpackedFiles"], 16)
        self.assertEqual(t.stale_problems(h), [])

    def test_any_hit_is_a_problem(self):
        h = self.hits(self.DATA, ["UnpackedFiles"], 16)
        self.assertEqual(len(t.stale_problems(h)), 1)


class SavedFiles(unittest.TestCase):
    """check_saved and check_many with a fake reader (no Rhino)."""

    def write(self, folder, name, data):
        p = os.path.join(folder, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def test_texture_table_clean_but_bytes_stale_is_not_ok(self):
        # The weak check passed: GetTextures() paths in the folder and 0 embedded files.
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, "a.3dm", b"render data UnpackedFiles\\DocumentX\\Unnamed-1.png")
            tex = os.path.join(d, "Unnamed-1.png")
            open(tex, "wb").close()
            reader = lambda path: ([{"material": "M", "path": tex}], 0)
            out, paths = t.check_saved(p, d, [], 50, reader)
        self.assertFalse(out["ok"])
        self.assertEqual(out["stale_text_hits"]["UnpackedFiles"]["ascii"], 1)
        self.assertEqual(paths, [tex])

    def test_old_folder_name_from_input_is_searched(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, "a.3dm", b"x old-tex-folder y")
            out, _ = t.check_saved(p, "", ["old-tex-folder"], 50, lambda path: ([], 0))
        self.assertFalse(out["ok"])
        self.assertIn("old-tex-folder", out["stale_text_hits"])

    def test_clean_saved_file_is_ok(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, "a.3dm", b"clean")
            out, _ = t.check_saved(p, "", [], 50, lambda path: ([], 0))
        self.assertTrue(out["ok"])

    def test_missing_file_is_an_error_not_ok(self):
        out, paths = t.check_saved(os.path.join(tempfile.gettempdir(), "no-such-file.3dm"), "", [], 50,
                                   lambda path: ([], 0))
        self.assertEqual(out["status"], "error")
        self.assertFalse(out["ok"])

    def test_two_models_with_same_image_name_are_flagged(self):
        # The worksession pitfall: both models use Unnamed-1.png from their own folder.
        with tempfile.TemporaryDirectory() as d:
            a = self.write(d, "a.3dm", b"clean")
            b = self.write(d, "b.3dm", b"clean")
            files = {a: [{"material": "M", "path": NEW_A + "\\Unnamed-1.png"}],
                     b: [{"material": "M", "path": NEW_B + "\\Unnamed-1.png"},
                         {"material": "N", "path": NEW_B + "\\wood.jpg"}]}
            out = t.check_many([a, b], [], 50, lambda path: (files[path], 0))
        self.assertFalse(out["ok"])
        self.assertEqual(out["shared_names"], {"count": 1, "names": ["unnamed-1.png"]})

    def test_prefixed_names_for_each_model_pass(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.write(d, "a.3dm", b"clean")
            b = self.write(d, "b.3dm", b"clean")
            files = {a: [{"material": "M", "path": NEW_A + "\\model-a_Unnamed-1.png"}],
                     b: [{"material": "M", "path": NEW_B + "\\model-b_Unnamed-1.png"}]}
            out = t.check_many([a, b], [], 50, lambda path: (files[path], 0))
        self.assertEqual(out["shared_names"]["count"], 0)
        self.assertEqual(out["problems"], [])


if __name__ == "__main__":
    unittest.main()
