# Theme gallery review

This review follows the [53-pack artwork update](https://github.com/Bingblop/Hex-Next/pull/460). Source lines refer to the site at `8c167da`. Checks run in the isolated Termux checkout. The gallery uses public previews. Pack archives remain in the app repository.

## W001 · Preserve the edges of status bar art

**Corrected** · Medium

`tools/build_themes.py:555–566,653–672` chooses a smaller lossy WebP for every status sheet. Across all 53 revised packs, the dark-background comparison of the first three Wi-Fi cells found 119,410 channel changes greater than 10 out of 255. Check every featured status icon on light and dark backgrounds with the same tile geometry.

**Result**  Lossless WebP preserves the status sprites at their original positions. With the revised Android sources the in-memory comparison showed zero visible differences on either background across 1,060 icons, adding 404,312 bytes across 53 packs. The new regression failed on the old encoder and passed on the revised one. Schema 6 rebuilds cached sheets.

## W002 · Use the correct Quick panel artwork and surfaces

**Corrected** · Medium

`tools/build_themes.py:703–741`, `assets/themes.js:558–587`, `assets/site.css:796–798`, `hex-next-bot/tools/render_previews.py:1329,1563–1573`. The gallery omits the second set of icons in 22 packs, puts the light glyphs on a dark surface and uses a generic card behind all tiles. The dark preview slide repeats that mismatch. Keep both existing icon sizes and the Flat mask tint.

**Result**  The site renders a second panel for the 22 paired packs and uses pack colors behind the active and inactive icons. Slide 9 reads the night artwork when available. CSS padding remains 17%, the icon share stays at 90% and the bot retains both thumbnail sizes. Three gallery and seven bot tests passed.

## W003 · Isolate loading artwork from the active icon style

**Corrected** · Low

`assets/themes.js:197–214,527,555,638,686` and `assets/site.css:788`. A child sprite can inherit its parent sheet before its own sheet loads. Switching icon styles also changes the labels of unrelated sections. Check lazy loading, rapid tab changes and controls that use only the alternate switch.

**Result**  Each independent sprite sheet starts empty and keeps its own loading token. Style labels appear only on sections that supply alternate artwork. The controls count now includes the second switch family. The generated two-mode fixture and JavaScript syntax check passed.

## W004 · Preserve gesture strips and navigation contrast

**Corrected** · Medium

`tools/build_themes.py:715–741`, `assets/themes.js:573–587`, `hex-next-bot/tools/render_previews.py:2272–2300`. Five wide gesture strips are squeezed into square tiles. Several dark navigation glyphs blend into the dark card. Check contrasting backgrounds on the six buttons and the authored proportions of all five strips.

**Result**  The renderer places the five gesture strips outside the square grid. Browser and slide use the same background selection for navigation buttons. A contrast comparison on solid pixels chooses the lighter alternate only when the dark card needs it. The geometry and missing-file tests passed.

## W005 · Display dialer key artwork behind the labels

**Corrected** · Medium

`tools/build_themes.py:808–823`, `assets/themes.js:640–671`, `assets/site.css:808–844`, `hex-next-bot/tools/render_previews.py:1208–1264,2227–2246`. A single marked key is shown as an action button and none of the twelve digits receives its intended key surface. Four day palettes have insufficient contrast over these keys. The action button backgrounds in the light slide also differ from the website.

**Result**  Day and night dialer samples now reuse the key face without guide pixels and share the same label and button contrast logic. The fallback affects only the gallery. Six gallery tests and eight slide tests passed, including the key positions and the dark key fallback.

## W006 · Keep the product identity independent in gallery and companion copy

**Corrected** · Medium

`index.html:51,56,186,265`, `dependencies.html:51`, `faq.html:41`, `setup-guide.html:27,88,98`, `README.md:23` and `hex-next-bot/changelog_queue.json:15,18` name a separate launcher throughout the product description. Use feature names instead. Preserve technical identifiers and the non-affiliation statement. Legal files have synchronized sources in the app repository.

**Result**  The heading and product copy lead with Hex One Themer and its customization features. The footer explicitly disclaims affiliation with the device maker and its home screen app. The technical package ID stays intact. The legal mirror still matches the app repository. All 33 related setup, privacy and documentation checks passed.

## W007 · Match the companion list to the published module

**Corrected** · Low

`index.html:56,259–290,303`, `setup-guide.html:8,85–89`, `README.md:23`. The site omits the file manager and reports 16 optional packages. Module 3.17 declares 17 optional packages alongside System UI in `android/qstiles/src/main/res/values/arrays.xml`. Check the published list against the actual scope.

**Result**  The landing page, metadata and setup instructions describe System UI and 17 optional packages. A direct comparison found the same 18 package IDs in the website module section and the Android scope array.

## W008 · Keep the bot palette type in sync with the panel colors

**Corrected** · Medium

`hex-next-bot/src/features/types.ts:1–12` and `hex-next-bot/tools/render_previews.py:2400` share pack colors through the generated snapshot. A TypeScript fixture using the revised Picasso palette failed with TS2353 because the four panel colors were missing from the interface. Preserve compatibility with earlier galleries that supplied no panel colors.

**Result**  Declared the four optional colors in the bot type. A TypeScript fixture compiled the 53 new palettes and the 53 previous palettes together.

## Termux verification

The gallery uses the 53 Android archives released at `f59f51494`. The archive digests match the website lock. The generator rebuilt all 53 and the second pass recognized all 53 as unchanged. To avoid incidental codec differences, 235 unrelated photos and gallery pictures retain the bytes already published by the automatic sync. The only generated images changed by this PR are status sheets, icon and control sheets, gesture strips and dial keys.

- Decoded 1,485 gallery WebPs. Checked all 64,776 icon sheet cells, 5,830 Flat masks and the 106 dialer keys. The 1,060 featured status icons match the source layout when composited over dark gray and white.
- Checked all 53 packs and four style choices in offline Chromium at widths of 320, 390, 768 and 1,440 pixels. Checked 9,675 Quick panel cells per width, the selected backgrounds, label ink, visible keys, original tile padding and horizontal overflow.
- All 1,272 navigation cells and 742 dial actions reached mean contrast of at least 3∶1 on solid pixels with alpha of at least 196. All 8,904 dialer label band checks passed 4.5∶1 on the sampled areas. These measure the image and intended ink. They do not measure rasterization by every browser or every phone.
- Rebuilt the bot snapshot from 795 preview slides. All file hashes and frame dimensions matched. No posts were made.

### Commands

From the site checkout with the pack source and scratch directories under the isolated Termux workspace, the checks included

```sh
python3 tools/build_themes.py --packs "$PWD/../area01/packs/new" --work "$PWD/../pk-web-build" --workers 3 --changed-only
python3 hex-next-bot/tools/render_previews.py --out ../pk-gallery-slides --workers 3
node hex-next-bot/tools/sync_bundled_data.mjs
python3 -m unittest discover -s tests
python3 -m unittest discover -s hex-next-bot/tools -p 'test_*.py'
node --check assets/themes.js
git diff --check
```

All six gallery tests, eight bot renderer tests and 77 app-side contract checks passed. In Debian under Termux the bot used Node 22, `npm ci --ignore-scripts --no-audit --no-fund --fetch-retries=2` and `npm run test`. The type check, all 13 Node tests and the production build passed. No live device theme was changed.
