#!/usr/bin/env python3
"""Composes the 1-page 1080x1350 Application Icons showcase picture (`app-icons.webp`) per pack.

Reads per-pack raw 103-icon RGBA sprite atlases exported directly by Hex-Next's `:engine`
(`AppIconArt.render`) alongside `catalogue.json` and the website's pack palette manifest, and
writes `assets/themes/<id>/app-icons.webp` showing all 103 custom Samsung (50) and Google (53)
application icons on one page with each application's name centered above its icon in at most
2 rows of bold text at the largest legible size that fits cleanly without collisions.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

SITE = Path(__file__).resolve().parents[1]
BOT_TOOLS = SITE / "hex-next-bot" / "tools"
if str(BOT_TOOLS) not in sys.path:
    sys.path.insert(0, str(BOT_TOOLS))

import render_previews as rp  # noqa: E402

CANVAS_W = rp.CANVAS_W  # 1080
CANVAS_H = rp.CANVAS_H  # 1350
GRID_COLS = 10
RAW_TILE_PX = 112
RAW_COLS = 10


def _measure_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font: Any,
    line_gap: int = 3,
) -> tuple[list[tuple[int, int, int, int]], int]:
    """Returns `(bboxes, total_ink_height)` for `lines` drawn with `font`."""
    bboxes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    heights = [max(1, b[3] - b[1]) for b in bboxes]
    total_h = sum(heights) + line_gap * (len(lines) - 1)
    return bboxes, total_h


def _wrap_max_two_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_height: int = 35,
    sizes: tuple[int, ...] = (15, 14, 13, 12, 11, 10, 9),
    line_gap: int = 3,
) -> tuple[int, list[str]]:
    """Returns `(font_size, lines)` with `1 <= len(lines) <= 2` at the largest fitting bold size."""
    words = text.split()
    for sz in sizes:
        font = rp._load_font(sz, bold=True)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width and (bbox[3] - bbox[1]) <= max_height:
            return sz, [text]
        if len(words) >= 2:
            best: tuple[float, list[str]] | None = None
            for i in range(1, len(words)):
                line1 = " ".join(words[:i])
                line2 = " ".join(words[i:])
                b1 = draw.textbbox((0, 0), line1, font=font)
                b2 = draw.textbbox((0, 0), line2, font=font)
                w1, w2 = b1[2] - b1[0], b2[2] - b2[0]
                h_tot = max(1, b1[3] - b1[1]) + line_gap + max(1, b2[3] - b2[1])
                if w1 <= max_width and w2 <= max_width and h_tot <= max_height:
                    # Prefer wider balance without jaggedly tiny first/second lines
                    score = max(w1, w2) + abs(w1 - w2) * 0.35
                    if best is None or score < best[0]:
                        best = (score, [line1, line2])
            if best is not None:
                return sz, best[1]

    # Extreme fallback (single ultra-long unbroken word): fit cleanly on 1 line at smallest size.
    sz = sizes[-1]
    font = rp._load_font(sz, bold=True)
    trimmed = text[:-1]
    while len(trimmed) > 2:
        cand = trimmed + "…"
        b = draw.textbbox((0, 0), cand, font=font)
        if (b[2] - b[0]) <= max_width:
            return sz, [cand]
        trimmed = trimmed[:-1]
    return sz, [text]


def _draw_compact_header(
    canvas: Image.Image,
    pack_name: str,
    accent_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    *,
    total_apps: int,
    samsung_count: int,
    google_count: int,
) -> None:
    d = ImageDraw.Draw(canvas, "RGBA")
    f_badge = rp._load_font(15, bold=True)
    badge = "APPLICATION ICONS"
    bx, by = 24, 13
    bb = d.textbbox((0, 0), badge, font=f_badge)
    pw = (bb[2] - bb[0]) + 24
    d.rounded_rectangle([bx, by, bx + pw, by + 26], radius=13, fill=rp._rgba(accent_rgb, 238))
    d.text((bx + 12, by + 4), badge, fill=rp._rgba(rp._ink_on(accent_rgb), 255), font=f_badge)

    # 6 color swatches top-right
    sx = CANVAS_W - 24
    border = rp._rgba(ink_rgb, 72)
    for col in reversed(swatches[:6]):
        d.rounded_rectangle([sx - 26, by, sx, by + 26], radius=8, fill=rp._rgba(col, 255), outline=border, width=1)
        sx -= 34

    subtitle = f"All {total_apps} Custom Application Icons · Samsung ({samsung_count}) & Google ({google_count})"
    title_sz = 34
    sub_sz = 16
    max_right = CANVAS_W - 24
    while title_sz >= 22:
        f_title = rp._load_font(title_sz, bold=True)
        tb = d.textbbox((0, 0), pack_name, font=f_title)
        sub_x = 24 + (tb[2] - tb[0]) + 16
        sub_sz = 16
        f_sub = rp._load_font(sub_sz, bold=False)
        while sub_sz > 12:
            sb = d.textbbox((0, 0), subtitle, font=f_sub)
            if sub_x + (sb[2] - sb[0]) <= max_right:
                break
            sub_sz -= 1
            f_sub = rp._load_font(sub_sz, bold=False)
        sb = d.textbbox((0, 0), subtitle, font=f_sub)
        if sub_x + (sb[2] - sb[0]) <= max_right:
            break
        title_sz -= 2
    f_title = rp._load_font(title_sz, bold=True)
    tb = d.textbbox((0, 0), pack_name, font=f_title)
    sub_x = 24 + (tb[2] - tb[0]) + 16
    f_sub = rp._load_font(sub_sz, bold=False)
    # Final truncation safety if an extraordinarily long future pack name still leaves little room.
    avail_sub_w = max_right - sub_x
    display_sub = subtitle
    if avail_sub_w > 40:
        sb = d.textbbox((0, 0), display_sub, font=f_sub)
        if (sb[2] - sb[0]) > avail_sub_w:
            trimmed = display_sub[:-1]
            while len(trimmed) > 3:
                cand = trimmed.rstrip() + "…"
                cb = d.textbbox((0, 0), cand, font=f_sub)
                if (cb[2] - cb[0]) <= avail_sub_w:
                    display_sub = cand
                    break
                trimmed = trimmed[:-1]
    d.text((24, 46 + (34 - title_sz) // 2), pack_name, fill=rp._rgba(ink_rgb, 255), font=f_title)
    if avail_sub_w > 40:
        d.text((sub_x, 60), display_sub, fill=rp._rgba(ink_rgb, 200), font=f_sub)


def _draw_section_grid(
    canvas: Image.Image,
    raw_sheet: Image.Image,
    apps_indexed: list[tuple[int, dict[str, Any]]],
    *,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    panel_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    row_h: int = 103,
    icon_px: int = 59,
) -> None:
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=18,
        fill=rp._rgba(panel_rgb, 255),
        outline=rp._rgba(ink_rgb, 36),
        width=2,
    )

    f_sec = rp._load_font(15, bold=True)
    f_sub = rp._load_font(13, bold=True)
    d.text((x0 + 16, y0 + 5), title, fill=rp._rgba(ink_rgb, 248), font=f_sec)
    safe_acc = rp._readable_accent(accent_rgb, panel_rgb, ink_rgb, min_ratio=3.6)
    sb = d.textbbox((0, 0), subtitle, font=f_sub)
    d.text((x1 - 16 - (sb[2] - sb[0]), y0 + 6), subtitle, fill=rp._rgba(safe_acc, 235), font=f_sub)

    inner_x0 = x0 + 6
    inner_w = (x1 - x0) - 12
    cell_w = inner_w / float(GRID_COLS)
    text_max_w = int(cell_w) - 8
    grid_top = y0 + 24
    top_gap = 6      # Generous clearance from previous row's icon bottom (Gestalt proximity)
    icon_gap = 3     # Tight gap from label bottom to its own icon top
    label_box_h = row_h - top_gap - icon_gap - icon_px  # 35 px for 1-2 lines of bold text
    line_gap = 3

    total_rows = (len(apps_indexed) + GRID_COLS - 1) // GRID_COLS
    max_rows = max(0, (y1 - 2 - grid_top) // row_h)
    if total_rows > max_rows:
        raise ValueError(
            f"{title!r} has {len(apps_indexed)} icons ({total_rows} rows) which exceeds "
            f"panel capacity of {max_rows} rows ({max_rows * GRID_COLS} icons)"
        )
    for r in range(total_rows):
        row_items = apps_indexed[r * GRID_COLS : (r + 1) * GRID_COLS]
        count_in_row = len(row_items)
        # Center partial final row cleanly (e.g. final 3 Google icons).
        row_offset_x = (GRID_COLS - count_in_row) * cell_w * 0.5 if count_in_row < GRID_COLS else 0.0
        ry = grid_top + r * row_h

        for c_idx, (orig_idx, app) in enumerate(row_items):
            cx_left = inner_x0 + row_offset_x + c_idx * cell_w
            cx_mid = cx_left + cell_w * 0.5

            # 1. Draw application name ABOVE icon (strictly <= 2 lines, largest fitting bold font).
            label = str(app["label"]).strip()
            font_sz, lines = _wrap_max_two_lines(
                d,
                label,
                text_max_w,
                max_height=label_box_h,
                sizes=(15, 14, 13, 12, 11, 10, 9),
                line_gap=line_gap,
            )
            font = rp._load_font(font_sz, bold=True)
            bboxes, total_ink_h = _measure_lines(d, lines, font, line_gap=line_gap)
            # Bottom-align inked block inside [ry + top_gap, ry + top_gap + label_box_h]
            # so every label sits closely above its own icon with clean descender clearance.
            cur_top = ry + top_gap + max(0, label_box_h - total_ink_h)
            for ln, lb in zip(lines, bboxes):
                lw = lb[2] - lb[0]
                lh = max(1, lb[3] - lb[1])
                tx = int(round(cx_mid - lw / 2.0)) - lb[0]
                ty = int(round(cur_top)) - lb[1]
                d.text((tx, ty), ln, fill=rp._rgba(ink_rgb, 244), font=font)
                cur_top += lh + line_gap

            # 2. Composite crisp engine-rendered RGBA app icon right underneath its name.
            src_col = orig_idx % RAW_COLS
            src_row = orig_idx // RAW_COLS
            sx0 = src_col * RAW_TILE_PX
            sy0 = src_row * RAW_TILE_PX
            if sx0 + RAW_TILE_PX > raw_sheet.width or sy0 + RAW_TILE_PX > raw_sheet.height:
                raise ValueError(
                    f"Raw icon atlas {raw_sheet.size} is too small for tile index {orig_idx} "
                    f"(needs >= ({sx0 + RAW_TILE_PX}, {sy0 + RAW_TILE_PX}))"
                )
            tile = raw_sheet.crop((sx0, sy0, sx0 + RAW_TILE_PX, sy0 + RAW_TILE_PX))
            icon = tile.resize((icon_px, icon_px), Image.Resampling.LANCZOS)
            ix = int(round(cx_mid - icon_px / 2.0))
            iy = int(round(ry + top_gap + label_box_h + icon_gap))
            rp._alpha_paste_clipped(canvas, icon, (ix, iy))


def compose_pack_poster(
    pack: dict[str, Any],
    apps: list[dict[str, Any]],
    raw_sheet_path: Path,
    out_path: Path,
) -> tuple[str, int]:
    c = pack["colors"]
    bg_rgb = rp._hex_to_rgb(c.get("bg", "#10141C"))
    card_rgb = rp._hex_to_rgb(c.get("card", "#1B2230"))
    ink_rgb = rp._hex_to_rgb(c.get("ink", "#FFFFFF"))
    accent_rgb = rp._hex_to_rgb(c.get("accent", "#3DE0F5"))
    second_rgb = rp._hex_to_rgb(c.get("second", "#FF6B5B"))
    page_rgb = rp._hex_to_rgb(c.get("page", "#F2F4F8"))
    page_accent_rgb = rp._hex_to_rgb(c.get("pageAccent", "#1E6FD9"))
    swatches = [bg_rgb, card_rgb, accent_rgb, second_rgb, page_rgb, page_accent_rgb]

    is_light = rp._rel_luminance(bg_rgb) > 0.5
    canvas_bg = rp._blend(bg_rgb, (246, 248, 252), 0.10) if is_light else rp._blend(bg_rgb, (8, 10, 16), 0.14)
    if rp._contrast_ratio(ink_rgb, canvas_bg) < 4.5:
        ink_rgb = rp._ink_on(canvas_bg)
    panel_bg = rp._blend(card_rgb, bg_rgb, 0.42)
    panel_ink = ink_rgb if rp._contrast_ratio(ink_rgb, panel_bg) >= 4.5 else rp._ink_on(panel_bg)

    samsung_apps = [(i, a) for i, a in enumerate(apps) if a.get("group") == "samsung"]
    google_apps = [(i, a) for i, a in enumerate(apps) if a.get("group") == "google"]

    canvas = rp._make_site_canvas(bg_rgb, accent_rgb, light=is_light)
    _draw_compact_header(
        canvas,
        pack["name"],
        accent_rgb,
        ink_rgb,
        swatches,
        total_apps=len(apps),
        samsung_count=len(samsung_apps),
        google_count=len(google_apps),
    )

    with Image.open(raw_sheet_path) as raw_im:
        raw_rgba = raw_im.convert("RGBA")
        # Samsung Apps (50 = exact 5 full rows x 10 cols): y = 90..638 (548 px)
        _draw_section_grid(
            canvas,
            raw_rgba,
            samsung_apps,
            box=(14, 90, CANVAS_W - 14, 638),
            title="Samsung Apps",
            subtitle=f"{len(samsung_apps)} icons",
            panel_rgb=panel_bg,
            ink_rgb=panel_ink,
            accent_rgb=accent_rgb,
            row_h=103,
            icon_px=59,
        )
        # Google Apps (53 = 5 full rows x 10 + 3 centered): y = 645..1298 (653 px)
        _draw_section_grid(
            canvas,
            raw_rgba,
            google_apps,
            box=(14, 645, CANVAS_W - 14, 1298),
            title="Google Apps",
            subtitle=f"{len(google_apps)} icons",
            panel_rgb=panel_bg,
            ink_rgb=panel_ink,
            accent_rgb=accent_rgb,
            row_h=103,
            icon_px=59,
        )

    # Clean website footer strip (y = 1306..1350; Reddit Slide 16 swaps this strip for "16 / 16").
    d = ImageDraw.Draw(canvas, "RGBA")
    f_foot = rp._load_font(16, bold=True)
    d.text((40, CANVAS_H - 36), "Hex One Themer · hex-one-themer.com", fill=rp._rgba(ink_rgb, 175), font=f_foot)
    right_lbl = f"All {len(apps)} Application Icons"
    rb = d.textbbox((0, 0), right_lbl, font=f_foot)
    num_rgb = rp._readable_accent(accent_rgb, canvas_bg, ink_rgb, min_ratio=3.6)
    d.text((CANVAS_W - 40 - (rb[2] - rb[0]), CANVAS_H - 36), right_lbl, fill=rp._rgba(num_rgb, 235), font=f_foot)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "WEBP", quality=90, method=4)
    return pack["id"], out_path.stat().st_size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--raw-dir", required=True, type=Path, help="Folder containing <packId>.png 10x11 raw icon atlases")
    parser.add_argument("--catalogue", required=True, type=Path, help="Path to Hex-Next appicons/catalogue.json")
    parser.add_argument("--only", default="", help="Optional comma-separated pack IDs")
    parser.add_argument("--workers", type=int, default=max(1, min(8, os.cpu_count() or 2)))
    args = parser.parse_args(argv)

    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    apps = catalogue["apps"]
    packs, _layouts = rp.load_site_manifest(SITE)
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    if only:
        packs = [p for p in packs if p["id"] in only]

    tasks = []
    for p in packs:
        raw_path = args.raw_dir / f"{p['id']}.png"
        if not raw_path.is_file():
            raise SystemExit(f"Missing raw app icon atlas: {raw_path}")
        out_path = SITE / "assets" / "themes" / p["id"] / "app-icons.webp"
        tasks.append((p, apps, raw_path, out_path))

    def _run(item):
        return compose_pack_poster(*item)

    if args.workers <= 1 or len(tasks) <= 1:
        results = [_run(t) for t in tasks]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(_run, tasks))

    total = sum(sz for _, sz in results)
    print(f"Composed {len(results)} app-icons.webp posters ({total / (1024 * 1024):.1f} MB total).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
