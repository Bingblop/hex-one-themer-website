"""Reddit API client wrapper (PRAW) supporting lossless PNG galleries, flairs, and changelog posts."""
from __future__ import annotations

import os
from typing import Any

from renderer import RenderedSlide


def _normalize_flair(text: str) -> str:
    return "".join(ch.lower() for ch in text if ch.isalnum() or ch.isspace()).strip()


def resolve_flair_id(subreddit: Any, flair_name: str, explicit_id: str = "") -> str | None:
    """Finds the subreddit link flair template UUID matching `flair_name`."""
    if explicit_id and explicit_id.strip():
        return explicit_id.strip()
    target = _normalize_flair(flair_name)
    if not target:
        return None
    try:
        templates = list(subreddit.flair.link_templates)
    except Exception:
        return None

    # Exact normalized match first
    for tpl in templates:
        if _normalize_flair(str(tpl.get("text", ""))) == target:
            return str(tpl.get("id"))
    # Substring fallback (handles flairs like "🎨 Theme Share" or "📢 Announcement")
    for tpl in templates:
        if target in _normalize_flair(str(tpl.get("text", ""))):
            return str(tpl.get("id"))
    return None


class RedditPoster:
    def __init__(self, settings: dict[str, Any]) -> None:
        import praw  # Lazy import so offline rendering & unit tests need no PRAW install

        client_id = os.environ.get("REDDIT_CLIENT_ID", "").strip()
        client_secret = os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
        username = os.environ.get("REDDIT_USERNAME", "").strip()
        password = os.environ.get("REDDIT_PASSWORD", "").strip()
        user_agent = os.environ.get("REDDIT_USER_AGENT", "").strip() or (
            f"python:hexnext-reddit-bot:1.0 (by /u/{username or 'HexNextBot'})"
        )

        missing = [
            k
            for k, v in (
                ("REDDIT_CLIENT_ID", client_id),
                ("REDDIT_CLIENT_SECRET", client_secret),
                ("REDDIT_USERNAME", username),
                ("REDDIT_PASSWORD", password),
            )
            if not v
        ]
        if missing:
            raise RuntimeError(
                f"Missing required Reddit credentials in environment: {', '.join(missing)}"
            )

        self.settings = settings
        self.reddit = praw.Reddit(
            client_id=client_id,
            client_secret=client_secret,
            username=username,
            password=password,
            user_agent=user_agent,
        )
        self.subreddit = self.reddit.subreddit(str(settings.get("subreddit") or "HexNext").strip())

    def submit_theme_gallery(
        self,
        *,
        title: str,
        body: str,
        slides: list[RenderedSlide],
    ) -> str:
        """Publishes a multi-image lossless PNG gallery post with Theme Share flair."""
        flairs = self.settings.get("flairs", {})
        flair_name = str(flairs.get("theme_share") or "Theme Share")
        flair_id = resolve_flair_id(self.subreddit, flair_name, str(flairs.get("theme_share_id") or ""))

        images_payload: list[dict[str, str]] = []
        for slide in slides:
            entry: dict[str, str] = {
                "image_path": str(slide.path),
                "caption": slide.caption[:180],
            }
            if slide.outbound_url:
                entry["outbound_url"] = slide.outbound_url
            images_payload.append(entry)

        # Submit gallery via PRAW; attach selftext body if supported, and fall back to a
        # pinned top-level comment if Reddit drops gallery selftext for this client/account.
        submit_kwargs: dict[str, Any] = {
            "title": title[:300],
            "images": images_payload,
        }
        if flair_id:
            submit_kwargs["flair_id"] = flair_id
            submit_kwargs["flair_text"] = flair_name

        submission = None
        try:
            # Reddit's modern gallery API accepts `selftext` / `body` on some PRAW versions.
            submission = self.subreddit.submit_gallery(selftext=body, **submit_kwargs)
        except TypeError:
            submission = self.subreddit.submit_gallery(**submit_kwargs)

        # Verify description visibility: if Reddit created the gallery without selftext,
        # post the full description + links immediately as the top comment (and sticky if mod).
        try:
            submission._fetch()
        except Exception:
            pass
        if not (getattr(submission, "selftext", "") or "").strip():
            comment = submission.reply(body)
            try:
                comment.mod.distinguish(how="yes", sticky=True)
            except Exception:
                pass

        return f"https://www.reddit.com{submission.permalink}"

    def submit_changelog_announcement(self, *, title: str, body: str) -> str:
        """Publishes a Markdown changelog self-post with Announcement flair."""
        flairs = self.settings.get("flairs", {})
        flair_name = str(flairs.get("announcement") or "Announcement")
        flair_id = resolve_flair_id(self.subreddit, flair_name, str(flairs.get("announcement_id") or ""))

        submit_kwargs: dict[str, Any] = {
            "title": title[:300],
            "selftext": body,
        }
        if flair_id:
            submit_kwargs["flair_id"] = flair_id
            submit_kwargs["flair_text"] = flair_name

        submission = self.subreddit.submit(**submit_kwargs)
        return f"https://www.reddit.com{submission.permalink}"
