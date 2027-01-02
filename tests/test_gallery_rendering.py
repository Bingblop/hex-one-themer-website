"""Gallery regression tests using known layer colors and geometry, without pack archives."""
import json
import os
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

    def test_catalogue_names_match_cached_gallery_and_every_preview(self):
        import re
        config = json.loads(gallery.CONFIG.read_text("utf-8"))
        lock = json.loads((gallery.SITE / "tools/themes.lock.json").read_text("utf-8"))
        bot = json.loads((gallery.SITE / "hex-next-bot/src/data/catalog.snapshot.json").read_text("utf-8"))
        html = gallery.INDEX.read_text("utf-8")
        manifest = json.loads(re.search(r'id="themes-data">(.*)</script>', html)[1])
        self.assertIn(gallery.page_block(manifest), html)
        self.assertEqual(list(lock), config["order"])
        self.assertEqual([theme["id"] for theme in manifest["themes"]], config["order"])
        self.assertEqual([pack["id"] for pack in bot["packs"]], config["order"])
        self.assertEqual(set(config["displayNames"]), set(config["order"]))
        self.assertEqual(len(set(config["displayNames"].values())), 55)
        for theme, pack in zip(manifest["themes"], bot["packs"]):
            pack_id = theme["id"]
            expected = config["displayNames"][pack_id]
            with self.subTest(pack=pack_id):
                self.assertEqual(theme["name"], expected)
                self.assertEqual(lock[pack_id]["entry"]["name"], expected)
                self.assertEqual(lock[pack_id]["schemaVersion"], gallery.BUILD_SCHEMA_VERSION)
                self.assertEqual(pack["name"], expected)
                self.assertEqual(theme.get("free", False), pack_id == "heroes")
                self.assertEqual(
                    [look["k"] for look in manifest["layouts"][theme["l"]]["looks"]],
                    [key for key, _, _ in gallery.ICON_LOOKS],
                )
                self.assertEqual(theme["v"], pack["artVersion"])
                self.assertEqual(len(pack["slides"]), 16)
                self.assertEqual(len({slide["file"] for slide in pack["slides"]}), 16)
                for slide in pack["slides"]:
                    self.assertTrue(slide["caption"].startswith(expected + " — "))

    def test_optional_panel_backgrounds_are_separate_from_qs_icon_layers(self):
        self.add("qsglyph", "quick_panel_background", "green")
        _, before = self.render()
        self.assertEqual(before["pics"], [])
        folder = self.folder / "quick_panel"
        folder.mkdir()
        for suffix in ("day", "night"):
            Image.new("RGB", (120, 240), "blue").save(folder / f"bg_{suffix}.png")
        _, layout = self.render()
        self.assertEqual([p[0] for p in layout["pics"]], ["qs-bg.webp", "qs-bg-night.webp"])
        self.assertEqual(layout["parts"][0]["k"], "qsglyph")
        with patch.object(gallery, "OUT", self.out.parent):
            self.assertTrue(gallery._pack_outputs_exist("demo", layout))
            (self.out / "qs-bg.webp").unlink()
            self.assertFalse(gallery._pack_outputs_exist("demo", layout))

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
        self.assertEqual(
            [look["k"] for look in layout["looks"]],
            ["regular-frameless", "unique-frameless", "regular-framed", "unique-framed"],
        )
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

    def test_changed_only_rebuilds_when_app_icons_bytes_change(self):
        import io
        import json
        import zipfile
        from contextlib import redirect_stdout

        self.add("qsglyph", "wifi", "green")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            site_dir = tmp_path / "site"
            tools_dir = site_dir / "tools"
            out_dir = site_dir / "assets" / "themes"
            packs_dir = tmp_path / "packs"
            work_dir = tmp_path / "work"
            tools_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)
            packs_dir.mkdir(parents=True)

            (tools_dir / "themes.json").write_text(json.dumps({"order": ["demo"]}), "utf-8")
            (self.folder / "pack.json").write_text(json.dumps(self.manifest), "utf-8")
            zip_path = packs_dir / "demo.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                for p in sorted(self.folder.rglob("*")):
                    if p.is_file():
                        zf.write(p, p.relative_to(self.folder))

            poster_path = out_dir / "demo" / gallery.APP_ICONS_FILE
            poster_path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (1080, 1350), "#10141C").save(poster_path, "WEBP", quality=85)

            import sys
            argv = ["--packs", str(packs_dir), "--work", str(work_dir), "--changed-only", "--no-page", "--workers", "1"]
            with (
                patch.object(gallery, "SITE", site_dir),
                patch.object(gallery, "CONFIG", tools_dir / "themes.json"),
                patch.object(gallery, "OUT", out_dir),
                patch.object(sys, "argv", ["build_themes.py", *argv]),
                patch.dict(os.environ, {"HEX_PACK_DISPLAY_NAMES": ""}),
            ):
                buf1 = io.StringIO()
                with redirect_stdout(buf1):
                    gallery.main()
                self.assertIn("1 rebuilt, 0 unchanged", buf1.getvalue())
                lock1 = json.loads((tools_dir / "themes.lock.json").read_text("utf-8"))["demo"]

                # A label change must reach cached entries without touching artwork.
                labels = tmp_path / "names.json"
                labels.write_text(json.dumps({"demo": "Pokémon"}), "utf-8")
                os.environ["HEX_PACK_DISPLAY_NAMES"] = str(labels)
                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    gallery.main()
                self.assertIn("0 rebuilt, 1 unchanged", buf2.getvalue())
                lock2 = json.loads((tools_dir / "themes.lock.json").read_text("utf-8"))["demo"]
                self.assertEqual(lock2["entry"]["name"], "Pokémon")
                self.assertEqual(lock2["entry"]["v"], lock1["entry"]["v"])
                self.assertEqual(json.loads(gallery.CONFIG.read_text("utf-8"))["displayNames"]["demo"], "Pokémon")

                # A partial or malformed upstream export must leave the saved config intact.
                labels.write_text("{}", "utf-8")
                with self.assertRaisesRegex(SystemExit, "must include a title"):
                    gallery.main()
                del os.environ["HEX_PACK_DISPLAY_NAMES"]

                # Mutating app-icons.webp bytes alone must invalidate --changed-only and update v + appIconsSha256.
                Image.new("RGB", (1080, 1350), "#336699").save(poster_path, "WEBP", quality=85)
                buf3 = io.StringIO()
                with redirect_stdout(buf3):
                    gallery.main()
                self.assertIn("1 rebuilt, 0 unchanged", buf3.getvalue())
                lock3 = json.loads((tools_dir / "themes.lock.json").read_text("utf-8"))["demo"]
                self.assertEqual(lock3["entry"]["name"], "Pokémon")
                self.assertNotEqual(lock1["appIconsSha256"], lock3["appIconsSha256"])
                self.assertNotEqual(lock1["entry"]["v"], lock3["entry"]["v"])

                # A stale schemaVersion (e.g. schema-8 cache after look-order bump) must force a rebuild.
                stale_lock = json.loads((tools_dir / "themes.lock.json").read_text("utf-8"))
                stale_lock["demo"]["schemaVersion"] = gallery.BUILD_SCHEMA_VERSION - 1
                stale_lock["demo"]["layout"]["looks"] = []
                (tools_dir / "themes.lock.json").write_text(json.dumps(stale_lock), "utf-8")
                buf4 = io.StringIO()
                with redirect_stdout(buf4):
                    gallery.main()
                self.assertIn("1 rebuilt, 0 unchanged", buf4.getvalue())
                lock4 = json.loads((tools_dir / "themes.lock.json").read_text("utf-8"))["demo"]
                self.assertEqual(lock4["schemaVersion"], gallery.BUILD_SCHEMA_VERSION)
                self.assertEqual(lock4["layout"]["looks"], lock3["layout"]["looks"])


    def test_miscellaneous_shows_dark_then_light_and_strips_nine_patch_guides(self):
        self.add("misc", "misc_icon", "red")
        self.add("misc", "misc_btn_primary", "#00FF00", (60, 60), nine_patch=True)
        self.add("misc_night", "misc_icon", "blue")
        self.add("misc_night", "misc_btn_primary", "#00FFFF", (60, 60), nine_patch=True)
        # Non-misc categories still exclude nine-patch drawables from icon grids.
        self.add("settingsicon", "sec_ic_settings_wifi", "white")
        self.add("settingsicon", "ignored_patch", "yellow", (60, 60), nine_patch=True)
        _, layout = self.render()
        keys = [part["k"] for part in layout["parts"]]
        self.assertEqual(keys, ["settingsicon", "misc_night", "misc"])
        settings, dark_misc, light_misc = layout["parts"]
        self.assertEqual(len(settings["names"]), 1)
        self.assertEqual(dark_misc["label"], "Miscellaneous · Dark mode")
        self.assertEqual(light_misc["label"], "Miscellaneous · Light mode")
        self.assertEqual([dark_misc["panel"], light_misc["panel"]], ["dark", "light"])
        self.assertEqual(dark_misc["names"], ["Button primary", "Icon"])
        self.assertEqual(light_misc["names"], ["Button primary", "Icon"])
        with Image.open(self.out / layout["looks"][0]["file"]) as sheet:
            tile = dark_misc["t"]
            # Button primary is index 0 (nine-patch): cropped guide must leave cyan pixels with no black guide border.
            btn_tile = sheet.convert("RGBA").crop((0, dark_misc["y"], tile, dark_misc["y"] + tile))
            solid = [px for px in btn_tile.getdata() if px[3] > 200]
            self.assertTrue(solid)
            self.assertTrue(all(px[1] > 200 and px[2] > 200 for px in solid), "nine-patch black guide border leaked")
            # Light mode button primary is green with no black guide border.
            light_btn = sheet.convert("RGBA").crop((0, light_misc["y"], tile, light_misc["y"] + tile))
            solid_l = [px for px in light_btn.getdata() if px[3] > 200]
            self.assertTrue(solid_l)
            self.assertTrue(all(px[1] > 200 and px[0] < 30 and px[2] < 30 for px in solid_l), "light nine-patch guide leaked")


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

            too_many_samsung = [
                {"pkg": f"com.samsung.a{i}", "group": "samsung", "label": f"App {i}", "glyph": "camera", "family": 0}
                for i in range(51)
            ]
            with self.assertRaises(ValueError):
                rai.compose_pack_poster(pack, too_many_samsung, raw_ok, tmp_path / "overflow.webp")

    def test_page_block_lists_free_pack_first_with_badge(self):
        manifest = {
            "base": "assets/themes/",
            "layouts": [{}],
            "themes": [
                {"id": "heroes", "name": "Avengers", "v": "11111111", "c": {"accent": "#ED1D24"}, "l": 0, "free": True},
                {"id": "galaxy", "name": "Star Wars", "v": "22222222", "c": {"accent": "#FFE81F"}, "l": 0},
            ],
        }
        block = gallery.page_block(manifest)
        self.assertIn('id="b-heroes" data-theme="heroes" aria-selected="true"', block)
        self.assertIn('Avengers<span class="tab-free">Free</span></button>', block)
        self.assertIn('aria-labelledby="b-heroes"', block)
        self.assertNotIn('Star Wars<span class="tab-free">Free</span>', block)
        self.assertLess(block.index('id="b-heroes"'), block.index('id="b-galaxy"'))


if __name__ == "__main__":
    unittest.main()
