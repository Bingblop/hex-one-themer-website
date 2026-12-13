"""Gallery regression tests using known layer colors and geometry, without pack archives."""
import json
import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools import build_themes as gallery


class GalleryRenderingTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.folder = self.root / "pack"
        self.out = self.root / "site" / "demo"
        self.manifest = {
            "id": "demo",
            "layers": [],
            "colours": {"groups": {
                "qs_tile_active": {"light": "#FF112233", "dark": "#DDEEFF"},
                "qs_tile_inactive": {"light": "#445566", "dark": "#AABBCC"},
            }},
        }

    def add(self, category, resource, color, size=(96, 96), nine_patch=False):
        folder = self.folder / category
        folder.mkdir(parents=True, exist_ok=True)
        picture = Image.new("RGBA", size, color)
        if nine_patch:
            marked = Image.new("RGBA", (size[0] + 2, size[1] + 2), "black")
            marked.paste(picture, (1, 1))
            picture = marked
        picture.save(folder / (resource + (".9.png" if nine_patch else ".png")))
        self.manifest["layers"].append({"category": category, "resources": [resource], "path": category})

    def render(self):
        (self.folder / "pack.json").write_text(json.dumps(self.manifest))
        return gallery.build(gallery.Pack(self.folder), self.out)

    def test_status_sheet_preserves_visible_pixels(self):
        name = "stat_sys_wifi_signal_4"
        self.add("status-bar", name, "white", (57, 42))
        # High-frequency color and fractional coverage at the real Wi-Fi dimensions.
        image = Image.frombytes("RGBA", (57, 42), random.Random(123).randbytes(57 * 42 * 4))
        image.save(self.folder / "status-bar" / (name + ".png"))
        _, layout = self.render()
        with Image.open(self.out / layout["statusBar"][0]) as sheet:
            tile = sheet.convert("RGBA").crop((7, 15, 64, 57))
            for color in ("#141414", "white"):
                base = Image.new("RGBA", image.size, color)
                self.assertEqual(Image.alpha_composite(base, tile).tobytes(),
                                 Image.alpha_composite(base, image).tobytes())
    def test_distinct_panels_and_original_insets(self):
        self.add("qsglyph", "wifi", "red")
        self.add("qsglyph_night", "wifi", "blue")
        self.add("qsglyph-qsflat", "wifi", "white")
        self.add("settingsicon", "network", "green")
        self.add("settingsicon-unique", "network", "yellow")
        entry, layout = self.render()
        self.assertEqual([entry["c"]["qs-light-on"], entry["c"]["qs-light-off"]], ["#112233", "#445566"])
        self.assertEqual([entry["c"]["qs-dark-on"], entry["c"]["qs-dark-off"]], ["#DDEEFF", "#AABBCC"])
        self.assertEqual(entry["c"]["qsTile"], "#DDEEFF")
        self.assertEqual([look["k"] for look in layout["looks"]], [key for key, _, _ in gallery.ICON_LOOKS])
        settings, light, dark = layout["parts"]
        self.assertTrue(settings["hasLooks"])
        self.assertNotIn("hasLooks", light)
        self.assertEqual([light["panel"], dark["panel"]], ["light", "dark"])
        for look in layout["looks"]:
            with Image.open(self.out / look["file"]) as sheet:
                self.assertGreater(sheet.getpixel((30, light["y"] + 30))[0], 240)
                self.assertGreater(sheet.getpixel((30, dark["y"] + 30))[2], 240)
                self.assertEqual(sheet.getpixel((0, dark["y"] + 30))[3], 0)
        with Image.open(self.out / layout["flatQs"][0]) as flat:
            self.assertEqual(flat.getbbox(), (3, 3, 57, 57))

    def test_single_panel_and_incomplete_colors(self):
        self.add("qsglyph", "wifi", "green")
        self.manifest["colours"]["groups"]["qs_tile_inactive"]["dark"] = "broken"
        entry, layout = self.render()
        self.assertNotIn("qs-dark-on", entry["c"])
        self.assertNotIn("qs-dark-off", entry["c"])
        self.assertEqual([part["panel"] for part in layout["parts"]], ["dark"])
    def test_navigation_strips_are_separate_and_keep_their_aspect(self):
        self.add("navbar", "ic_samsung_sysbar_home", "white")
        self.add("navbar", "ic_samsung_sysbar_home_dark", "#222222")
        for suffix, color in (("", "white"), ("_dark", "black")):
            self.add("navbar", "ic_samsung_sysbar_gesture_handle_hint" + suffix, color, (403, 15))
            self.add("navbar", "ic_samsung_sysbar_gesture_hint" + suffix, color, (255, 15))
        self.add("navbar", "ic_samsung_sysbar_gesture_hint_vi", "red", (255, 15))
        _, layout = self.render()
        part, = layout["parts"]
        self.assertEqual(len(part["names"]), 2)
        self.assertEqual(part["alt"], [1])
        file, width, height = part["hints"]
        with Image.open(self.out / file) as sheet:
            self.assertEqual(sheet.size, (width, height))
            ink = sheet.convert("L").point(lambda v: 255 if v >= 128 else 0)
            x0, y0, x1, y1 = ink.crop((0, 0, width, 50)).getbbox()
            self.assertEqual((x1 - x0, y1 - y0), (403, 15))
            self.assertLess(ink.getpixel((width // 2, 138)), 128)
        with patch.object(gallery, "OUT", self.out.parent):
            self.assertTrue(gallery._pack_outputs_exist("demo", layout))
            (self.out / file).unlink()
            self.assertFalse(gallery._pack_outputs_exist("demo", layout))

    def test_dial_keys_crop_guides_and_remain_in_cache_inventory(self):
        for suffix, color in (("", "red"), ("_night", "blue")):
            self.add("dialpad" + suffix, "keypad_background", "white")
            self.add("dialpad" + suffix, "keypad_button_bg", color, (318, 246), nine_patch=True)
        _, layout = self.render()
        self.assertEqual(len(layout["modes"]), 2)
        for index, mode in enumerate(layout["modes"]):
            self.assertFalse(mode["dial"])
            self.assertIn("panel", mode)
            with Image.open(self.out / mode["key"]) as key:
                self.assertEqual(key.size, (318, 246))
                self.assertGreater(key.getpixel((0, 0))[index * 2], 240)
        with patch.object(gallery, "OUT", self.out.parent):
            self.assertTrue(gallery._pack_outputs_exist("demo", layout))
            (self.out / layout["modes"][1]["key"]).unlink()
            self.assertFalse(gallery._pack_outputs_exist("demo", layout))

    def test_dialer_ink_preserves_contrast_and_respects_readable_defaults(self):
        dark_key = Image.new("RGB", (318, 246), "#182A31")
        self.assertEqual(gallery.dial_ink(dark_key, "#253433"), "#FFFFFF")
        self.assertEqual(gallery.dial_ink(dark_key, "#CCF3EC"), "#CCF3EC")
        white_key = Image.new("RGB", (318, 246), "white")
        self.assertEqual(gallery.dial_ink(white_key, "#FAF7FF"), "#000000")

    def test_app_icons_poster_preserved_and_registered(self):
        self.add("qsglyph", "wifi", "green")
        self.out.mkdir(parents=True, exist_ok=True)
        poster_path = self.out / gallery.APP_ICONS_FILE
        Image.new("RGB", (1080, 1350), "#10141C").save(poster_path, "WEBP", quality=85)
        entry1, layout = self.render()
        self.assertTrue(poster_path.is_file(), "build() must preserve app-icons.webp")
        self.assertEqual(layout.get("appIcons"), [gallery.APP_ICONS_FILE, 1080, 1350])
        with patch.object(gallery, "OUT", self.out.parent):
            self.assertTrue(gallery._pack_outputs_exist("demo", layout))
            Image.new("RGB", (1080, 1350), "#224466").save(poster_path, "WEBP", quality=85)
            entry2, _ = self.render()
            self.assertNotEqual(entry1["v"], entry2["v"])
            poster_path.unlink()
            self.assertFalse(gallery._pack_outputs_exist("demo", layout))

    def test_absent_app_icons_omits_manifest_key(self):
        self.add("qsglyph", "wifi", "green")
        _entry, layout = self.render()
        self.assertNotIn("appIcons", layout)
        with patch.object(gallery, "OUT", self.out.parent):
            self.assertTrue(gallery._pack_outputs_exist("demo", layout))


class RenderAppIconsTest(unittest.TestCase):
    def test_wrap_max_two_lines_modes_and_ellipsis_fallback(self):
        from PIL import ImageDraw
        from tools import render_app_icons as rai

        canvas = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)

        sz1, lines1 = rai._wrap_max_two_lines(draw, "Maps", 96)
        self.assertEqual(sz1, 15)
        self.assertEqual(lines1, ["Maps"])

        sz2, lines2 = rai._wrap_max_two_lines(draw, "Samsung Health Monitor", 96)
        self.assertEqual(len(lines2), 2)
        self.assertGreaterEqual(sz2, 10)
        self.assertFalse(any("…" in ln for ln in lines2))

        sz3, lines3 = rai._wrap_max_two_lines(draw, "Supercalifragilisticexpialidocious", 70)
        self.assertEqual(sz3, 9)
        self.assertEqual(len(lines3), 1)
        self.assertTrue(lines3[0].endswith("…"))

    def test_compose_pack_poster_validates_atlas_and_handles_long_name(self):
        from tools import render_app_icons as rai

        pack = {
            "id": "demo",
            "name": "Ultra Extraordinarily Long Custom Pack Title",
            "colors": {
                "bg": "#10141C",
                "card": "#1B2230",
                "ink": "#FFFFFF",
                "accent": "#3DE0F5",
                "second": "#FF6B5B",
                "page": "#F2F4F8",
                "pageAccent": "#1E6FD9",
            },
        }
        apps = [
            {"pkg": "com.samsung.a", "group": "samsung", "label": "Camera", "glyph": "camera", "family": 0},
            {"pkg": "com.google.b", "group": "google", "label": "Google Maps", "glyph": "maps", "family": 1},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_ok = tmp_path / "ok.png"
            Image.new("RGBA", (1120, 1232), (80, 180, 240, 255)).save(raw_ok, "PNG")
            out_webp = tmp_path / "app-icons.webp"
            pid, size = rai.compose_pack_poster(pack, apps, raw_ok, out_webp)
            self.assertEqual(pid, "demo")
            self.assertGreater(size, 0)
            with Image.open(out_webp) as im:
                self.assertEqual(im.size, (1080, 1350))

            raw_small = tmp_path / "small.png"
            Image.new("RGBA", (64, 64), (80, 180, 240, 255)).save(raw_small, "PNG")
            with self.assertRaises(ValueError):
                rai.compose_pack_poster(pack, apps, raw_small, tmp_path / "bad.webp")


if __name__ == "__main__":
    unittest.main()
