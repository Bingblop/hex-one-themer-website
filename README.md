# hexnext-site

Public website for the #Hex Next Android app, served by GitHub Pages.

- https://bingblop.github.io/hexnext-site/ — landing page
- https://bingblop.github.io/hexnext-site/privacy-policy.html — privacy policy (the URL used in Google Play Console)

The privacy policy source of record is `docs/site/privacy-policy.html` in the Hex-Next app repository; copy it here byte-for-byte when it changes.

## Design system & UX (`assets/site.css`, `assets/m3-ux.js`)

- **System Material 3 colors**: `assets/site.css` derives its light and dark tonal palette from the device's system `AccentColor` in OKLCH (`color-mix(in oklch, AccentColor ..., ...)`), falling back to a curated Material 3 Expressive palette when a browser does not expose `AccentColor`.
- **Material 3 Expressive motion & haptics**: `assets/site.css` and `assets/m3-ux.js` add spring-curve button press morphing, staggered scroll reveals, and subtle `navigator.vibrate` tactile feedback on interactive controls.
- **Automatic Lite Mode (low-memory / low-data fallback)**: `assets/m3-ux.js` detects browser `saveData`, `2g`/`slow-2g`, `deviceMemory <= 2`, `hardwareConcurrency <= 2`, `prefers-reduced-motion`, and `prefers-reduced-transparency`, automatically disabling animations, blur/transparency, shadows, decorative backdrops, and haptics (also toggleable manually from the footer).

## downloads/

`HexNext-QS-Notifications-Module.apk` is the optional companion LSPosed module (Hex-Next `android/qstiles`) covering System UI plus 14 optional companion Samsung apps (including Biometrics, Settings, One UI Home, AOD, Weather, Camera, and Samsung Keyboard).
Owner and beta builds of the app read `downloads/module.json` (`versionCode`, `versionName`,
`sha256`, `apk`) and install the APK only when its SHA-256 matches. Update both together.

## Theme gallery

The theme section of `index.html` (the tab strip and its manifest, between `themes:begin` and
`themes:end`) and the pictures in `assets/themes/<id>/` are written by `tools/build_themes.py`
from the pack files; `assets/themes.js` draws the chosen pack (including wallpaper, notification
banners, Settings backgrounds & collapsing headers, keyboard, dialer, Quick panel tiles, Settings
icons, switches, power menu, and lock screen & fingerprint artwork). `tools/themes.json` lists the
packs in tab order. To refresh after packs change:

    python3 tools/build_themes.py --packs <folder with <id>.zip> --work <scratch folder>

Add `--only id,id` to redraw some packs. Only pictures and display names are copied to the site.
`assets/themes/galaxy/preview-002.webp` is the middle phone of the hero and is kept by hand.

## One UI test (unlisted)

`oneui-test.html` is the step-by-step page for volunteers who test One UI 7 and One UI 8 on a
rooted phone, and `oneui-test.sh` is the script its one command downloads and runs. The script's
source of record is `tools/device/oneui-test.sh` in the Hex-Next app repository; copy it here
byte-for-byte when it changes. The page is not linked from the landing page and asks search
engines not to index it.
