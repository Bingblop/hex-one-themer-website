# #Hex Next Reddit Bot (`r/HexNext`)

Custom Python script bot (PRAW + Reddit API) that runs automatically via GitHub Actions (or locally) to share high-resolution custom artwork showcases for `#Hex Next` theme packs and delayed Play Store `.aab` changelog announcements on `r/HexNext`.

## What It Does

1. **High-Resolution Phone-Mockup Theme Showcases (`Theme Share` flair)**
   - Posts **one theme pack per post** as a multi-image lossless PNG gallery (`1440×1800` portrait slides).
   - Renders each pack's custom artwork onto sleek flagship Galaxy phone frames over an ambient pack-palette backdrop:
     1. **Hero Lock Screen & Wallpaper** — full wallpaper, themed clock, notification card artwork, and fingerprint art.
     2. **Quick Panel & Notifications** — real full-color Quick Panel glyphs, brightness bar, and Light + Dark notification card banners.
     3. **Settings Dashboard & Switches** — Settings background/header (when present), custom Settings icons, card outlines, and pack toggle switches.
     4. **Phone Dialer & Samsung Keyboard** — dual-phone preview of the dialer keypad/buttons and Light + Dark Samsung Keyboard artwork.
     5. **Tri-Look Icon Synthesis & System Art** — Multicolor, Signature Color, and Accent Tint side-by-side plus My Files, Power Menu, Navigation Bar, App Info, and Lock Screen icons.
     6. **Google Play Badge Slide** *(automatically added once `play_store_url` is set)* — clickable high-resolution Google Play badge linking directly to the Play Store listing.
   - Includes a fact-based technical description calling out the theme pack's name, actual hex palette tokens, real artwork inventory, and `#Hex Next` engineering specs, ending with `#HexNext`, a tappable `[Hex Next Website]` link, and the Google Play Store badge link (once configured).

2. **Ordered Queue + 50-Pack Randomizer Gate**
   - Add pack IDs to `theme_queue` in `reddit-bot/settings.json` to post specific packs next in exact order.
   - When `theme_queue` is empty, the bot picks randomly from the remaining unposted packs out of all 50 New theme packs.
   - Tracks every pack posted (whether queued or random) in `reddit-bot/state.json` and **never repeats a pack randomly until all 50 New theme packs have been posted**, then resets the randomizer gate cleanly for the next cycle.

3. **Delayed Version Changelog Announcements (`Announcement` flair)**
   - When `Hex-Next`'s **Android Universal APK** workflow builds a new Play Store `.aab` release after a version bump, it queues the version's release notes into `reddit-bot/changelog_queue.json`.
   - The bot waits `changelog_delay_hours` (default: **24 hours**) from when the changelog request arrived before posting to `r/HexNext` with the **Announcement** flair. Changing `changelog_delay_hours` in `settings.json` immediately adjusts the countdown for pending announcements.

---

## Quick Setup (Custom Script Bot — PRAW / Reddit API)

### 1. Register a Reddit Script App
1. Sign in to the Reddit account that will post on `r/HexNext` (make it a moderator of `r/HexNext` so flairs and sticky comments always succeed cleanly).
2. Open [https://www.reddit.com/prefs/apps](https://www.reddit.com/prefs/apps) → **create another app...**
3. Select **script**.
   - **name:** `HexNextBot`
   - **redirect uri:** `http://localhost:8080`
4. Copy the **client ID** (short string under `personal use script`) and **secret**.

### 2. Add GitHub Actions Secrets (`Bingblop/hexnext-site`)
Open **Settings → Secrets and variables → Actions** in `Bingblop/hexnext-site` and add:

| Secret | Value |
|---|---|
| `REDDIT_CLIENT_ID` | Your Reddit script app client ID |
| `REDDIT_CLIENT_SECRET` | Your Reddit script app secret |
| `REDDIT_USERNAME` | Reddit bot account username (without `u/`) |
| `REDDIT_PASSWORD` | Reddit bot account password |
| `REDDIT_USER_AGENT` *(optional)* | Custom User-Agent string (defaults to `python:hexnext-reddit-bot:1.0 (by /u/<username>)`) |

Once these secrets are added, the hourly **Reddit Bot (`r/HexNext`)** workflow activates automatically!

---

## Bot Settings (`reddit-bot/settings.json`)

Edit `reddit-bot/settings.json` directly on GitHub (or locally) to control the bot:

```json
{
  "subreddit": "HexNext",
  "enabled": true,
  "theme_posts_enabled": true,
  "changelog_posts_enabled": true,
  "post_interval_hours": 24,
  "theme_queue": [],
  "changelog_delay_hours": 24,
  "website_url": "https://bingblop.github.io/hexnext-site/",
  "play_store_url": "",
  "play_badge_image_url": "https://bingblop.github.io/hexnext-site/reddit-bot/assets/google-play-badge.png",
  "include_play_badge_slide": true,
  "flairs": {
    "theme_share": "Theme Share",
    "announcement": "Announcement",
    "theme_share_id": "",
    "announcement_id": ""
  },
  "image_format": "PNG"
}
```

- **`post_interval_hours`**: Hours between automatic theme pack posts (e.g., `24` for daily, `48` for every 2 days, `12` for twice daily).
- **`theme_queue`**: Ordered list of pack IDs to post next (e.g., `["galaxy", "heroes", "kameha"]`). Leave `[]` for gated random selection across all 50 packs.
- **`play_store_url`**: Paste your Google Play Store listing URL here when live to enable the standard Google Play badge link in post descriptions and the clickable Play Store gallery slide.
- **`changelog_delay_hours`**: Delay in hours after a Play Store `.aab` changelog request arrives before posting (default `24`).
- **`flairs`**: Flair display names (`Theme Share` / `Announcement`) auto-matched against `r/HexNext`'s link flair templates (optional explicit UUID overrides via `theme_share_id` / `announcement_id`).

---

## Local CLI Usage

```bash
pip install -r reddit-bot/requirements.txt

# Check current status, 50-pack cycle progress, queue & pending changelogs
python3 reddit-bot/bot.py status

# Render lossless PNG slides + Markdown locally (no Reddit credentials needed)
python3 reddit-bot/bot.py render-preview --pack galaxy --out /tmp/preview

# Manage the ordered theme queue
python3 reddit-bot/bot.py queue add galaxy heroes kameha
python3 reddit-bot/bot.py queue list
python3 reddit-bot/bot.py queue clear

# Run scheduled check (dry-run or live)
python3 reddit-bot/bot.py run --dry-run
python3 reddit-bot/bot.py run

# Force post a specific pack or due changelog immediately
python3 reddit-bot/bot.py post-theme --pack galaxy --force
python3 reddit-bot/bot.py post-changelog --force
```
