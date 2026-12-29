# Hex One Themer Reddit Bot (`hex-next-bot`)

Official Reddit Devvit Web bot for the **Hex One Themer** subreddit (`r/HexNext`).

## Features

- **Automated Multicolor Theme Pack Showcases (`Theme Share` flair)**:
  - Publishes one theme pack per post on your configured schedule.
  - Embeds up to **17 high-resolution images per post** (16 crisp 1080×1350 website-style artwork cards with no phone frames: Slide 1 Pack Wallpaper cover; Slides 2–5 all 4 multicolor icon styles — Frameless & Framed, Unique & Generic — showing all 31 Settings dashboard icons plus 24 other app icon samples per slide; Slides 6–7 Dark & Light stacked Settings Header, Notification Card & Samsung Keyboard; Slide 8 Dark | Light Settings Background split with center dividing line; Slide 9 all Quick Panel 3D tile icons; Slide 10 all Flat Quick Panel icons; Slide 11 Lock Screen clock, lock/unlock/fingerprint icons & fingerprint unlock animation; Slide 12 stacked PIN & Pattern custom art; Slide 13 Dark & Light switches, One UI switches, checkboxes, radios & slider scrubbers; Slide 14 multicolor Status Bar art; Slide 15 Phone Dialer, Volume/Brightness bars, Navigation Bar & Popup Dialog boxes; Slide 16 all 103 custom Samsung & Google application icons with labels — plus the standard Google Play Store badge when configured).
  - Always fetches the latest live catalog and cache-busts every slide URL and Redis media cache entry with per-pack `artVersion` and per-slide SHA-256 hashes so updated pack artwork appears automatically on the very next post.
  - Uses short, jargon-free descriptions focused on what each pack looks like and its icon quality.
- **55-Pack Non-Repeating Randomizer Gate, Ordered Queue & Force-Post Pack Picker**:
  - Queue upcoming theme packs in exact order from **Mod Tools → Installed Apps → hex-next-bot** or via the moderator menu action **Hex Next Bot: Queue Theme Packs**.
  - Use **Hex Next Bot: Post Theme Pack Now** to open a dropdown listing every pack in the 55-pack catalog by name (or choose **Next in Queue / Randomizer (Auto)**) and publish immediately.
  - When the queue is empty, packs are chosen randomly without repeating any pack until all 55 new theme packs have been shared (queued, force-posted, or random), then the gate automatically resets.
- **Delayed Play Store Changelog Announcements (`Announcement` flair)**:
  - Watches `hex-next-bot/changelog_queue.json`, populated automatically by `Hex-Next`'s `Android Universal APK` workflow whenever a new Play Store `.aab` version is built.
  - Automatically fetches the latest **Vector Module** version from `downloads/module.json` and includes it in every changelog announcement post with `(Updated)` or `(Unchanged)` indicated in parentheses.
  - Waits the configured **Changelog Post Delay** (default: **24 hours**, adjustable live in Mod Tools) before publishing with `Announcement` flair.
- **Native Live Settings Panel (`https://developers.reddit.com/r/HexNext/apps/hex-next-bot`)**:
  - Accessible directly via **Hex Next Bot: Settings** in the subreddit moderator menu, **Mod Tools → Installed Apps → hex-next-bot**, or directly in a browser at `https://developers.reddit.com/r/HexNext/apps/hex-next-bot`.
  - Separate **ON/OFF** switch for automatic theme pack posting.
  - Separate **ON/OFF** switch for automatic changelog posting.
  - Configurable theme post frequency (hours) and changelog delay (hours).
  - Ordered theme pack queue input box.
  - **Google Play Store Link** input box (adds the clickable Play Store link and standard Google Play Store badge image at the bottom of every post alongside `#HexOneThemer` and `Hex One Themer Website`).
- **Bundled Data Fallback**:
  - Builds bundle the 55-pack catalog snapshot (`src/data/catalog.snapshot.json`), `changelog_queue.json`, and `downloads/module.json` (`tools/sync_bundled_data.mjs`) so all moderator menu actions continue working cleanly even before Reddit approves external HTTP fetch domains.

## Fetch Domains

- `hex-one-themer.com` (and `www.hex-one-themer.com`) — Hosts the official **Hex One Themer** static preview catalog (`hex-next-bot/previews/catalog.json`), pre-rendered 1080×1350 theme preview images, Google Play badge asset, and Vector Module manifest (`downloads/module.json`) on GitHub Pages. No user data or Reddit data is ever transmitted to this domain; requests are strictly read-only HTTPS GET fetches of static JSON and image assets.
- `raw.githubusercontent.com` — Read-only HTTPS GET fallback for `Bingblop/hex-one-themer-website` static release metadata (`hex-next-bot/changelog_queue.json` and `downloads/module.json`) so changelog posts reflect new Play Store builds immediately. No user data or Reddit data is ever sent to this domain.

## One-Time Setup & Deployment

1. Generate your Devvit CLI token locally once (works on any computer, phone/Termux, or SSH session):
   ```bash
   npx devvit login --copy-paste
   cat ~/.devvit/token
   ```
2. Add the entire output of `~/.devvit/token` to **`Bingblop/hex-one-themer-website` → Settings → Secrets and variables → Actions** as **`DEVVIT_AUTH_TOKEN`** (legacy `DEVVIT_TOKEN` is also accepted as a fallback). The step **Check the Reddit login** in the deploy run says which secret it used, or why Reddit refused it, without showing the login (`tools/reddit_login.mjs`).
3. Run **Actions → Deploy Devvit Bot → Run workflow** (with `install_subreddit` set to `HexNext`), which builds, uploads the bot to Reddit Devvit (`npx devvit upload --just-do-it`), and installs/upgrades it on `r/HexNext` (`npx devvit install r/HexNext`). Future pushes to `hex-next-bot/**` or `downloads/module.json` on `main` automatically build, upload, and try to upgrade `r/HexNext`.
   - Reddit installs a private version only in subreddits with fewer than 200 members. For a larger one, start the run by hand with **`submit_unlisted`** ON: it submits the version with `npx devvit publish` (unlisted, its source code goes to Reddit's review team) and then installs it. Terms and privacy policy links must be set in the [app's developer settings](https://developers.reddit.com/apps/hex-next-bot/developer-settings) first. Every new version has to be submitted again.
4. Or upload and upgrade manually from a terminal:
   ```bash
   cd hex-next-bot
   npm ci
   npm run build
   npx devvit upload --just-do-it
   npx devvit install r/HexNext
   ```
5. In **`r/HexNext` → Mod Tools → Look and Feel → Post Flair**, ensure you have post flairs named **`Theme Share`** and **`Announcement`** (or update the flair names in the bot's settings).
6. Open **`https://developers.reddit.com/r/HexNext/apps/hex-next-bot`** (or tap **Hex Next Bot: Settings** in the subreddit mod menu) to configure live settings, and check **`https://developers.reddit.com/apps/hex-next-bot/developer-settings`** for HTTP domain review status.

## Preview Rendering Pipeline

GitHub Pages runs `python3 hex-next-bot/tools/render_previews.py --out hex-next-bot/previews` during `.github/workflows/pages.yml` deployment, publishing all 55 packs' 16 high-resolution multicolor close-up slides (including Flat Quick Panel icons and all 103 custom Application Icons) and `catalog.json` without bloating git history.

## Local Tests

```bash
# Python renderer tests
python3 -m unittest hex-next-bot/tools/test_render_previews.py

# TypeScript typecheck, unit tests & Vite Devvit build
cd hex-next-bot
npm ci
npm run test
```
