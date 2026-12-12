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
    "10-lockscreen-art",
    "11-lockscreen-pin-pattern",
    "12-controls-switches-checkboxes-scrubbers",
    "13-status-bar-multicolor",
    "14-more-custom-art",
]


class RenderPreviewsTest(unittest.TestCase):
    def test_extracts_all_50_theme_packs(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
        self.assertEqual(len(packs), 50)
        ids = {p["id"] for p in packs}
        self.assertIn("galaxy", ids)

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

    def test_renders_14_website_style_slides_for_single_pack(self) -> None:
        packs, layouts = render_previews.load_site_manifest(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["l"]]

        # Verify all 4 multicolor icon look tabs exist in exact website order
        look_keys = [look["k"] for look in layout["looks"]]
        self.assertEqual(
            look_keys,
            ["unique-frameless", "regular-frameless", "unique-framed", "regular-framed"],
        )

        # Verify source sprite sheets preserve real alpha transparency (no opaque tile squares)
        pack_dir = REPO_ROOT / "assets" / "themes" / "galaxy"
        for asset_name in (
            "look-uniqueframeless.webp",
            "look-uniqueframed.webp",
            "look-regularframeless.webp",
            "look-regularframed.webp",
            "parts.webp",
            "status-bar.webp",
        ):
            with Image.open(pack_dir / asset_name) as asset:
                a_min, a_max = asset.convert("RGBA").getchannel("A").getextrema()
                self.assertEqual(a_min, 0, f"{asset_name} should preserve transparent alpha")
                self.assertEqual(a_max, 255)

        with tempfile.TemporaryDirectory() as tmp:
            entry = render_previews.render_single_pack((galaxy, layout, str(REPO_ROOT), tmp))
            self.assertEqual(entry["id"], "galaxy")
            self.assertEqual(entry["name"], "Galaxy")
            self.assertTrue(entry.get("artVersion"), "Expected non-empty pack artVersion")
            self.assertEqual(len(entry["slides"]), 14)

            out_dir = Path(tmp) / "galaxy"
            stems = [Path(s["file"]).stem for s in entry["slides"]]
            self.assertEqual(stems, EXPECTED_SLIDE_STEMS)

            # Slide 1 is the Wallpaper cover; Slides 2-5 cover all 4 multicolor icon types with all 31 dashboard icons
            self.assertIn("Wallpaper (Cover)", entry["slides"][0]["caption"])
            self.assertIn("Frameless Icons (Unique)", entry["slides"][1]["caption"])
            self.assertIn("All 31 Settings Dashboard Icons", entry["slides"][1]["caption"])
            self.assertIn("Frameless Icons (Universal / Generic)", entry["slides"][2]["caption"])
            self.assertIn("Framed Icons (Unique)", entry["slides"][3]["caption"])
            self.assertIn("Framed Icons (Universal / Generic)", entry["slides"][4]["caption"])

            for slide in entry["slides"]:
                self.assertRegex(slide.get("hash", ""), r"^[0-9a-f]{8}$")
                slide_path = out_dir / slide["file"]
                self.assertTrue(slide_path.is_file(), f"Missing {slide_path}")
                with Image.open(slide_path) as im:
                    self.assertEqual(im.size, (render_previews.CANVAS_W, render_previews.CANVAS_H))

            part_keys = {p["key"] for p in entry["partCounts"]}
            self.assertTrue({"settingsicon", "myfilesicon", "qsglyph"}.issubset(part_keys))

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

    def test_readable_accent_maintains_legible_contrast_across_all_50_packs(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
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


if __name__ == "__main__":
    unittest.main()
