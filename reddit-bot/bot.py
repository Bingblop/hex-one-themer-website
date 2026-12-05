#!/usr/bin/env python3
"""CLI entrypoint for the #Hex Next r/HexNext Reddit Bot.

Usage:
    python3 reddit-bot/bot.py run [--dry-run] [--out <dir>] [--packs <dir>]
    python3 reddit-bot/bot.py post-theme [--pack <id>] [--force] [--dry-run] [--out <dir>] [--packs <dir>]
    python3 reddit-bot/bot.py post-changelog [--force] [--dry-run]
    python3 reddit-bot/bot.py queue list | add <pack_id...> | remove <pack_id> | clear
    python3 reddit-bot/bot.py enqueue-changelog --version <ver> --version-code <code> --notes-json <file> [--run-url <url>] [--aab <name>]
    python3 reddit-bot/bot.py render-preview --pack <id> --out <dir> [--packs <dir>]
    python3 reddit-bot/bot.py status
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

BOT_DIR = Path(__file__).resolve().parent
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

from copywriter import build_changelog_post_copy, build_theme_post_copy
from reddit_client import RedditPoster
from renderer import render_theme_gallery
from state_manager import (
    DEFAULT_CHANGELOG_QUEUE_PATH,
    DEFAULT_SETTINGS_PATH,
    DEFAULT_STATE_PATH,
    REPO_ROOT,
    effective_publish_after,
    enqueue_changelog,
    format_iso,
    get_due_changelogs,
    is_theme_post_due,
    load_changelog_queue,
    load_settings,
    load_state,
    load_themes_catalog,
    mark_changelog_posted,
    record_theme_history,
    save_changelog_queue,
    save_settings,
    save_state,
    select_next_pack,
    utc_now,
)


def _post_due_changelogs(
    *,
    settings: dict[str, Any],
    state: dict[str, Any],
    queue_data: dict[str, Any],
    dry_run: bool,
    force: bool,
    poster: RedditPoster | None,
) -> int:
    due = get_due_changelogs(queue_data, state, settings, force=force)
    if not due:
        print("No changelog announcements due right now.")
        return 0

    posted_count = 0
    for entry in due:
        version = entry["version"]
        title, body = build_changelog_post_copy(entry, settings)
        flair = settings.get("flairs", {}).get("announcement", "Announcement")
        if dry_run:
            print(f"[DRY-RUN] Changelog Announcement ({flair}): {title}\n{body}\n")
            posted_count += 1
            continue

        assert poster is not None
        url = poster.submit_changelog_announcement(title=title, body=body)
        mark_changelog_posted(queue_data, state, version=version, submission_url=url)
        print(f"Posted changelog announcement for v{version} ({flair}): {url}")
        posted_count += 1
    return posted_count


def _post_one_theme(
    *,
    settings: dict[str, Any],
    state: dict[str, Any],
    packs: list[dict[str, Any]],
    layouts: list[dict[str, Any]],
    repo_root: Path,
    forced_pack: str | None,
    force_schedule: bool,
    dry_run: bool,
    out_dir: Path | None,
    packs_zip_dir: Path | None,
    poster: RedditPoster | None,
) -> bool:
    if not force_schedule and not forced_pack and not is_theme_post_due(settings, state):
        print("Theme pack post is not due yet based on post_interval_hours.")
        return False

    catalog_ids = [p["id"] for p in packs]
    packs_by_id = {p["id"]: p for p in packs}
    selection = select_next_pack(
        settings,
        state,
        catalog_ids,
        forced_pack_id=forced_pack,
        commit=not dry_run,
    )
    pack = packs_by_id[selection.pack_id]
    layout = layouts[pack["layout_index"]] if layouts and pack["layout_index"] < len(layouts) else (layouts[0] if layouts else None)

    temp_ctx = None
    if out_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="hexnext-reddit-")
        render_dir = Path(temp_ctx.name)
    else:
        render_dir = out_dir
        render_dir.mkdir(parents=True, exist_ok=True)

    try:
        slides, available_pics = render_theme_gallery(
            pack,
            layout,
            repo_root=repo_root,
            out_dir=render_dir,
            settings=settings,
            packs_zip_dir=packs_zip_dir,
        )
        title, body = build_theme_post_copy(pack, layout, settings, available_pics=available_pics)
        flair = settings.get("flairs", {}).get("theme_share", "Theme Share")

        if dry_run:
            (render_dir / f"{pack['id']}-post.md").write_text(f"# {title}\n\nFlair: {flair}\n\n{body}\n", encoding="utf-8")
            print(
                f"[DRY-RUN] Theme Share ({flair}) | pack={pack['id']} ({pack['name']}) "
                f"source={selection.source} cycle={selection.cycle_number} "
                f"progress={selection.posted_count}/{selection.total_count} gate_reset={selection.gate_reset}"
            )
            for s in slides:
                print(f"  - {s.path} ({s.caption}){' -> ' + s.outbound_url if s.outbound_url else ''}")
            return True

        assert poster is not None
        url = poster.submit_theme_gallery(title=title, body=body, slides=slides)
        record_theme_history(state, pack_id=pack["id"], pack_name=pack["name"], source=selection.source, submission_url=url)
        print(
            f"Posted {pack['name']} ({pack['id']}) via {selection.source} "
            f"[cycle {selection.cycle_number}: {selection.posted_count}/{selection.total_count}] -> {url}"
        )
        return True
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def cmd_status(settings: dict[str, Any], state: dict[str, Any], queue_data: dict[str, Any], packs: list[dict[str, Any]]) -> None:
    now = utc_now()
    posted_in_cycle = state.get("posted_in_cycle", [])
    print(f"Subreddit:         r/{settings.get('subreddit', 'HexNext')}")
    print(f"Enabled:           {settings.get('enabled')} (theme={settings.get('theme_posts_enabled')}, changelog={settings.get('changelog_posts_enabled')})")
    print(f"Post frequency:    every {settings.get('post_interval_hours')}h")
    print(f"Theme post due:    {is_theme_post_due(settings, state, now)}")
    print(f"Last theme post:   {state.get('last_theme_post_at') or 'never'} ({state.get('last_posted_pack') or '-'})")
    print(f"Randomizer cycle:  #{state.get('cycle_number', 1)} ({len(posted_in_cycle)} / {len(packs)} packs posted)")
    print(f"Queued themes:     {settings.get('theme_queue') or '[] (random mode)'}")
    print(f"Play Store URL:    {settings.get('play_store_url') or '(not set yet)'}")
    print(f"Changelog delay:   {settings.get('changelog_delay_hours')}h")
    pending = queue_data.get("pending", [])
    print(f"Pending changelogs: {len(pending)}")
    for item in pending:
        due_at = effective_publish_after(item, settings)
        print(f"  - v{item.get('version')} (code {item.get('version_code')}): received {item.get('received_at')}, due {format_iso(due_at)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="#Hex Next r/HexNext Reddit Bot")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS_PATH)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE_PATH)
    parser.add_argument("--changelog-queue", type=Path, default=DEFAULT_CHANGELOG_QUEUE_PATH)

    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Scheduled run: post due changelogs and due theme pack")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--out", type=Path, default=None)
    p_run.add_argument("--packs", type=Path, default=None, help="Optional directory containing raw <id>.zip pack files")

    p_theme = sub.add_parser("post-theme", help="Post a single theme pack showcase")
    p_theme.add_argument("--pack", default=None, help="Specific pack ID to post")
    p_theme.add_argument("--force", action="store_true", help="Ignore post_interval_hours timer")
    p_theme.add_argument("--dry-run", action="store_true")
    p_theme.add_argument("--out", type=Path, default=None)
    p_theme.add_argument("--packs", type=Path, default=None)

    p_cl = sub.add_parser("post-changelog", help="Post any due changelog announcements")
    p_cl.add_argument("--force", action="store_true", help="Ignore changelog_delay_hours countdown")
    p_cl.add_argument("--dry-run", action="store_true")

    p_q = sub.add_parser("queue", help="Inspect or modify the upcoming theme pack queue")
    q_sub = p_q.add_subparsers(dest="queue_action", required=True)
    q_sub.add_parser("list")
    q_add = q_sub.add_parser("add")
    q_add.add_argument("packs", nargs="+")
    q_rm = q_sub.add_parser("remove")
    q_rm.add_argument("pack")
    q_sub.add_parser("clear")

    p_enq = sub.add_parser("enqueue-changelog", help="Queue a version changelog for delayed announcement")
    p_enq.add_argument("--version", required=True)
    p_enq.add_argument("--version-code", type=int, required=True)
    p_enq.add_argument("--notes-json", type=Path, required=True, help="JSON file containing a list of changelog strings")
    p_enq.add_argument("--run-url", default="")
    p_enq.add_argument("--aab", default="")
    p_enq.add_argument("--force", action="store_true")

    p_prev = sub.add_parser("render-preview", help="Render lossless PNG preview slides & post markdown locally")
    p_prev.add_argument("--pack", required=True)
    p_prev.add_argument("--out", type=Path, required=True)
    p_prev.add_argument("--packs", type=Path, default=None)

    sub.add_parser("status", help="Show bot settings, cycle progress, queue, and pending changelogs")

    args = parser.parse_args(argv)
    settings = load_settings(args.settings)
    state = load_state(args.state)
    queue_data = load_changelog_queue(args.changelog_queue)
    packs, layouts = load_themes_catalog(args.repo_root)
    valid_ids = {p["id"] for p in packs}

    if args.command == "status":
        cmd_status(settings, state, queue_data, packs)
        return 0

    if args.command == "queue":
        q = list(settings.get("theme_queue", []))
        if args.queue_action == "list":
            print(json.dumps(q, indent=2))
            return 0
        if args.queue_action == "clear":
            settings["theme_queue"] = []
            save_settings(settings, args.settings)
            print("Cleared theme_queue.")
            return 0
        if args.queue_action == "remove":
            settings["theme_queue"] = [p for p in q if p != args.pack]
            save_settings(settings, args.settings)
            print(f"Removed {args.pack} from theme_queue. Remaining: {settings['theme_queue']}")
            return 0
        if args.queue_action == "add":
            for pid in args.packs:
                if pid not in valid_ids:
                    print(f"Unknown pack ID: {pid!r}", file=sys.stderr)
                    return 2
                q.append(pid)
            settings["theme_queue"] = q
            save_settings(settings, args.settings)
            print(f"Updated theme_queue: {q}")
            return 0

    if args.command == "enqueue-changelog":
        notes = json.loads(args.notes_json.read_text(encoding="utf-8"))
        if not isinstance(notes, list):
            print("notes-json must be a JSON array of strings.", file=sys.stderr)
            return 2
        changed, msg = enqueue_changelog(
            queue_data,
            state,
            version=args.version,
            version_code=args.version_code,
            changes=notes,
            source_run_url=args.run_url,
            aab_filename=args.aab,
            delay_hours=float(settings.get("changelog_delay_hours", 24)),
            force=args.force,
        )
        print(msg)
        if changed:
            save_changelog_queue(queue_data, args.changelog_queue)
        return 0

    if args.command == "render-preview":
        _post_one_theme(
            settings=settings,
            state=state,
            packs=packs,
            layouts=layouts,
            repo_root=args.repo_root,
            forced_pack=args.pack,
            force_schedule=True,
            dry_run=True,
            out_dir=args.out,
            packs_zip_dir=args.packs,
            poster=None,
        )
        return 0

    dry_run = bool(getattr(args, "dry_run", False))
    poster = None if dry_run else RedditPoster(settings)

    if args.command == "post-changelog":
        count = _post_due_changelogs(
            settings=settings,
            state=state,
            queue_data=queue_data,
            dry_run=dry_run,
            force=args.force,
            poster=poster,
        )
        if count and not dry_run:
            save_changelog_queue(queue_data, args.changelog_queue)
            save_state(state, args.state)
        return 0

    if args.command == "post-theme":
        posted = _post_one_theme(
            settings=settings,
            state=state,
            packs=packs,
            layouts=layouts,
            repo_root=args.repo_root,
            forced_pack=args.pack,
            force_schedule=args.force,
            dry_run=dry_run,
            out_dir=args.out,
            packs_zip_dir=args.packs,
            poster=poster,
        )
        if posted and not dry_run:
            save_settings(settings, args.settings)
            save_state(state, args.state)
        return 0

    if args.command == "run":
        cl_count = _post_due_changelogs(
            settings=settings,
            state=state,
            queue_data=queue_data,
            dry_run=dry_run,
            force=False,
            poster=poster,
        )
        theme_posted = _post_one_theme(
            settings=settings,
            state=state,
            packs=packs,
            layouts=layouts,
            repo_root=args.repo_root,
            forced_pack=None,
            force_schedule=False,
            dry_run=dry_run,
            out_dir=args.out,
            packs_zip_dir=args.packs,
            poster=poster,
        )
        if (cl_count or theme_posted) and not dry_run:
            save_settings(settings, args.settings)
            save_state(state, args.state)
            save_changelog_queue(queue_data, args.changelog_queue)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
