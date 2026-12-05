"""Unit & rendering tests for the #Hex Next Reddit bot."""
from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

BOT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BOT_DIR.parent
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

import bot
from copywriter import build_changelog_post_copy, build_theme_post_copy
from reddit_client import resolve_flair_id
from renderer import CANVAS_H, CANVAS_W, render_theme_gallery
from state_manager import (
    DEFAULT_CHANGELOG_QUEUE,
    DEFAULT_SETTINGS,
    DEFAULT_STATE,
    enqueue_changelog,
    get_due_changelogs,
    is_theme_post_due,
    load_themes_catalog,
    mark_changelog_posted,
    select_next_pack,
)


def _fresh_settings() -> dict:
    return json.loads(json.dumps(DEFAULT_SETTINGS))


def _fresh_state() -> dict:
    return json.loads(json.dumps(DEFAULT_STATE))


def _fresh_queue() -> dict:
    return json.loads(json.dumps(DEFAULT_CHANGELOG_QUEUE))


class RandomizerGateAndQueueTest(unittest.TestCase):
    def setUp(self) -> None:
        self.packs, self.layouts = load_themes_catalog(REPO_ROOT)
        self.catalog_ids = [p["id"] for p in self.packs]

    def test_catalog_has_all_50_new_packs(self) -> None:
        self.assertEqual(len(self.catalog_ids), 50)
        self.assertEqual(len(set(self.catalog_ids)), 50)

    def test_50_pack_randomizer_gate_never_repeats_until_all_50_posted(self) -> None:
        settings = _fresh_settings()
        state = _fresh_state()
        rng = random.Random(42)

        first_cycle: list[str] = []
        for i in range(50):
            sel = select_next_pack(settings, state, self.catalog_ids, rng=rng)
            self.assertEqual(sel.source, "random")
            self.assertFalse(sel.gate_reset)
            self.assertEqual(sel.cycle_number, 1)
            self.assertEqual(sel.posted_count, i + 1)
            first_cycle.append(sel.pack_id)

        # Every single one of the 50 packs appeared exactly once
        self.assertEqual(len(set(first_cycle)), 50)
        self.assertEqual(set(first_cycle), set(self.catalog_ids))

        # 51st pick must reset the gate to cycle 2 and avoid immediate back-to-back repeat
        last_of_cycle_1 = first_cycle[-1]
        sel_51 = select_next_pack(settings, state, self.catalog_ids, rng=rng)
        self.assertTrue(sel_51.gate_reset)
        self.assertEqual(sel_51.cycle_number, 2)
        self.assertEqual(sel_51.posted_count, 1)
        self.assertNotEqual(sel_51.pack_id, last_of_cycle_1)

    def test_queue_posts_in_order_and_counts_toward_50_pack_gate(self) -> None:
        settings = _fresh_settings()
        settings["theme_queue"] = ["kameha", "nonexistent_pack", "galaxy", "titanium"]
        state = _fresh_state()
        rng = random.Random(7)

        expected_queued = ["kameha", "galaxy", "titanium"]
        for expected in expected_queued:
            sel = select_next_pack(settings, state, self.catalog_ids, rng=rng)
            self.assertEqual(sel.source, "queue")
            self.assertEqual(sel.pack_id, expected)
            self.assertFalse(sel.gate_reset)

        self.assertEqual(settings["theme_queue"], [])

        # Remaining 47 random posts must cover the other 47 packs with zero repeats of queued packs
        random_picks: list[str] = []
        for _ in range(47):
            sel = select_next_pack(settings, state, self.catalog_ids, rng=rng)
            self.assertEqual(sel.source, "random")
            self.assertFalse(sel.gate_reset)
            self.assertNotIn(sel.pack_id, expected_queued)
            random_picks.append(sel.pack_id)

        self.assertEqual(len(set(random_picks + expected_queued)), 50)

        # Next pick resets the gate cleanly
        sel_next = select_next_pack(settings, state, self.catalog_ids, rng=rng)
        self.assertTrue(sel_next.gate_reset)
        self.assertEqual(sel_next.cycle_number, 2)

    def test_post_interval_hours_scheduling(self) -> None:
        settings = _fresh_settings()
        settings["post_interval_hours"] = 24
        state = _fresh_state()
        t0 = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

        # Never posted yet -> due immediately
        self.assertTrue(is_theme_post_due(settings, state, now=t0))

        # After posting at t0, not due at +23h59m, due at +24h
        state["last_theme_post_at"] = "2026-12-05T12:00:00Z"
        self.assertFalse(is_theme_post_due(settings, state, now=t0 + timedelta(hours=23, minutes=59)))
        self.assertTrue(is_theme_post_due(settings, state, now=t0 + timedelta(hours=24)))

        # Adjusting frequency to 6h makes it due at +6h
        settings["post_interval_hours"] = 6
        self.assertTrue(is_theme_post_due(settings, state, now=t0 + timedelta(hours=6)))

        # Disabled bot is never due
        settings["enabled"] = False
        self.assertFalse(is_theme_post_due(settings, state, now=t0 + timedelta(hours=48)))


