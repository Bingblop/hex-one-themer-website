# Hex Next Reddit Bot (`hex-next-bot`)

Official Reddit Devvit Web bot for the **#Hex Next** subreddit.

## Features

- **Automated Multicolor Theme Pack Showcases (`Theme Share` flair)**:
  - Publishes one theme pack per post on your configured schedule.
  - Embeds up to **20 high-resolution images per post** (19 crisp 1080×1350 phone-mockup previews covering wallpaper, lock screen, fingerprint art, Quick Panel, notification cards, dark/light Settings, Settings backgrounds & headers, Samsung Keyboard, Phone Dialer, controls, and **all multicolor icon sets** — skipping accent and signature color icon sets — plus the standard Google Play Store badge when configured).
  - Highlights the theme pack name along with factual `#Hex Next` architecture details and exact color palette tokens.
- **50-Pack Non-Repeating Randomizer Gate + Ordered Queue**:
  - Queue upcoming theme packs in exact order from **Mod Tools → Installed Apps → hex-next-bot** or via the moderator menu action **Hex Next Bot: Queue Theme Packs**.
  - When the queue is empty, packs are chosen randomly without repeating any pack until all 50 new theme packs have been shared (queued or random), then the gate automatically resets.
- **Delayed Play Store Changelog Announcements (`Announcement` flair)**:
  - Watches `hex-next-bot/changelog_queue.json`, populated automatically by `Hex-Next`'s `Android Universal APK` workflow whenever a new Play Store `.aab` version is built.
  - Automatically fetches the latest **Vector Module** version from `downloads/module.json` and includes it in every changelog announcement post with `(Updated)` or `(Unchanged)` indicated in parentheses.
  - Waits the configured **Changelog Post Delay** (default: **24 hours**, adjustable live in Mod Tools) before publishing with `Announcement` flair.
- **Native Live Settings Panel (Mod Tools → Installed Apps → hex-next-bot)**:
  - Separate **ON/OFF** switch for automatic theme pack posting.
  - Separate **ON/OFF** switch for automatic changelog posting.
  - Configurable theme post frequency (hours) and changelog delay (hours).
  - Ordered theme pack queue input box.
  - **Google Play Store Link** input box (adds the clickable Play Store link and standard Google Play Store badge image at the bottom of every post alongside `#HexNext` and `Hex Next Website`).

## One-Time Setup & Deployment (GitHub Option A)

1. Generate your Devvit CLI token locally once:
   ```bash
   npx devvit login
   cat ~/.devvit/token
   ```
2. Add that token to **`Bingblop/hexnext-site` → Settings → Secrets and variables → Actions** as **`DEVVIT_TOKEN`**.
3. Pushing changes under `hex-next-bot/` to `main` automatically builds and uploads the bot via `.github/workflows/deploy-devvit-bot.yml`.
4. To upload or playtest manually from a terminal:
   ```bash
   cd hex-next-bot
   npm ci
   npm run build
   npx devvit upload
   ```
5. Open your subreddit's **Mod Tools → Installed Apps → hex-next-bot** to configure your live settings and paste your Google Play Store link whenever ready.

## Preview Rendering Pipeline

GitHub Pages runs `python3 hex-next-bot/tools/render_previews.py --out hex-next-bot/previews` during `.github/workflows/pages.yml` deployment, publishing all 50 packs' 19 high-resolution multicolor slides and `catalog.json` without bloating git history.

## Local Tests

```bash
# Python renderer tests
python3 -m unittest hex-next-bot/tools/test_render_previews.py

# TypeScript typecheck, unit tests & Vite Devvit build
cd hex-next-bot
npm ci
npm run test
```
