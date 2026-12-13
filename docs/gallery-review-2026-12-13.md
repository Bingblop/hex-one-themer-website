# Theme gallery review

This review follows the [53-pack artwork update](https://github.com/Bingblop/Hex-Next/pull/460). Source lines refer to the site at `8c167da`. Checks run in the isolated Termux checkout. The gallery uses public previews. Pack archives remain in the app repository.

## W001 · Preserve the edges of status bar art

**Open** · Medium

`tools/build_themes.py:555–566,653–672` chooses a smaller lossy WebP for every status sheet. Across all 53 revised packs, the dark-background comparison of the first three Wi-Fi cells found 119,410 channel changes greater than 10 out of 255. Check every featured status icon on light and dark backgrounds with the same tile geometry.
