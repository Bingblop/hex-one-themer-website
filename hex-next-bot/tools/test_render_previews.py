"""Unit tests for hex-next-bot/tools/render_previews.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import render_previews  # noqa: E402


EXPECTED_SLIDE_STEMS = [
    "01-wallpaper",
    "02-icons-frameless-unique",
    "03-icons-frameless-universal",
    "04-icons-framed-unique",
    "05-icons-framed-universal",
    "06-dark-keyboard-notif-header",
    "07-light-keyboard-notif-header",
    "08-settings-background-split",
    "09-qs-tiles-3d",
    "10-qs-tiles-flat",
    "11-lockscreen-art",
    "12-lockscreen-pin-pattern",
    "13-controls-switches-checkboxes-scrubbers",
    "14-status-bar-multicolor",
    "15-more-custom-art",
    "16-app-icons",
]


class RenderPreviewsTest(unittest.TestCase):
    def test_dialer_uses_key_art_behind_each_digit(self) -> None:
        canvas = Image.new("RGBA", (300, 400), "white")
        render_previews._draw_keypad_with_digits(
            canvas, None, (0, 0, 300, 400), light=True, fallback_bg=(255, 255, 255),
            key_art=Image.new("RGBA", (100, 100), "red"),
        )
        for y in range(4):
            for x in range(3):
                self.assertEqual(canvas.getpixel((39 + x * 88, 48 + y * 85)), (255, 0, 0, 255))

    def test_extracts_all_55_theme_packs(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
        self.assertEqual(len(packs), 55)
        ids = {p["id"] for p in packs}
        self.assertEqual(len(ids), len(packs))
        self.assertEqual([p["id"] for p in packs[-2:]], ["dc", "hogwart"])
        self.assertTrue({"galaxy", "parasite", "aosp", "picasso", "dc", "hogwart"}.issubset(ids))

    def test_all_55_packs_have_short_jargon_free_descriptions(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
        forbidden = (
            "frro",
            "material 3",
            "rule-table",
            "seekbar",
            "token",
            "overlay",
            "gemini",
            "ai-generated",
            "ai created",
            "artificial intelligence",
            "engineered",
            "crafted with",
            "built with",
            "drawn with",
        )
        for pack in packs:
            pid = pack["id"]
            desc = render_previews.PACK_DESCRIPTIONS.get(pid, "").strip()
            self.assertTrue(desc, f"Missing PACK_DESCRIPTIONS entry for {pid}")
            self.assertLessEqual(len(desc), 240, f"Description too long for {pid}: {len(desc)}")
            low = desc.lower()
            for bad in forbidden:
                self.assertNotIn(bad, low, f"Forbidden term {bad!r} in description for {pid}")
            self.assertIsNone(
                render_previews.re.search(r"\bai\b", low),
                f"Description for {pid} must not mention AI",
            )

    def test_uses_website_style_with_no_phone_frames_and_skips_monochrome_looks(self) -> None:
        source = (TOOLS_DIR / "render_previews.py").read_text(encoding="utf-8")
        for atlas_name in (
            "look-uniqueframeless.webp",
            "look-uniqueframed.webp",
            "look-regularframeless.webp",
            "look-regularframed.webp",
        ):
            self.assertIn(atlas_name, source)
        self.assertNotIn("look-accent.webp", source)
        self.assertNotIn("look-signature.webp", source)
        self.assertNotIn("def _draw_phone", source)

    def test_renders_16_website_style_slides_including_flat_qs_and_app_icons(self) -> None:
        packs, layouts = render_previews.load_site_manifest(REPO_ROOT)
        for pack_id in ("galaxy", "parasite", "aosp", "picasso", "dc", "hogwart"):
            pack = next(p for p in packs if p["id"] == pack_id)
            layout = layouts[pack["l"]]
            self.assertIn("flatQs", layout, f"{pack_id} layout missing flatQs")
            self.assertIn("appIcons", layout, f"{pack_id} layout missing appIcons")
            self.assertTrue(pack["colors"].get("qsTile"), f"{pack_id} missing qsTile color")

            # Verify all 4 multicolor icon look tabs exist in exact website order
            look_keys = [look["k"] for look in layout["looks"]]
            self.assertEqual(
                look_keys,
                ["regular-frameless", "unique-frameless", "regular-framed", "unique-framed"],
            )

            # Verify source sprite sheets preserve real alpha transparency (no opaque tile squares)
            pack_dir = REPO_ROOT / "assets" / "themes" / pack_id
            self.assertTrue((pack_dir / "app-icons.webp").is_file(), f"Missing {pack_id}/app-icons.webp")
            for asset_name in (
                "look-uniqueframeless.webp",
                "look-uniqueframed.webp",
                "look-regularframeless.webp",
                "look-regularframed.webp",
                "parts.webp",
                "status-bar.webp",
                "flat-qs.webp",
            ):
                with Image.open(pack_dir / asset_name) as asset:
                    a_min, a_max = asset.convert("RGBA").getchannel("A").getextrema()
                    self.assertEqual(a_min, 0, f"{pack_id}/{asset_name} should preserve transparent alpha")
                    self.assertEqual(a_max, 255)

        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["l"]]
        with tempfile.TemporaryDirectory() as tmp:
            entry = render_previews.render_single_pack((galaxy, layout, str(REPO_ROOT), tmp))
            self.assertEqual(entry["id"], "galaxy")
            self.assertEqual(entry["name"], "Star Wars")
            self.assertTrue(entry.get("description"), "Expected pack visual description")
            self.assertTrue(entry.get("artVersion"), "Expected non-empty pack artVersion")
            self.assertEqual(len(entry["slides"]), 16)

            out_dir = Path(tmp) / "galaxy"
            stems = [Path(s["file"]).stem for s in entry["slides"]]
            self.assertEqual(stems, EXPECTED_SLIDE_STEMS)

            # Slide 1 is the Wallpaper cover; Slides 2-5 cover all 4 multicolor icon types;
            # Slide 10 is Flat QS; Slide 16 (last) is all 103 Application Icons.
            self.assertIn("Wallpaper (Cover)", entry["slides"][0]["caption"])
            self.assertIn("Frameless Icons (Unique)", entry["slides"][1]["caption"])
            self.assertIn("All 31 Settings Dashboard Icons", entry["slides"][1]["caption"])
            self.assertIn("Frameless Icons (Universal / Generic)", entry["slides"][2]["caption"])
            self.assertIn("Framed Icons (Unique)", entry["slides"][3]["caption"])
            self.assertIn("Framed Icons (Universal / Generic)", entry["slides"][4]["caption"])
            self.assertIn("Flat Quick Panel Icons", entry["slides"][9]["caption"])
            self.assertIn("All 103 Custom Application Icons", entry["slides"][15]["caption"])

            for slide in entry["slides"]:
                self.assertRegex(slide.get("hash", ""), r"^[0-9a-f]{8}$")
                slide_path = out_dir / slide["file"]
                self.assertTrue(slide_path.is_file(), f"Missing {slide_path}")
                with Image.open(slide_path) as im:
                    self.assertEqual(im.size, (render_previews.CANVAS_W, render_previews.CANVAS_H))

            part_keys = {p["key"] for p in entry["partCounts"]}
            self.assertTrue({"settingsicon", "myfilesicon", "qsglyph", "flatqs", "appicons"}.issubset(part_keys))

    def test_play_badge_and_app_icon_assets_valid(self) -> None:
        assets_dir = TOOLS_DIR.parent / "assets"
        icon_path = assets_dir / "app-icon.png"
        badge_path = assets_dir / "google-play-badge.png"
        self.assertTrue(icon_path.is_file())
        self.assertTrue(badge_path.is_file())
        self.assertLessEqual(icon_path.stat().st_size, 500 * 1024)
        with Image.open(icon_path) as icon:
            self.assertEqual(icon.size, (1024, 1024))
        with Image.open(badge_path) as badge:
            self.assertGreaterEqual(badge.width, 640)
            self.assertGreater(badge.width, badge.height)

    def test_loaded_font_renders_unicode_symbols_without_tofu(self) -> None:
        from PIL import ImageDraw

        font = render_previews._load_font(22, bold=True)
        canvas = Image.new("RGBA", (200, 80), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        notdef = draw.textbbox((0, 0), "\ufffd", font=font)
        arrow = draw.textbbox((0, 0), "\u2192", font=font)
        times = draw.textbbox((0, 0), "\u00d7", font=font)
        self.assertNotEqual(arrow, notdef, "Right arrow glyph should not collapse to .notdef tofu")
        self.assertNotEqual(times, notdef, "Multiplication sign should not collapse to .notdef tofu")

    def test_readable_accent_maintains_legible_contrast_across_all_55_packs(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
        self.assertEqual(len(packs), 55)
        for pack in packs:
            c = pack["colors"]
            page = render_previews._hex_to_rgb(c["page"])
            page_card = render_previews._hex_to_rgb(c["pageCard"])
            page_ink = render_previews._hex_to_rgb(c["pageInk"])
            page_acc = render_previews._hex_to_rgb(c["pageAccent"])
            card = render_previews._hex_to_rgb(c["card"])
            ink = render_previews._hex_to_rgb(c["ink"])
            second = render_previews._hex_to_rgb(c["second"])

            for label, fg, bg, fb in (
                ("pageAccent on page", page_acc, page, page_ink),
                ("pageAccent on pageCard", page_acc, page_card, page_ink),
                ("second on card", second, card, ink),
            ):
                safe = render_previews._readable_accent(fg, bg, fb, min_ratio=3.6)
                ratio = render_previews._contrast_ratio(safe, bg)
                self.assertGreaterEqual(
                    ratio,
                    3.6,
                    f"{pack['id']} {label} contrast {ratio:.2f} < 3.6",
                )

    def test_missing_app_icons_emits_15_slides_cleanly(self) -> None:
        import shutil

        packs, layouts = render_previews.load_site_manifest(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["l"]]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_root = tmp_path / "site"
            pack_dst = fake_root / "assets" / "themes" / "galaxy"
            shutil.copytree(REPO_ROOT / "assets" / "themes" / "galaxy", pack_dst)
            (pack_dst / "app-icons.webp").unlink()
            out_dir = tmp_path / "out"

            entry = render_previews.render_single_pack((galaxy, layout, str(fake_root), str(out_dir)))
            self.assertEqual(len(entry["slides"]), 15)
            stems = [Path(s["file"]).stem for s in entry["slides"]]
            self.assertNotIn("16-app-icons", stems)
            self.assertEqual(stems[-1], "15-more-custom-art")
            part_keys = {p["key"] for p in entry["partCounts"]}
            self.assertNotIn("appicons", part_keys)

    def test_slide_16_is_deterministic(self) -> None:
        packs, layouts = render_previews.load_site_manifest(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["l"]]
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            e1 = render_previews.render_single_pack((galaxy, layout, str(REPO_ROOT), tmp1))
            e2 = render_previews.render_single_pack((galaxy, layout, str(REPO_ROOT), tmp2))
            self.assertEqual(e1["slides"][15]["hash"], e2["slides"][15]["hash"])
            self.assertEqual(
                (Path(tmp1) / "galaxy" / "16-app-icons.png").read_bytes(),
                (Path(tmp2) / "galaxy" / "16-app-icons.png").read_bytes(),
            )


if __name__ == "__main__":
    unittest.main()
