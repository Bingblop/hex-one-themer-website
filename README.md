# hex-one-themer-website

Public website for the **Hex One Themer** Android app (`com.hexnext.themer`), served by GitHub Pages on **`https://hex-one-themer.com`**.

- https://hex-one-themer.com/ — landing page
- https://hex-one-themer.com/faq.html — Play-safe Information & FAQ page
- https://hex-one-themer.com/dependencies.html — Play-safe module and System UI overview
- https://hex-one-themer.com/privacy-policy.html — privacy policy (Google Play Console URL)
- https://hex-one-themer.com/terms-of-service.html — terms of service
- https://hex-one-themer.com/hub-rules.html — Theme Library community rules
- https://hex-one-themer.com/setup-guide.html — Root & Module Setup Guide (website-only; not linked from Google Play builds)

The sources of record for `privacy-policy.html`, `terms-of-service.html`, `hub-rules.html`, and `oneui-test.sh` live in `Bingblop/Hex-Next` (`docs/site/` and `tools/device/oneui-test.sh`); keep both repositories synced byte-for-byte when they change.

## Design system & UX (`assets/site.css`, `assets/m3-ux.js`)

- **System Material 3 colors**: `assets/site.css` derives its light and dark tonal palette from the device's system `AccentColor` in OKLCH (`color-mix(in oklch, AccentColor ..., ...)`), falling back to a curated Material 3 Expressive palette when a browser does not expose `AccentColor`.
- **Material 3 Expressive motion & haptics**: `assets/site.css` and `assets/m3-ux.js` add spring-curve button press morphing, staggered scroll reveals, and subtle `navigator.vibrate` tactile feedback on interactive controls.
- **Automatic Lite Mode (low-memory / low-data fallback)**: `assets/m3-ux.js` detects browser `saveData`, `2g`/`slow-2g`, `deviceMemory <= 2`, `hardwareConcurrency <= 2`, `prefers-reduced-motion`, and `prefers-reduced-transparency`, automatically disabling animations, blur/transparency, shadows, decorative backdrops, and haptics (also toggleable manually from the footer).

## downloads/

`Hex-One-Themer-Module.apk` is the optional companion LSPosed module (`Bingblop/Hex-Next` `android/qstiles`) for System UI and optional Samsung and Android packages. Starting with 3.30, the [package list](index.html#module) covers 32 packages including 14 that support only Settings-style preference card finishes and outlines.
Owner builds of the app read `downloads/module.json` (`versionCode`, `versionName`, `sha256`, `apk`) and install the APK only when its SHA-256 matches. Update both together.

## Theme gallery

The theme section of `index.html` (the tab strip and its manifest, between `themes:begin` and `themes:end`) and the pictures in `assets/themes/<id>/` are written by `tools/build_themes.py` from the pack files; `assets/themes.js` lists every custom art section vertically without top-row horizontal scrolling: Wallpaper above the Icon style selector, Settings & My Files icons, 3D & Flat Quick panel tiles, Power menu, App info buttons, Multicolor status bar icons, Navigation bar art & gesture hints, stacked Dark/Light Notification cards, stacked Dark/Light Samsung Keyboard, stacked Dark/Light Settings headers, side-by-side Dark & Light Settings background cards, Lock screen art & fingerprint FX, switches/checkboxes/radios, dialer, Volume & brightness bars (shown 50% filled with 3D module icons in the dark left well plus the full expanded Volume panel underneath using that pack's flat icons), popup dialog boxes, and the full 103-app custom application icons sheet. `tools/themes.json` lists the packs in tab order. To refresh after packs change:

    python3 tools/build_themes.py --packs <folder with <id>.zip> --work <scratch folder> --changed-only

Per-pack application icons posters (`assets/themes/<id>/app-icons.webp`, showing all 103 Samsung and Google app icons with their names above each icon) are composed by `tools/render_app_icons.py` from engine-rendered icon atlases and preserved across `tools/build_themes.py` rebuilds.

The four style tabs apply to sections with alternate artwork (Settings, My Files, Power menu, and App info). Quick panel glyphs (including the 3D icons seated on the horizontal volume & brightness bars), Controls, status icons, Flat Quick panel icons, and the expanded Volume panel's per-pack flat icons keep their own consistent artwork while the next style loads.

The gallery shows both light and dark controls, popup backgrounds, and Miscellaneous grids when available. It recognizes optional Quick panel backgrounds in `quick_panel/bg_day.*` and `quick_panel/bg_night.*` alongside the separate Quick panel glyphs.

Where a pack supplies both sets of Quick panel icons, the gallery shows the light and dark artwork over the corresponding tile colors. The dark slide uses the night artwork. The display sequence repeats two active tiles and one inactive tile. Flat icons retain the active tile color.

The gallery and slide 15 show navigation buttons on contrasting surfaces. Gesture handles occupy horizontal strips beneath the buttons.

The dialer uses the key art behind the digits. If the usual label color is hard to read, the gallery picks a contrasting light or dark label. This only affects previews.

The gallery saves status icons as lossless WebP to preserve the edges of the small multicolor marks. Run `python3 -m unittest discover -s tests` with Pillow and NumPy installed to check the renderer.

The gallery reads public names from `displayNames` in `tools/themes.json`, keyed by the same archive IDs as Hex-Next. A label change updates cached tabs and the manifest without re-encoding artwork. Set `HEX_PACK_DISPLAY_NAMES` to the path of Hex-Next’s `tools/theme_packs/new_pack_names.json` during synchronization. The builder validates the incoming map and saves it for standalone runs.

Add `--only id,id` to redraw specific packs, or omit `--changed-only` for a full rebuild. `tools/themes.lock.json` tracks per-pack zip SHA-256 digests so automated syncs from `Bingblop/Hex-Next` rebuild only changed packs. Only pictures and display names are copied to the site. `assets/themes/galaxy/preview-002.webp` is the middle phone of the hero and is kept by hand.

## User Guide

The "User Guide" section at the bottom of `index.html` (between `guide:begin` and `guide:end`) is the app's own in-app guide, in English and as the Google Play edition shows it. `tools/build_guide.py` writes it from a checkout of the app's repository; `tools/kotlin_subset.py` runs the guide's Kotlin code for it, so new chapters, topics and texts arrive by themselves. Never edit the block by hand. To refresh after the guide in the app changed:

    python3 tools/build_guide.py --app <checkout of the app's repository>

Add `--check` to only see whether the page is current. The script stops, and leaves the page alone, when it meets code it does not know, a missing text, an unfilled placeholder or text of another edition. `assets/guide.js` adds the search and opens links such as `index.html#guide-first-theme`; without it the chapters and topics still open on tap.

## One UI test (unlisted)

`oneui-test.html` is the step-by-step page for volunteers who test One UI 7, 8 and 9 on a rooted phone, and `oneui-test.sh` is the script its one command downloads and runs. The script's source of record is `tools/device/oneui-test.sh` in the Hex-Next app repository; copy it here byte-for-byte when it changes. The page is not linked from the landing page and asks search engines not to index it.
