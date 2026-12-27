# SPDX-License-Identifier: AGPL-3.0-only
import copy
import json
import tempfile
import unittest
from pathlib import Path

from preview import APPEARANCE, PROFILE, apply_profile, prepare


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.original = {
            "version": 25,
            "theme": "light",
            "dark_shade": "gray",
            "material": "mica",
            "backdrop": "acrylic",
            "pinned": ["synthetic folder"],
            "show_extensions": True,
            "open_folders_in_arke": False,
            "future_setting": {"nested": [1, 2, {"unknown": True}]},
        }

    def test_profiles_preserve_every_nonappearance_setting(self):
        frozen = copy.deepcopy(self.original)
        for name in PROFILE["materials"]:
            with self.subTest(name=name):
                result = apply_profile(self.original, name)
                self.assertEqual(self.original, frozen)
                self.assertEqual({k: v for k, v in result.items() if k not in APPEARANCE},
                                 {k: v for k, v in frozen.items() if k not in APPEARANCE})
                self.assertEqual(result["theme"], self.original["theme"])
                self.assertEqual(result["dark_shade"], self.original["dark_shade"])
                self.assertEqual(result["background_image"], None)
                self.assertRegex(result["accent"], r"^#[0-9a-f]{6}$")
                self.assertRegex(result["tint"], r"^#[0-9a-f]{6}$")

    def test_all_materials_preserve_light_dark_system_and_dark_shade(self):
        for mode in ("light", "dark", "system"):
            for shade in ("black", "gray", "pure"):
                for material in PROFILE["materials"]:
                    with self.subTest(mode=mode, shade=shade, material=material):
                        result = apply_profile({"theme": mode, "dark_shade": shade}, material)
                        self.assertEqual((result["theme"], result["dark_shade"]), (mode, shade))
        result = apply_profile({}, "solid")
        self.assertNotIn("theme", result)
        self.assertNotIn("dark_shade", result)

    def test_nonacrylic_clears_the_legacy_override(self):
        for name, expected in [("solid", "solid"), ("mica-alt", "mica_alt")]:
            result = apply_profile(self.original, name)
            self.assertNotIn("backdrop", result)
            self.assertEqual(result["material"], expected)
        result = apply_profile(self.original, "acrylic")
        self.assertEqual((result["material"], result["backdrop"]), ("mica", "acrylic"))

    def test_file_generation_never_overwrites_source_or_existing_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "base.json"
            output = Path(td) / "preview.json"
            original = json.dumps(self.original).encode()
            base.write_bytes(original)
            prepare(base, output, "solid")
            expected = output.read_bytes()
            self.assertEqual(json.loads(expected), apply_profile(self.original, "solid"))
            with self.assertRaises(FileExistsError):
                prepare(base, output, "acrylic")
            with self.assertRaises(FileExistsError):
                prepare(base, base, "mica-alt")
            self.assertEqual(base.read_bytes(), original)
            self.assertEqual(output.read_bytes(), expected)

    def test_malformed_input_fails_without_creating_output(self):
        with tempfile.TemporaryDirectory() as td:
            base, out = Path(td) / "base.json", Path(td) / "out.json"
            for content in ('[]', '{"a":1,"a":2}', '{"a":NaN}', '{bad', '{"a":Infinity}', '{"a":1e999}'):
                base.write_text(content)
                with self.assertRaises(ValueError):
                    prepare(base, out, "solid")
                self.assertFalse(out.exists())

    def test_reject_unknown_profile(self):
        with self.assertRaises(ValueError):
            apply_profile(self.original, "unknown")


if __name__ == "__main__":
    unittest.main()
