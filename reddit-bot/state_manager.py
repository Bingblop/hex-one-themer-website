"""Persistent settings, queue, 50-pack randomizer gate, and delayed changelog queue."""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BOT_DIR = Path(__file__).resolve().parent
REPO_ROOT = BOT_DIR.parent
DEFAULT_SETTINGS_PATH = BOT_DIR / "settings.json"
DEFAULT_STATE_PATH = BOT_DIR / "state.json"
DEFAULT_CHANGELOG_QUEUE_PATH = BOT_DIR / "changelog_queue.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "subreddit": "HexNext",
    "enabled": True,
    "theme_posts_enabled": True,
    "changelog_posts_enabled": True,
    "post_interval_hours": 24,
    "theme_queue": [],
    "changelog_delay_hours": 24,
    "website_url": "https://bingblop.github.io/hexnext-site/",
    "play_store_url": "",
    "play_badge_image_url": "https://bingblop.github.io/hexnext-site/reddit-bot/assets/google-play-badge.png",
    "include_play_badge_slide": True,
    "flairs": {
        "theme_share": "Theme Share",
        "announcement": "Announcement",
        "theme_share_id": "",
        "announcement_id": "",
    },
    "image_format": "PNG",
}

DEFAULT_STATE: dict[str, Any] = {
    "cycle_number": 1,
    "posted_in_cycle": [],
    "last_theme_post_at": None,
    "last_posted_pack": None,
    "posted_changelogs": {},
    "history": [],
}

DEFAULT_CHANGELOG_QUEUE: dict[str, Any] = {
    "pending": [],
}