class ChangelogDelayQueueTest(unittest.TestCase):
    def test_24h_default_delay_and_live_delay_override(self) -> None:
        settings = _fresh_settings()
        state = _fresh_state()
        queue_data = _fresh_queue()
        t0 = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)

        changed, _ = enqueue_changelog(
            queue_data,
            state,
            version="3.0.0",
            version_code=30000,
            changes=["New Lock Screen & AOD studio", "Refreshed artwork across all 50 packs"],
            delay_hours=settings["changelog_delay_hours"],
            received_at=t0,
        )
        self.assertTrue(changed)

        # Not due at +23h
        self.assertEqual(get_due_changelogs(queue_data, state, settings, now=t0 + timedelta(hours=23)), [])
        # Due at +24h
        due = get_due_changelogs(queue_data, state, settings, now=t0 + timedelta(hours=24))
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["version"], "3.0.0")

        # Adjusting settings changelog_delay_hours to 48h pushes it back dynamically
        settings["changelog_delay_hours"] = 48
        self.assertEqual(get_due_changelogs(queue_data, state, settings, now=t0 + timedelta(hours=36)), [])
        self.assertEqual(len(get_due_changelogs(queue_data, state, settings, now=t0 + timedelta(hours=48))), 1)

        # Marking posted prevents duplicate posting or re-enqueueing
        mark_changelog_posted(
            queue_data,
            state,
            version="3.0.0",
            submission_url="https://www.reddit.com/r/HexNext/comments/abc123/",
            posted_at=t0 + timedelta(hours=48),
        )
        self.assertEqual(queue_data["pending"], [])
        self.assertIn("3.0.0", state["posted_changelogs"])
        changed_again, _ = enqueue_changelog(
            queue_data,
            state,
            version="3.0.0",
            version_code=30001,
            changes=["Duplicate"],
            received_at=t0 + timedelta(hours=50),
        )
        self.assertFalse(changed_again)


class CopywriterAndFlairTest(unittest.TestCase):
    def test_theme_copy_includes_pack_name_facts_and_footer(self) -> None:
        packs, layouts = load_themes_catalog(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["layout_index"]]

        settings = _fresh_settings()
        title, body = build_theme_post_copy(galaxy, layout, settings, available_pics=["wallpaper.webp", "card.webp"])
        self.assertIn("Galaxy", title)
        self.assertIn("Galaxy", body)
        self.assertIn("#HexNext", body)
        self.assertIn("[Hex Next Website](https://bingblop.github.io/hexnext-site/)", body)
        self.assertNotIn("google-play-badge.png", body)

        # Once Play Store URL is configured in settings, badge image link appears cleanly
        settings["play_store_url"] = "https://play.google.com/store/apps/details?id=com.hexnext.themer"
        _, body_with_play = build_theme_post_copy(galaxy, layout, settings)
        self.assertIn("google-play-badge.png", body_with_play)
        self.assertIn(settings["play_store_url"], body_with_play)

    def test_changelog_copy_and_flair_matching(self) -> None:
        settings = _fresh_settings()
        settings["play_store_url"] = "https://play.google.com/store/apps/details?id=com.hexnext.themer"
        entry = {"version": "3.0.0", "version_code": 30000, "changes": ["Feature A", "Feature B"]}
        title, body = build_changelog_post_copy(entry, settings)
        self.assertIn("3.0.0", title)
        self.assertIn("- Feature A", body)
        self.assertIn("#HexNext", body)
        self.assertIn("[Hex Next Website](https://bingblop.github.io/hexnext-site/)", body)
        self.assertIn("google-play-badge.png", body)

        class FakeSub:
            class flair:
                link_templates = [
                    {"id": "uuid-theme", "text": "🎨 Theme Share"},
                    {"id": "uuid-ann", "text": "Announcement"},
                ]

        self.assertEqual(resolve_flair_id(FakeSub(), "Theme Share"), "uuid-theme")
        self.assertEqual(resolve_flair_id(FakeSub(), "Announcement"), "uuid-ann")
        self.assertEqual(resolve_flair_id(FakeSub(), "Announcement", explicit_id="override-id"), "override-id")


class RendererEndToEndTest(unittest.TestCase):
    def test_render_lossless_png_gallery_with_and_without_play_url(self) -> None:
        packs, layouts = load_themes_catalog(REPO_ROOT)
        galaxy = next(p for p in packs if p["id"] == "galaxy")
        layout = layouts[galaxy["layout_index"]]

        with tempfile.TemporaryDirectory() as td:
            out_a = Path(td) / "no-play"
            settings = _fresh_settings()
            slides_a, _ = render_theme_gallery(galaxy, layout, repo_root=REPO_ROOT, out_dir=out_a, settings=settings)
            self.assertEqual(len(slides_a), 5)
            for s in slides_a:
                self.assertTrue(s.path.is_file())
                with Image.open(s.path) as im:
                    self.assertEqual(im.format, "PNG")
                    self.assertEqual(im.size, (CANVAS_W, CANVAS_H))

            out_b = Path(td) / "with-play"
            settings["play_store_url"] = "https://play.google.com/store/apps/details?id=com.hexnext.themer"
            slides_b, _ = render_theme_gallery(galaxy, layout, repo_root=REPO_ROOT, out_dir=out_b, settings=settings)
            self.assertEqual(len(slides_b), 6)
            self.assertEqual(slides_b[-1].outbound_url, settings["play_store_url"])
            self.assertTrue(slides_b[-1].path.is_file())

    def test_cli_dry_run_render_preview(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "cli-out"
            rc = bot.main(["render-preview", "--pack", "heroes", "--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue((out / "heroes-01-hero.png").is_file())
            self.assertTrue((out / "heroes-post.md").is_file())


if __name__ == "__main__":
    unittest.main()
