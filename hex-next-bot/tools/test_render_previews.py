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


class RenderPreviewsTest(unittest.TestCase):
    def test_extracts_all_50_theme_packs(self) -> None:
        packs, _layouts = render_previews.load_site_manifest(REPO_ROOT)
        self.assertEqual(len(packs), 50)
        ids = {p["id"] for p in packs}
        self.assertIn("galaxy", ids)

    def test_strictly_skips_accent_and_signature_icon_atlases(self) -> None:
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

    def test_renders_14_high_res_slides_for_single_pack(self) -> None:
        packs, layouts = render_previews.load_site_manifest(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["l"]]

        # Verify all 4 multicolor icon look tabs exist in exact requested order
        look_keys = [look["k"] for look in layout["looks"]]
        self.assertEqual(
            look_keys,
            ["unique-frameless", "regular-frameless", "unique-framed", "regular-framed"],
        )
        look_labels = [look["label"] for look in layout["looks"]]
        self.assertEqual(
            look_labels,
            [
                "Frameless Icons (Unique)",
                "Frameless Icons (Universal)",
                "Framed Icons (Unique)",
                "Framed Icons (Universal)",
            ],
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
            self.assertEqual(len(entry["slides"]), 14)

            out_dir = Path(tmp) / "galaxy"
            stems = [Path(s["file"]).stem for s in entry["slides"]]
            self.assertEqual(
                stems[9:14],
                [
                    "10-icons-unique-frameless-framed",
                    "11-icons-universal-frameless-framed",
                    "12-qs-glyphs-closeup",
                    "13-statusbar-navbar-4looks",
                    "14-lockscreen-pin-pattern-fingerprint",
                ],
            )
            self.assertIn("Frameless (114) & Framed (114) Unique Icons", entry["slides"][9]["caption"])
            self.assertIn("Frameless (114) & Framed (114) Universal Icons", entry["slides"][10]["caption"])
            for slide in entry["slides"]:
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


if __name__ == "__main__":
    unittest.main()