@dataclass(frozen=True)
class ThemeSelection:
    pack_id: str
    source: str  # "queue" | "random" | "manual"
    gate_reset: bool
    cycle_number: int
    posted_count: int
    total_count: int


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _read_json(path: Path, defaults: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return json.loads(json.dumps(defaults))
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return json.loads(json.dumps(defaults))
    merged = json.loads(json.dumps(defaults))
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_settings(path: Path = DEFAULT_SETTINGS_PATH) -> dict[str, Any]:
    return _read_json(path, DEFAULT_SETTINGS)


def save_settings(settings: dict[str, Any], path: Path = DEFAULT_SETTINGS_PATH) -> None:
    _write_json(path, settings)


def load_state(path: Path = DEFAULT_STATE_PATH) -> dict[str, Any]:
    return _read_json(path, DEFAULT_STATE)


def save_state(state: dict[str, Any], path: Path = DEFAULT_STATE_PATH) -> None:
    _write_json(path, state)


def load_changelog_queue(path: Path = DEFAULT_CHANGELOG_QUEUE_PATH) -> dict[str, Any]:
    return _read_json(path, DEFAULT_CHANGELOG_QUEUE)


def save_changelog_queue(queue_data: dict[str, Any], path: Path = DEFAULT_CHANGELOG_QUEUE_PATH) -> None:
    _write_json(path, queue_data)


def load_themes_catalog(repo_root: Path = REPO_ROOT) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Loads all 50 New theme packs from tools/themes.json enriched with index.html #themes-data."""
    themes_json_path = repo_root / "tools" / "themes.json"
    config = json.loads(themes_json_path.read_text(encoding="utf-8"))
    raw_packs = config.get("order") or config.get("packs") or []

    manifest_by_id: dict[str, dict[str, Any]] = {}
    layouts: list[dict[str, Any]] = []

    index_html = repo_root / "index.html"
    if index_html.is_file():
        html_text = index_html.read_text(encoding="utf-8")
        match = re.search(r'<script type="application/json" id="themes-data">(.*?)</script>', html_text, re.S)
        if match:
            try:
                manifest = json.loads(match.group(1))
                layouts = manifest.get("layouts", [])
                for entry in manifest.get("themes", []):
                    if isinstance(entry, dict) and entry.get("id"):
                        manifest_by_id[entry["id"]] = entry
            except ValueError:
                pass

    packs: list[dict[str, Any]] = []
    for item in raw_packs:
        if isinstance(item, str):
            pack_id = item.strip()
            fallback_name = pack_id.title()
        elif isinstance(item, dict):
            pack_id = str(item["id"]).strip()
            fallback_name = str(item.get("name") or pack_id.title())
        else:
            continue
        if not pack_id:
            continue
        meta = manifest_by_id.get(pack_id, {})
        colors = meta.get("c") or {
            "bg": "#0A0E18",
            "card": "#161E30",
            "ink": "#FFFFFF",
            "accent": "#4FD1FF",
            "second": "#A998FF",
            "page": "#F4F7FC",
            "pageCard": "#E3EAF4",
            "pageInk": "#101522",
            "pageAccent": "#006A8A",
        }
        packs.append(
            {
                "id": pack_id,
                "name": meta.get("name") or fallback_name,
                "colors": colors,
                "layout_index": meta.get("l", 0),
                "version_hash": meta.get("v", ""),
            }
        )
    return packs, layouts


def is_theme_post_due(settings: dict[str, Any], state: dict[str, Any], now: datetime | None = None) -> bool:
    if not settings.get("enabled", True) or not settings.get("theme_posts_enabled", True):
        return False
    interval_hours = float(settings.get("post_interval_hours", 24))
    if interval_hours <= 0:
        return True
    last = parse_iso(state.get("last_theme_post_at"))
    if last is None:
        return True
    now_dt = now or utc_now()
    return (now_dt - last) >= timedelta(hours=interval_hours)


def select_next_pack(
    settings: dict[str, Any],
    state: dict[str, Any],
    catalog_ids: list[str],
    *,
    rng: random.Random | None = None,
    forced_pack_id: str | None = None,
    commit: bool = True,
    now: datetime | None = None,
) -> ThemeSelection:
    """Selects the next theme pack honoring explicit queue order and the 50-pack randomizer gate.

    Rules:
    - If all packs in `catalog_ids` have already been posted in the current cycle (via queue or random),
      the randomizer gate resets (`posted_in_cycle` clears and `cycle_number` increments).
    - If `forced_pack_id` is given, that pack is chosen directly (`source = "manual"`).
    - Otherwise, if `settings["theme_queue"]` has a valid pack ID, the first valid ID is popped in FIFO order.
    - Otherwise, a pack is chosen uniformly at random from the unposted packs remaining in the current cycle
      (avoiding an immediate back-to-back repeat of `last_posted_pack` across a cycle reset when possible).
    - The chosen pack is added to `posted_in_cycle` so neither queued nor randomly posted packs repeat
      randomly until all 50 new theme packs have been posted.
    """
    if not catalog_ids:
        raise ValueError("Theme catalog is empty.")

    valid_set = set(catalog_ids)
    posted = [p for p in state.get("posted_in_cycle", []) if p in valid_set]
    posted_set = set(posted)
    cycle_number = int(state.get("cycle_number", 1))
    last_posted = state.get("last_posted_pack")
    gate_reset = False

    if valid_set.issubset(posted_set):
        posted = []
        posted_set = set()
        cycle_number += 1
        gate_reset = True

    queue = list(settings.get("theme_queue", []))
    chosen: str | None = None
    source = "random"

    if forced_pack_id is not None:
        if forced_pack_id not in valid_set:
            raise ValueError(f"Unknown theme pack id: {forced_pack_id!r}")
        chosen = forced_pack_id
        source = "manual"
        # If the manually posted pack happens to be at the front of the queue, pop it cleanly.
        if queue and queue[0] == chosen:
            queue.pop(0)
    else:
        while queue:
            candidate = str(queue.pop(0)).strip()
            if candidate in valid_set:
                chosen = candidate
                source = "queue"
                break

    if chosen is None:
        remaining = [p for p in catalog_ids if p not in posted_set]
        if not remaining:
            # Defensive fallback (already handled above)
            posted = []
            posted_set = set()
            cycle_number += 1
            gate_reset = True
            remaining = list(catalog_ids)
        pool = remaining
        if gate_reset and last_posted in pool and len(pool) > 1:
            pool = [p for p in pool if p != last_posted]
        picker = rng if rng is not None else random.SystemRandom()
        chosen = picker.choice(pool)
        source = "random"

    if chosen not in posted_set:
        posted.append(chosen)
        posted_set.add(chosen)

    if commit:
        settings["theme_queue"] = queue
        state["cycle_number"] = cycle_number
        state["posted_in_cycle"] = posted
        state["last_posted_pack"] = chosen
        state["last_theme_post_at"] = format_iso(now or utc_now())

    return ThemeSelection(
        pack_id=chosen,
        source=source,
        gate_reset=gate_reset,
        cycle_number=cycle_number,
        posted_count=len(posted),
        total_count=len(catalog_ids),
    )


def enqueue_changelog(
    queue_data: dict[str, Any],
    state: dict[str, Any],
    *,
    version: str,
    version_code: int,
    changes: list[str],
    source_run_url: str = "",
    aab_filename: str = "",
    delay_hours: float = 24.0,
    received_at: datetime | None = None,
    force: bool = False,
) -> tuple[bool, str]:
    """Queues a Play Store AAB release changelog for delayed posting."""
    clean_version = version.strip()
    if not clean_version:
        raise ValueError("Version cannot be empty.")
    clean_changes = [line.strip() for line in changes if isinstance(line, str) and line.strip()]
    if not clean_changes:
        raise ValueError(f"No changelog notes provided for version {clean_version}.")

    posted = state.get("posted_changelogs", {})
    if clean_version in posted and not force:
        return False, f"Version {clean_version} changelog was already posted on Reddit."

    now_dt = received_at or utc_now()
    publish_after = now_dt + timedelta(hours=max(0.0, float(delay_hours)))
    pending = list(queue_data.get("pending", []))

    for item in pending:
        if item.get("version") == clean_version:
            item["version_code"] = int(version_code)
            item["changes"] = clean_changes
            if source_run_url:
                item["source_run_url"] = source_run_url
            if aab_filename:
                item["aab_filename"] = aab_filename
            # Keep original received_at so re-runs don't accidentally reset the user's countdown
            if not item.get("received_at"):
                item["received_at"] = format_iso(now_dt)
            item["publish_after"] = format_iso(
                (parse_iso(item["received_at"]) or now_dt) + timedelta(hours=max(0.0, float(delay_hours)))
            )
            queue_data["pending"] = pending
            return True, f"Updated existing pending changelog for version {clean_version}."

    pending.append(
        {
            "version": clean_version,
            "version_code": int(version_code),
            "changes": clean_changes,
            "source_run_url": source_run_url,
            "aab_filename": aab_filename,
            "received_at": format_iso(now_dt),
            "publish_after": format_iso(publish_after),
        }
    )
    queue_data["pending"] = pending
    return True, f"Queued version {clean_version} changelog (publish after {format_iso(publish_after)})."


def effective_publish_after(entry: dict[str, Any], settings: dict[str, Any]) -> datetime:
    """Computes effective publish timestamp using live `changelog_delay_hours` from settings."""
    received = parse_iso(entry.get("received_at"))
    delay_hours = max(0.0, float(settings.get("changelog_delay_hours", 24)))
    if received is not None:
        return received + timedelta(hours=delay_hours)
    fallback = parse_iso(entry.get("publish_after"))
    return fallback if fallback is not None else utc_now()


def get_due_changelogs(
    queue_data: dict[str, Any],
    state: dict[str, Any],
    settings: dict[str, Any],
    *,
    now: datetime | None = None,
    force: bool = False,
) -> list[dict[str, Any]]:
    if not force and (not settings.get("enabled", True) or not settings.get("changelog_posts_enabled", True)):
        return []
    now_dt = now or utc_now()
    posted = state.get("posted_changelogs", {})
    due: list[dict[str, Any]] = []
    for entry in queue_data.get("pending", []):
        ver = str(entry.get("version", "")).strip()
        if not ver:
            continue
        if ver in posted and not force:
            continue
        if force or now_dt >= effective_publish_after(entry, settings):
            due.append(entry)
    return due


def mark_changelog_posted(
    queue_data: dict[str, Any],
    state: dict[str, Any],
    *,
    version: str,
    submission_url: str,
    posted_at: datetime | None = None,
) -> None:
    ts = format_iso(posted_at or utc_now())
    queue_data["pending"] = [e for e in queue_data.get("pending", []) if e.get("version") != version]
    posted = state.setdefault("posted_changelogs", {})
    posted[version] = {
        "posted_at": ts,
        "url": submission_url,
    }
    history = state.setdefault("history", [])
    history.append({"type": "changelog", "version": version, "posted_at": ts, "url": submission_url})
    if len(history) > 200:
        state["history"] = history[-200:]


def record_theme_history(
    state: dict[str, Any],
    *,
    pack_id: str,
    pack_name: str,
    source: str,
    submission_url: str,
    posted_at: datetime | None = None,
) -> None:
    ts = format_iso(posted_at or utc_now())
    history = state.setdefault("history", [])
    history.append(
        {
            "type": "theme",
            "pack_id": pack_id,
            "pack_name": pack_name,
            "source": source,
            "posted_at": ts,
            "url": submission_url,
        }
    )
    if len(history) > 200:
        state["history"] = history[-200:]
