#!/usr/bin/env python3
"""Parallel high-resolution phone-mockup preview renderer for the #Hex Next Devvit bot.

Generates 19 crisp phone-frame custom artwork slides per theme pack (covering every artwork surface
and ALL multicolor icon previews while skipping accent and signature color icon looks) plus
`catalog.json` consumed by `hex-next-bot` at runtime from GitHub Pages.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

BOT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BOT_DIR.parent

CANVAS_W = 1080
CANVAS_H = 1350
PNG_SIZE_CAP_BYTES = 560 * 1024  # Keeps 50 packs x 19 slides comfortably under GitHub Pages' 1 GB limit


def _hex_to_rgb(value: str, fallback: tuple[int, int, int] = (18, 24, 38)) -> tuple[int, int, int]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 8:
        raw = raw[2:]
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return fallback
    try:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))
    except ValueError:
        return fallback


def _rgba(rgb: tuple[int, int, int], alpha: int = 255) -> tuple[int, int, int, int]:
    return (rgb[0], rgb[1], rgb[2], max(0, min(255, alpha)))


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] * (1.0 - t) + b[0] * t),
        int(a[1] * (1.0 - t) + b[1] * t),
        int(a[2] * (1.0 - t) + b[2] * t),
    )


_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    prefix = os.environ.get("PREFIX", "").strip()
    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/system/fonts/Roboto-Bold.ttf",
        "/system/fonts/Roboto-Regular.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
    ]
    regular_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/system/fonts/Roboto-Regular.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]
    if prefix:
        bold_candidates.insert(3, f"{prefix}/share/fonts/TTF/DejaVuSans-Bold.ttf")
        regular_candidates.insert(3, f"{prefix}/share/fonts/TTF/DejaVuSans.ttf")
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None
    for path in (bold_candidates if bold else regular_candidates):
        if Path(path).is_file():
            try:
                font = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
    if font is None:
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:
            font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    w, h = size
    mask = Image.new("L", (w * 2, h * 2), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=radius * 2, fill=255)
    return mask.resize((w, h), Image.Resampling.LANCZOS)


def _paste_rounded(base: Image.Image, img: Image.Image, box: tuple[int, int, int, int], radius: int) -> None:
    x0, y0, x1, y1 = box
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    fitted = ImageOps.fit(img.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS)
    mask = _rounded_mask((w, h), radius)
    base.paste(fitted, (x0, y0), mask)


def _open_img(path: Path) -> Image.Image | None:
    if not path.is_file():
        return None
    try:
        with Image.open(path) as img:
            return img.convert("RGBA")
    except Exception:
        return None


def _save_highest_quality(canvas: Image.Image, out_dir: Path, stem: str, force_png: bool = False) -> str:
    """Saves lossless PNG; for photo-heavy wallpaper backdrops exceeding cap, uses 4:4:4 q97 JPEG."""
    rgb = canvas.convert("RGB")
    if force_png:
        png_path = out_dir / f"{stem}.png"
        rgb.save(png_path, "PNG", optimize=True)
        return png_path.name

    buf = io.BytesIO()
    rgb.save(buf, "PNG", optimize=True)
    if buf.tell() <= PNG_SIZE_CAP_BYTES:
        png_path = out_dir / f"{stem}.png"
        png_path.write_bytes(buf.getvalue())
        return png_path.name

    jpg_path = out_dir / f"{stem}.jpg"
    rgb.save(jpg_path, "JPEG", quality=97, subsampling=0, optimize=True)
    return jpg_path.name


def _slice_atlas_all(
    atlas_img: Image.Image,
    part: dict[str, Any],
    atlas_dims: list[int] | None,
) -> list[tuple[str, Image.Image]]:
    """Extracts ALL individual icon tiles for a category from look-multicolor.webp."""
    tile = max(1, int(part.get("t", 72)))
    y_start = int(part.get("y", 0))
    dims = atlas_dims if (atlas_dims and len(atlas_dims) >= 2) else [atlas_img.width, atlas_img.height]
    atlas_w = max(1, int(dims[0]))
    atlas_h = max(1, int(dims[1]))
    cols = max(1, atlas_w // max(1, tile))
    sx = atlas_img.width / float(atlas_w)
    sy = atlas_img.height / float(atlas_h)

    out: list[tuple[str, Image.Image]] = []
    for idx, label in enumerate(part.get("names") or []):
        c = idx % cols
        r = idx // cols
        x0 = int(round((c * tile) * sx))
        y0 = int(round((y_start + r * tile) * sy))
        x1 = int(round(((c + 1) * tile) * sx))
        y1 = int(round((y_start + (r + 1) * tile) * sy))
        if x1 <= atlas_img.width and y1 <= atlas_img.height and x1 > x0 and y1 > y0:
            out.append((str(label), atlas_img.crop((x0, y0, x1, y1)).convert("RGBA")))
    return out


def _slice_parts(
    parts_img: Image.Image,
    sheet_meta: list[Any] | None,
    col: int,
    row: int,
    span_cols: int = 1,
) -> Image.Image | None:
    meta = sheet_meta if sheet_meta else ["parts.webp", 8, 7]
    cols = max(1, int(meta[1])) if len(meta) >= 3 else 8
    rows = max(1, int(meta[2])) if len(meta) >= 3 else 7
    tw = parts_img.width / float(cols)
    th = parts_img.height / float(rows)
    x0 = int(round(col * tw))
    y0 = int(round(row * th))
    x1 = int(round((col + span_cols) * tw))
    y1 = int(round((row + 1) * th))
    if x1 <= parts_img.width and y1 <= parts_img.height and x1 > x0 and y1 > y0:
        return parts_img.crop((x0, y0, x1, y1)).convert("RGBA")
    return None


def _make_backdrop(
    wallpaper: Image.Image | None,
    bg_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
) -> Image.Image:
    base_dark = _blend(bg_rgb, (6, 8, 14), 0.48)
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), _rgba(base_dark, 255))
    if wallpaper is not None:
        wp = ImageOps.fit(wallpaper, (CANVAS_W, CANVAS_H), method=Image.Resampling.LANCZOS)
        wp = wp.filter(ImageFilter.GaussianBlur(radius=34))
        veil = Image.new("RGBA", (CANVAS_W, CANVAS_H), _rgba(base_dark, 185))
        canvas = Image.alpha_composite(canvas, Image.alpha_composite(wp, veil))
    glow = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-140, -100, 680, 700], fill=_rgba(accent_rgb, 64))
    gd.ellipse([480, 740, 1260, 1480], fill=_rgba(second_rgb, 56))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=110))
    return Image.alpha_composite(canvas, glow)


def _draw_phone(
    canvas: Image.Image,
    screen_img: Image.Image,
    rect: tuple[int, int, int, int],
    accent_rgb: tuple[int, int, int],
    bezel: int = 15,
    outer_radius: int = 54,
) -> None:
    x0, y0, x1, y1 = rect
    h = y1 - y0
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([x0 - 4, y0 + 20, x1 + 4, y1 + 28], radius=outer_radius + 4, fill=(0, 0, 0, 165))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=24))
    canvas.alpha_composite(shadow)

    frame = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame)
    rim = _blend(accent_rgb, (215, 224, 240), 0.65)
    fd.rounded_rectangle([x0, y0, x1, y1], radius=outer_radius, fill=(10, 13, 20, 255), outline=_rgba(rim, 135), width=3)
    fd.rounded_rectangle([x1 - 1, y0 + int(h * 0.22), x1 + 4, y0 + int(h * 0.34)], radius=2, fill=_rgba(rim, 145))
    fd.rounded_rectangle([x1 - 1, y0 + int(h * 0.38), x1 + 4, y0 + int(h * 0.46)], radius=2, fill=_rgba(rim, 145))
    canvas.alpha_composite(frame)

    sx0, sy0, sx1, sy1 = x0 + bezel, y0 + bezel, x1 - bezel, y1 - bezel
    inner_r = max(14, outer_radius - bezel + 2)
    _paste_rounded(canvas, screen_img, (sx0, sy0, sx1, sy1), inner_r)

    cam = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(cam)
    cx = (sx0 + sx1) // 2
    cr = max(7, int((sx1 - sx0) * 0.022))
    cy = sy0 + cr + 12
    cd.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=(8, 10, 15, 255), outline=(50, 58, 74, 210), width=2)
    cd.rounded_rectangle([sx0, sy0, sx1, sy1], radius=inner_r, outline=(255, 255, 255, 34), width=2)
    canvas.alpha_composite(cam)


def _draw_header(
    canvas: Image.Image,
    pack_name: str,
    subtitle: str,
    badge: str,
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
) -> None:
    d = ImageDraw.Draw(canvas, "RGBA")
    f_badge = _load_font(19, bold=True)
    f_title = _load_font(46, bold=True)
    f_sub = _load_font(22, bold=False)

    bx, by = 56, 44
    bb = d.textbbox((0, 0), badge, font=f_badge)
    pw = (bb[2] - bb[0]) + 32
    d.rounded_rectangle([bx, by, bx + pw, by + 38], radius=19, fill=_rgba(accent_rgb, 56), outline=_rgba(accent_rgb, 210), width=2)
    d.text((bx + 16, by + 8), badge, fill=(248, 250, 255, 255), font=f_badge)

    sx = CANVAS_W - 56
    for col in reversed(swatches[:5]):
        d.rounded_rectangle([sx - 34, by + 2, sx, by + 36], radius=9, fill=_rgba(col, 255), outline=(255, 255, 255, 130), width=2)
        sx -= 44

    d.text((56, 98), pack_name, fill=(255, 255, 255, 255), font=f_title)
    d.text((56, 154), subtitle, fill=(214, 224, 242, 232), font=f_sub)


def _draw_footer(canvas: Image.Image, idx: int, total: int, accent_rgb: tuple[int, int, int]) -> None:
    d = ImageDraw.Draw(canvas)
    f = _load_font(18, bold=True)
    d.text((56, CANVAS_H - 48), "#Hex Next · Multicolor Custom Art Pack", fill=(210, 220, 238, 195), font=f)
    lbl = f"{idx} / {total}"
    bb = d.textbbox((0, 0), lbl, font=f)
    d.text((CANVAS_W - 56 - (bb[2] - bb[0]), CANVAS_H - 48), lbl, fill=_rgba(_blend(accent_rgb, (255, 255, 255), 0.35), 240), font=f)


def _draw_status_bar(draw: ImageDraw.ImageDraw, width: int, ink: tuple[int, int, int], y: int = 18) -> None:
    draw.text((30, y), "12:45", fill=_rgba(ink, 240), font=_load_font(20, bold=True))
    rx = width - 92
    for i, bh in enumerate((8, 11, 14, 17)):
        draw.rounded_rectangle([rx + i * 7, y + 18 - bh, rx + i * 7 + 4, y + 18], radius=1, fill=_rgba(ink, 230))
    bx = width - 56
    draw.rounded_rectangle([bx, y + 3, bx + 32, y + 18], radius=4, outline=_rgba(ink, 230), width=2)
    draw.rounded_rectangle([bx + 3, y + 6, bx + 25, y + 15], radius=2, fill=_rgba(ink, 235))


def _render_icon_grid_phone(
    backdrop: Image.Image,
    pack_name: str,
    subtitle: str,
    badge: str,
    icons: list[tuple[str, Image.Image]],
    *,
    cols: int,
    round_tiles: bool,
    show_labels: bool,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    slide_idx: int,
    total_slides: int,
) -> Image.Image:
    canvas = backdrop.copy()
    _draw_header(canvas, pack_name, subtitle, badge, accent_rgb, swatches)

    sw, sh = 760, 1020
    screen = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    sd = ImageDraw.Draw(screen)
    _draw_status_bar(sd, sw, ink_rgb)
    sd.text((32, 54), subtitle.split("·")[0].strip(), fill=_rgba(ink_rgb, 245), font=_load_font(26, bold=True))

    gx0, gy0, gx1, gy1 = 24, 96, sw - 24, sh - 24
    sd.rounded_rectangle([gx0, gy0, gx1, gy1], radius=28, fill=_rgba(card_rgb, 242), outline=_rgba(accent_rgb, 130), width=2)

    pad = 18
    inner_w = (gx1 - gx0) - pad * 2
    inner_h = (gy1 - gy0) - pad * 2
    rows = max(1, (len(icons) + cols - 1) // cols)
    cell_w = inner_w / cols
    cell_h = inner_h / rows
    label_h = 22 if show_labels else 0
    icon_sz = max(36, min(int(cell_w - 14), int(cell_h - label_h - 10)))
    f_lbl = _load_font(12, bold=False)

    for i, (name, tile) in enumerate(icons):
        c = i % cols
        r = i // cols
        cx = int(gx0 + pad + c * cell_w + cell_w / 2)
        cy = int(gy0 + pad + r * cell_h + (cell_h - label_h) / 2)
        resized = tile.resize((icon_sz, icon_sz), Image.Resampling.LANCZOS)
        if round_tiles:
            bg_r = icon_sz // 2 + 5
            sd.ellipse([cx - bg_r, cy - bg_r, cx + bg_r, cy + bg_r], fill=_rgba(_blend(card_rgb, accent_rgb, 0.22), 235))
            mask = _rounded_mask((icon_sz, icon_sz), icon_sz // 2)
            screen.paste(resized, (cx - icon_sz // 2, cy - icon_sz // 2), mask)
        else:
            mask = _rounded_mask((icon_sz, icon_sz), max(10, icon_sz // 5))
            screen.paste(resized, (cx - icon_sz // 2, cy - icon_sz // 2), mask)
        if show_labels:
            clean = re.sub(r"^(?:Accessibility|Hx\s+Ai|A11y\s+Settings|Settings|Myfiles|Qs)\s+", "", name, flags=re.IGNORECASE).strip() or name
            short = clean if len(clean) <= 13 else clean[:12] + "…"
            bb = sd.textbbox((0, 0), short, font=f_lbl)
            tw = bb[2] - bb[0]
            sd.text((cx - tw // 2, cy + icon_sz // 2 + 4), short, fill=_rgba(ink_rgb, 205), font=f_lbl)

    px0 = (CANVAS_W - (sw + 30)) // 2
    py0 = 206
    _draw_phone(canvas, screen, (px0, py0, px0 + sw + 30, py0 + sh + 30), accent_rgb, bezel=15, outer_radius=46)
    _draw_footer(canvas, slide_idx, total_slides, accent_rgb)
    return canvas


def render_single_pack(task: tuple[dict[str, Any], dict[str, Any], str, str]) -> dict[str, Any]:
    """Renders all 19 multicolor custom art slides for one theme pack."""
    pack, layout, repo_root_str, out_root_str = task
    repo_root = Path(repo_root_str)
    pack_id = pack["id"]
    pack_name = pack["name"]
    pack_dir = repo_root / "assets" / "themes" / pack_id
    out_dir = Path(out_root_str) / pack_id
    out_dir.mkdir(parents=True, exist_ok=True)

    c = pack["colors"]
    bg_rgb = _hex_to_rgb(c["bg"])
    card_rgb = _hex_to_rgb(c["card"])
    ink_rgb = _hex_to_rgb(c["ink"], (255, 255, 255))
    accent_rgb = _hex_to_rgb(c["accent"], (79, 209, 255))
    second_rgb = _hex_to_rgb(c["second"], (169, 152, 255))
    page_rgb = _hex_to_rgb(c["page"], (244, 247, 252))
    page_card_rgb = _hex_to_rgb(c["pageCard"], (228, 234, 244))
    page_ink_rgb = _hex_to_rgb(c["pageInk"], (16, 21, 34))
    page_accent_rgb = _hex_to_rgb(c["pageAccent"], (0, 106, 138))
    swatches = [accent_rgb, second_rgb, card_rgb, bg_rgb, page_accent_rgb]

    wallpaper = _open_img(pack_dir / "wallpaper.webp")
    card_night = _open_img(pack_dir / "card-night.webp")
    card_day = _open_img(pack_dir / "card.webp")
    settings_bg_night = _open_img(pack_dir / "settings-bg-night.webp")
    settings_bg_day = _open_img(pack_dir / "settings-bg.webp")
    settings_hdr_night = _open_img(pack_dir / "settings-header-night.webp")
    settings_hdr_day = _open_img(pack_dir / "settings-header.webp")
    kb_night = _open_img(pack_dir / "keyboard-night.webp")
    kb_day = _open_img(pack_dir / "keyboard.webp")
    dial_night = _open_img(pack_dir / "dialpad-night.webp")
    dial_day = _open_img(pack_dir / "dialpad.webp")
    # Strictly use MULTICOLOR atlas only (skip signature & accent looks per spec)
    multicolor_atlas = _open_img(pack_dir / "look-multicolor.webp")
    parts_img = _open_img(pack_dir / "parts.webp")

    atlas_dims = layout.get("atlas", [720, 1746])
    parts_by_k = {p["k"]: p for p in layout.get("parts", [])}

    def get_icons(k: str) -> list[tuple[str, Image.Image]]:
        if multicolor_atlas is None or k not in parts_by_k:
            return []
        return _slice_atlas_all(multicolor_atlas, parts_by_k[k], atlas_dims)

    settings_icons = get_icons("settingsicon")
    myfiles_icons = get_icons("myfilesicon")
    qs_icons = get_icons("qsglyph")
    power_icons = get_icons("powermenu")
    navbar_icons = get_icons("navbar")
    appinfo_icons = get_icons("appinfo")
    lock_icons = get_icons("lockscreen")

    sheet_meta = layout.get("sheet", ["parts.webp", 8, 7])
    modes = {m["k"]: m for m in layout.get("modes", [])}

    def slice_mode(mode_key: str, field: str, span: int = 1) -> list[tuple[str, Image.Image]]:
        out: list[tuple[str, Image.Image]] = []
        if parts_img is None or mode_key not in modes:
            return out
        for lbl, col, row in modes[mode_key].get(field, []):
            im = _slice_parts(parts_img, sheet_meta, int(col), int(row), span_cols=span)
            if im is not None:
                out.append((str(lbl), im))
        return out

    sw_night = slice_mode("night", "switches", 2)
    sw_day = slice_mode("day", "switches", 2)
    ctrl_night = slice_mode("night", "controls", 1)
    ctrl_day = slice_mode("day", "controls", 1)
    dial_btn_night = slice_mode("night", "dial", 1)
    dial_btn_day = slice_mode("day", "dial", 1)

    backdrop = _make_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    total_slides = 19
    slides_meta: list[dict[str, str]] = []

    def emit(canvas: Image.Image, stem: str, caption: str, force_png: bool = False) -> None:
        fname = _save_highest_quality(canvas, out_dir, stem, force_png=force_png)
        slides_meta.append({"file": fname, "caption": caption})

    # Slide 1: Hero Lock Screen + Wallpaper + Notification Art + Fingerprint
    c1 = backdrop.copy()
    _draw_header(c1, pack_name, "Lock Screen · Full-Bleed Wallpaper · Notification & Fingerprint Art", "HEX NEXT · THEME PACK", accent_rgb, swatches)
    sw, sh = 500, 1020
    scr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        scr.paste(ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS), (0, 0))
    grad = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for yy in range(250):
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, int(115 * (1.0 - yy / 250.0))))
    for yy in range(sh - 320, sh):
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, int(140 * ((yy - (sh - 320)) / 320.0))))
    scr = Image.alpha_composite(scr, grad)
    sd = ImageDraw.Draw(scr)
    _draw_status_bar(sd, sw, (255, 255, 255))
    f_clk = _load_font(104, bold=True)
    cb = sd.textbbox((0, 0), "12:45", font=f_clk)
    cx = (sw - (cb[2] - cb[0])) // 2
    sd.text((cx + 2, 114), "12:45", fill=(0, 0, 0, 110), font=f_clk)
    sd.text((cx, 110), "12:45", fill=_rgba(_blend(accent_rgb, (255, 255, 255), 0.55), 250), font=f_clk)
    f_dt = _load_font(22, bold=True)
    db = sd.textbbox((0, 0), "Sat, Dec 5  ·  #Hex Next", font=f_dt)
    sd.text(((sw - (db[2] - db[0])) // 2, 232), "Sat, Dec 5  ·  #Hex Next", fill=(248, 250, 255, 235), font=f_dt)
    notif = card_night or card_day
    if notif is not None:
        _paste_rounded(scr, notif, (26, sh - 350, sw - 26, sh - 160), 26)
        sd.rounded_rectangle([26, sh - 350, sw - 26, sh - 160], radius=26, outline=_rgba(accent_rgb, 215), width=3)
    if lock_icons:
        fp = lock_icons[0][1].resize((86, 86), Image.Resampling.LANCZOS)
        fp_mask = _rounded_mask((86, 86), 43)
        scr.paste(fp, ((sw - 86) // 2, sh - 128), fp_mask)
    px0 = (CANVAS_W - (sw + 30)) // 2
    _draw_phone(c1, scr, (px0, 210, px0 + sw + 30, 210 + sh + 30), accent_rgb)
    _draw_footer(c1, 1, total_slides, accent_rgb)
    emit(c1, "01-lockscreen-hero", f"{pack_name} — Lock Screen, Wallpaper & Custom Fingerprint Art")

    # Slide 2: Clean Full-Bleed Wallpaper Showcase + Dual-Mode Palette Bar
    c2 = backdrop.copy()
    _draw_header(c2, pack_name, "Full-Bleed Pack Wallpaper · Dual-Mode Dark & Light Palette", "WALLPAPER & PALETTE", accent_rgb, swatches)
    wp_scr = ImageOps.fit(wallpaper, (500, 920), method=Image.Resampling.LANCZOS) if wallpaper is not None else Image.new("RGBA", (500, 920), _rgba(bg_rgb, 255))
    _draw_phone(c2, wp_scr, ((CANVAS_W - 530) // 2, 206, (CANVAS_W + 530) // 2, 206 + 950), accent_rgb)
    d2 = ImageDraw.Draw(c2)
    d2.rounded_rectangle([76, 1184, CANVAS_W - 76, 1284], radius=24, fill=_rgba(card_rgb, 235), outline=_rgba(accent_rgb, 150), width=2)
    pal_items = [
        ("Dark BG", bg_rgb, c["bg"]),
        ("Dark Card", card_rgb, c["card"]),
        ("Accent", accent_rgb, c["accent"]),
        ("Second", second_rgb, c["second"]),
        ("Light Page", page_rgb, c["page"]),
        ("Light Acc", page_accent_rgb, c["pageAccent"]),
    ]
    step = (CANVAS_W - 180) // len(pal_items)
    for i, (lbl, rgb, hx) in enumerate(pal_items):
        px = 98 + i * step
        d2.rounded_rectangle([px, 1204, px + 36, 1240], radius=10, fill=_rgba(rgb, 255), outline=(255, 255, 255, 110), width=2)
        d2.text((px + 44, 1202), lbl, fill=(245, 248, 255, 235), font=_load_font(14, bold=True))
        d2.text((px + 44, 1222), hx.upper(), fill=(195, 208, 230, 215), font=_load_font(13, bold=False))
    _draw_footer(c2, 2, total_slides, accent_rgb)
    emit(c2, "02-wallpaper-palette", f"{pack_name} — Full-Bleed Wallpaper & Dual-Mode Color Tokens")

    # Slide 3: Quick Panel (Dark Mode) with Multicolor Tiles + Brightness Bar + Notification Art
    c3 = backdrop.copy()
    _draw_header(c3, pack_name, "Quick Panel Multicolor Tiles · Brightness Bar · Notification Card", "QUICK PANEL", accent_rgb, swatches)
    sw, sh = 500, 1020
    qscr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        qscr = Image.alpha_composite(
            ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=24)),
            Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 200)),
        )
    qd = ImageDraw.Draw(qscr)
    _draw_status_bar(qd, sw, ink_rgb)
    qd.text((28, 62), "12:45", fill=_rgba(ink_rgb, 250), font=_load_font(34, bold=True))
    qd.rounded_rectangle([22, 120, sw - 22, 466], radius=28, fill=_rgba(card_rgb, 232), outline=_rgba(accent_rgb, 130), width=2)
    sample_qs = [qs_icons[i][1] for i in range(0, len(qs_icons), max(1, len(qs_icons) // 12))][:12]
    for idx in range(12):
        col, row = idx % 4, idx // 4
        cx = 22 + 20 + col * 108 + 54
        cy = 120 + 20 + row * 108 + 54
        on = idx in {0, 1, 2, 4, 5, 7, 9, 10}
        fill = _rgba(accent_rgb if idx % 2 == 0 else second_rgb, 235) if on else _rgba(_blend(card_rgb, ink_rgb, 0.14), 220)
        qd.ellipse([cx - 38, cy - 38, cx + 38, cy + 38], fill=fill)
        if idx < len(sample_qs):
            im = sample_qs[idx].resize((50, 50), Image.Resampling.LANCZOS)
            qscr.paste(im, (cx - 25, cy - 25), _rounded_mask((50, 50), 25))
    qd.rounded_rectangle([22, 488, sw - 22, 548], radius=30, fill=_rgba(card_rgb, 232), outline=_rgba(accent_rgb, 130), width=2)
    qd.rounded_rectangle([34, 500, sw - 110, 536], radius=18, fill=_rgba(accent_rgb, 240))
    qd.text((52, 508), "Brightness · Pack Accent", fill=(10, 14, 22, 235), font=_load_font(16, bold=True))
    if card_night is not None:
        _paste_rounded(qscr, card_night, (22, 574, sw - 22, 760), 26)
        qd.rounded_rectangle([22, 574, sw - 22, 760], radius=26, outline=_rgba(accent_rgb, 210), width=3)
    if card_day is not None:
        _paste_rounded(qscr, card_day, (22, 784, sw - 22, 970), 26)
        qd.rounded_rectangle([22, 784, sw - 22, 970], radius=26, outline=_rgba(second_rgb, 210), width=3)
    _draw_phone(c3, qscr, ((CANVAS_W - 530) // 2, 210, (CANVAS_W + 530) // 2, 210 + 1050), accent_rgb)
    _draw_footer(c3, 3, total_slides, accent_rgb)
    emit(c3, "03-quick-panel-dark", f"{pack_name} — Quick Panel Multicolor Tiles & Notification Cards")

    # Slide 4: Full-Detail Dark & Light Notification Card Art Showcase
    c4 = backdrop.copy()
    _draw_header(c4, pack_name, "Full-Width Notification Card Artwork · Dark & Light Mode", "NOTIFICATION ART", accent_rgb, swatches)
    d4 = ImageDraw.Draw(c4)
    if card_night is not None:
        d4.text((66, 228), "DARK MODE NOTIFICATION BANNER", fill=_rgba(accent_rgb, 245), font=_load_font(20, bold=True))
        _paste_rounded(c4, card_night, (66, 264, CANVAS_W - 66, 686), 34)
        d4.rounded_rectangle([66, 264, CANVAS_W - 66, 686], radius=34, outline=_rgba(accent_rgb, 215), width=4)
    if card_day is not None:
        d4.text((66, 734), "LIGHT MODE NOTIFICATION BANNER", fill=_rgba(second_rgb, 245), font=_load_font(20, bold=True))
        _paste_rounded(c4, card_day, (66, 770, CANVAS_W - 66, 1192), 34)
        d4.rounded_rectangle([66, 770, CANVAS_W - 66, 1192], radius=34, outline=_rgba(second_rgb, 215), width=4)
    _draw_footer(c4, 4, total_slides, accent_rgb)
    emit(c4, "04-notification-cards", f"{pack_name} — Dark & Light Notification Card Banner Artwork")

    # Helper for Settings Phone (Slide 5 Dark & Slide 6 Light)
    def build_settings_slide(dark: bool, slide_num: int) -> Image.Image:
        canvas = backdrop.copy()
        mode_lbl = "Dark Mode" if dark else "Light Mode"
        _draw_header(canvas, pack_name, f"Settings Dashboard ({mode_lbl}) · Pack Background, Header & Icons", f"SETTINGS · {mode_lbl.upper()}", accent_rgb if dark else second_rgb, swatches)
        sw, sh = 500, 1020
        s_bg = bg_rgb if dark else page_rgb
        s_card = card_rgb if dark else page_card_rgb
        s_ink = ink_rgb if dark else page_ink_rgb
        s_acc = accent_rgb if dark else page_accent_rgb
        s_bg_img = settings_bg_night if dark else settings_bg_day
        s_hdr_img = settings_hdr_night if dark else settings_hdr_day
        s_switches = sw_night if dark else sw_day

        scr = Image.new("RGBA", (sw, sh), _rgba(s_bg, 255))
        if s_bg_img is not None:
            scr = Image.alpha_composite(
                ImageOps.fit(s_bg_img, (sw, sh), method=Image.Resampling.LANCZOS),
                Image.new("RGBA", (sw, sh), _rgba(s_bg, 95 if dark else 75)),
            )
        sd = ImageDraw.Draw(scr)
        _draw_status_bar(sd, sw, s_ink)
        if s_hdr_img is not None:
            _paste_rounded(scr, s_hdr_img, (20, 56, sw - 20, 214), 26)
            sd.rounded_rectangle([20, 56, sw - 20, 214], radius=26, outline=_rgba(s_acc, 185), width=3)
            sd.text((40, 152), "Settings", fill=(255, 255, 255, 250) if dark else _rgba(s_ink, 250), font=_load_font(40, bold=True))
        else:
            sd.text((34, 108), "Settings", fill=_rgba(s_ink, 255), font=_load_font(46, bold=True))

        sd.rounded_rectangle([20, 232, sw - 20, 774], radius=28, fill=_rgba(s_card, 226), outline=_rgba(s_acc, 165), width=2)
        prefs = ["Connections", "Notifications", "Display", "Wallpaper", "Lock screen", "Device care", "Battery", "Themes"]
        picked: list[tuple[str, Image.Image]] = []
        used = set()
        for pref in prefs:
            for lbl, im in settings_icons:
                if pref.lower() in lbl.lower() and lbl not in used:
                    picked.append((lbl, im))
                    used.add(lbl)
                    break
        for lbl, im in settings_icons:
            if len(picked) >= 8:
                break
            if lbl not in used:
                picked.append((lbl, im))
                used.add(lbl)
        ry = 250
        for idx, (lbl, im) in enumerate(picked[:8]):
            res = im.resize((48, 48), Image.Resampling.LANCZOS)
            scr.paste(res, (38, ry), _rounded_mask((48, 48), 14))
            sd.text((102, ry + 11), lbl[:22], fill=_rgba(s_ink, 245), font=_load_font(21, bold=True))
            if idx < len(picked) - 1:
                sd.line([(102, ry + 56), (sw - 40, ry + 56)], fill=_rgba(s_ink, 30), width=1)
            ry += 64

        sd.rounded_rectangle([20, 792, sw - 20, sh - 24], radius=28, fill=_rgba(s_card, 232), outline=_rgba(s_acc, 160), width=2)
        sy = 814
        for lbl, sw_im in s_switches[:3]:
            sd.text((38, sy + 12), f"Switch · {lbl}", fill=_rgba(s_ink, 240), font=_load_font(19, bold=True))
            scr.alpha_composite(sw_im.resize((96, 48), Image.Resampling.LANCZOS), (sw - 134, sy))
            sy += 58

        _draw_phone(canvas, scr, ((CANVAS_W - 530) // 2, 210, (CANVAS_W + 530) // 2, 210 + 1050), s_acc)
        _draw_footer(canvas, slide_num, total_slides, accent_rgb)
        return canvas

    emit(build_settings_slide(True, 5), "05-settings-dark", f"{pack_name} — Settings Dashboard (Dark Mode) & Multicolor Icons")
    emit(build_settings_slide(False, 6), "06-settings-light", f"{pack_name} — Settings Dashboard (Light Mode) & Multicolor Icons")

    # Slide 7: Settings Backgrounds & Collapsing Headers Showcase (Dark & Light)
    c7 = backdrop.copy()
    _draw_header(c7, pack_name, "Settings Backgrounds & Collapsing Header Banners (Dark & Light)", "SETTINGS ARTWORK", accent_rgb, swatches)
    d7 = ImageDraw.Draw(c7)
    if settings_bg_night is not None:
        _draw_phone(c7, ImageOps.fit(settings_bg_night, (410, 680), method=Image.Resampling.LANCZOS), (82, 216, 82 + 436, 216 + 706), accent_rgb, bezel=13, outer_radius=42)
    if settings_bg_day is not None:
        _draw_phone(c7, ImageOps.fit(settings_bg_day, (410, 680), method=Image.Resampling.LANCZOS), (CANVAS_W - 82 - 436, 216, CANVAS_W - 82, 216 + 706), second_rgb, bezel=13, outer_radius=42)
    if settings_hdr_night is not None:
        _paste_rounded(c7, settings_hdr_night, (82, 956, CANVAS_W // 2 - 14, 1110), 22)
        d7.rounded_rectangle([82, 956, CANVAS_W // 2 - 14, 1110], radius=22, outline=_rgba(accent_rgb, 195), width=3)
        d7.text((92, 1122), "Dark Collapsing Header", fill=(230, 238, 250, 225), font=_load_font(18, bold=True))
    if settings_hdr_day is not None:
        _paste_rounded(c7, settings_hdr_day, (CANVAS_W // 2 + 14, 956, CANVAS_W - 82, 1110), 22)
        d7.rounded_rectangle([CANVAS_W // 2 + 14, 956, CANVAS_W - 82, 1110], radius=22, outline=_rgba(second_rgb, 195), width=3)
        d7.text((CANVAS_W // 2 + 24, 1122), "Light Collapsing Header", fill=(230, 238, 250, 225), font=_load_font(18, bold=True))
    _draw_footer(c7, 7, total_slides, accent_rgb)
    emit(c7, "07-settings-backgrounds-headers", f"{pack_name} — Settings Light/Dark Backgrounds & Collapsing Headers")

    # Slide 8: Samsung Keyboard (Dark & Light) on Dual Galaxy Phones
    c8 = backdrop.copy()
    _draw_header(c8, pack_name, "Samsung Keyboard Custom Skins · Dark & Light Mode", "SAMSUNG KEYBOARD", accent_rgb, swatches)
    for idx, (kb_im, dark_mode, x_pos, rim) in enumerate([(kb_night, True, 64, accent_rgb), (kb_day, False, CANVAS_W - 64 - 456, second_rgb)]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        s_card = card_rgb if dark_mode else page_card_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        kd = ImageDraw.Draw(scr)
        _draw_status_bar(kd, 430, s_ink)
        kd.text((24, 62), "Messages", fill=_rgba(s_ink, 245), font=_load_font(30, bold=True))
        kd.rounded_rectangle([24, 126, 350, 206], radius=22, fill=_rgba(s_card, 235))
        kd.text((42, 152), f"{pack_name} keyboard looks crisp!", fill=_rgba(s_ink, 235), font=_load_font(18, bold=False))
        kd.rounded_rectangle([90, 228, 406, 308], radius=22, fill=_rgba(rim, 235))
        kd.text((110, 254), "Dark + Light skins included", fill=(10, 14, 22, 240), font=_load_font(18, bold=True))
        kd.text((24, 490), "DARK SKIN" if dark_mode else "LIGHT SKIN", fill=_rgba(rim, 240), font=_load_font(16, bold=True))
        if kb_im is not None:
            _paste_rounded(scr, kb_im, (14, 520, 416, 862), 22)
        _draw_phone(c8, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c8, 8, total_slides, accent_rgb)
    emit(c8, "08-keyboard-dark-light", f"{pack_name} — Samsung Keyboard Artwork (Dark & Light Mode)")

    # Slide 9: Phone Dialer Keypad & Action Buttons (Dark & Light) on Dual Galaxy Phones
    c9 = backdrop.copy()
    _draw_header(c9, pack_name, "Phone Dialer Keypad & Custom Action Buttons · Dark & Light Mode", "PHONE DIALER ART", accent_rgb, swatches)
    for idx, (dp_im, btns, dark_mode, x_pos, rim) in enumerate([
        (dial_night, dial_btn_night, True, 64, accent_rgb),
        (dial_day, dial_btn_day, False, CANVAS_W - 64 - 456, second_rgb),
    ]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        dd = ImageDraw.Draw(scr)
        _draw_status_bar(dd, 430, s_ink)
        dd.text((26, 68), "Phone", fill=_rgba(s_ink, 245), font=_load_font(30, bold=True))
        dd.text((92, 134), "555-0199", fill=_rgba(rim, 255), font=_load_font(44, bold=True))
        if dp_im is not None:
            _paste_rounded(scr, dp_im, (18, 210, 412, 720), 26)
            dd.rounded_rectangle([18, 210, 412, 720], radius=26, outline=_rgba(rim, 160), width=2)
        row_btns = btns[:5]
        step_b = (430 - 36) // max(1, len(row_btns))
        for bi, (_, bim) in enumerate(row_btns):
            bx = 18 + bi * step_b + (step_b - 64) // 2
            scr.paste(bim.resize((64, 64), Image.Resampling.LANCZOS), (bx, 762), _rounded_mask((64, 64), 18))
        _draw_phone(c9, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c9, 9, total_slides, accent_rgb)
    emit(c9, "09-dialer-dark-light", f"{pack_name} — Phone Dialer Keypad & Custom Call Controls")

    # Slide 10: Switches, Checkboxes & Radio Controls (Dark & Light)
    c10 = backdrop.copy()
    _draw_header(c10, pack_name, "Custom Switches, Checkboxes & Radio Controls · Dark & Light Mode", "ONE UI CONTROLS", accent_rgb, swatches)
    for idx, (sws, ctrls, dark_mode, x_pos, rim) in enumerate([
        (sw_night, ctrl_night, True, 64, accent_rgb),
        (sw_day, ctrl_day, False, CANVAS_W - 64 - 456, second_rgb),
    ]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_card = card_rgb if dark_mode else page_card_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        cd = ImageDraw.Draw(scr)
        _draw_status_bar(cd, 430, s_ink)
        cd.text((24, 64), "Dark Controls" if dark_mode else "Light Controls", fill=_rgba(s_ink, 250), font=_load_font(28, bold=True))
        cd.rounded_rectangle([18, 120, 412, 370], radius=24, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        sy = 144
        for lbl, im in sws[:3]:
            cd.text((38, sy + 14), f"Switch · {lbl}", fill=_rgba(s_ink, 240), font=_load_font(20, bold=True))
            scr.alpha_composite(im.resize((112, 56), Image.Resampling.LANCZOS), (274, sy))
            sy += 72
        cd.rounded_rectangle([18, 396, 412, 850], radius=24, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        cd.text((38, 418), "Checkboxes & Radio States", fill=_rgba(rim, 245), font=_load_font(18, bold=True))
        for ci, (_, cim) in enumerate(ctrls[:12]):
            cc, cr = ci % 4, ci // 4
            cx = 44 + cc * 92
            cy = 468 + cr * 116
            scr.alpha_composite(cim.resize((72, 72), Image.Resampling.LANCZOS), (cx, cy))
        _draw_phone(c10, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c10, 10, total_slides, accent_rgb)
    emit(c10, "10-switches-controls", f"{pack_name} — Dark & Light Switches, Checkboxes & Radio Controls", force_png=True)

    # Slides 11–12: ALL 54 Multicolor Settings Icons
    mid_set = (len(settings_icons) + 1) // 2
    emit(
        _render_icon_grid_phone(
            backdrop, pack_name, f"Multicolor Settings Icons (1–{mid_set} of {len(settings_icons)})",
            "MULTICOLOR SETTINGS ICONS", settings_icons[:mid_set],
            cols=4, round_tiles=False, show_labels=True,
            bg_rgb=bg_rgb, card_rgb=card_rgb, ink_rgb=ink_rgb, accent_rgb=accent_rgb, swatches=swatches,
            slide_idx=11, total_slides=total_slides,
        ),
        "11-settings-icons-1", f"{pack_name} — Multicolor Settings Icons (Part 1 of 2)", force_png=True,
    )
    emit(
        _render_icon_grid_phone(
            backdrop, pack_name, f"Multicolor Settings Icons ({mid_set + 1}–{len(settings_icons)} of {len(settings_icons)})",
            "MULTICOLOR SETTINGS ICONS", settings_icons[mid_set:],
            cols=4, round_tiles=False, show_labels=True,
            bg_rgb=bg_rgb, card_rgb=card_rgb, ink_rgb=ink_rgb, accent_rgb=accent_rgb, swatches=swatches,
            slide_idx=12, total_slides=total_slides,
        ),
        "12-settings-icons-2", f"{pack_name} — Multicolor Settings Icons (Part 2 of 2)", force_png=True,
    )

    # Slides 13–14: ALL 42 Multicolor My Files Icons
    mid_mf = (len(myfiles_icons) + 1) // 2
    emit(
        _render_icon_grid_phone(
            backdrop, pack_name, f"Multicolor My Files Icons (1–{mid_mf} of {len(myfiles_icons)})",
            "MULTICOLOR MY FILES ICONS", myfiles_icons[:mid_mf],
            cols=4, round_tiles=False, show_labels=True,
            bg_rgb=bg_rgb, card_rgb=card_rgb, ink_rgb=ink_rgb, accent_rgb=accent_rgb, swatches=swatches,
            slide_idx=13, total_slides=total_slides,
        ),
        "13-myfiles-icons-1", f"{pack_name} — Multicolor My Files Icons (Part 1 of 2)", force_png=True,
    )
    emit(
        _render_icon_grid_phone(
            backdrop, pack_name, f"Multicolor My Files Icons ({mid_mf + 1}–{len(myfiles_icons)} of {len(myfiles_icons)})",
            "MULTICOLOR MY FILES ICONS", myfiles_icons[mid_mf:],
            cols=4, round_tiles=False, show_labels=True,
            bg_rgb=bg_rgb, card_rgb=card_rgb, ink_rgb=ink_rgb, accent_rgb=accent_rgb, swatches=swatches,
            slide_idx=14, total_slides=total_slides,
        ),
        "14-myfiles-icons-2", f"{pack_name} — Multicolor My Files Icons (Part 2 of 2)", force_png=True,
    )

    # Slides 15–17: ALL 129 Multicolor Quick Panel Glyphs
    q_chunk = (len(qs_icons) + 2) // 3
    for q_idx in range(3):
        start_i = q_idx * q_chunk
        end_i = min(len(qs_icons), (q_idx + 1) * q_chunk)
        emit(
            _render_icon_grid_phone(
                backdrop, pack_name, f"Multicolor Quick Panel Glyphs ({start_i + 1}–{end_i} of {len(qs_icons)})",
                f"QUICK PANEL GLYPHS · {q_idx + 1}/3", qs_icons[start_i:end_i],
                cols=6, round_tiles=True, show_labels=False,
                bg_rgb=bg_rgb, card_rgb=card_rgb, ink_rgb=ink_rgb, accent_rgb=accent_rgb, swatches=swatches,
                slide_idx=15 + q_idx, total_slides=total_slides,
            ),
            f"{15 + q_idx}-qs-glyphs-{q_idx + 1}",
            f"{pack_name} — Multicolor Quick Panel Glyphs (Part {q_idx + 1} of 3)",
            force_png=True,
        )

    # Slide 18: Multicolor Power Menu, Navigation Bar & App Info Buttons
    c18 = backdrop.copy()
    _draw_header(c18, pack_name, "Multicolor Power Menu · Navigation Bar · App Info Action Icons", "SYSTEM ACTIONS & NAV", accent_rgb, swatches)
    sw, sh = 760, 1020
    s18 = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    d18 = ImageDraw.Draw(s18)
    _draw_status_bar(d18, sw, ink_rgb)
    sections_18 = [
        ("Power Menu Icons", power_icons, 78, 300, 4, 88),
        ("Navigation Bar & Gesture Hints", navbar_icons, 336, 624, 6, 72),
        ("App Info Action Buttons", appinfo_icons, 660, 984, 5, 80),
    ]
    for title_s, items_s, y0, y1, n_cols, sz in sections_18:
        d18.rounded_rectangle([24, y0, sw - 24, y1], radius=26, fill=_rgba(card_rgb, 240), outline=_rgba(accent_rgb, 140), width=2)
        d18.text((44, y0 + 18), f"{title_s} ({len(items_s)})", fill=_rgba(accent_rgb, 245), font=_load_font(22, bold=True))
        cw = (sw - 88) / n_cols
        for ii, (_, im) in enumerate(items_s[: n_cols * 2]):
            cc, cr = ii % n_cols, ii // n_cols
            ix = int(44 + cc * cw + (cw - sz) / 2)
            iy = y0 + 58 + cr * (sz + 18)
            if iy + sz <= y1 - 8:
                s18.paste(im.resize((sz, sz), Image.Resampling.LANCZOS), (ix, iy), _rounded_mask((sz, sz), 18))
    _draw_phone(c18, s18, ((CANVAS_W - 790) // 2, 206, (CANVAS_W + 790) // 2, 206 + 1050), accent_rgb, bezel=15, outer_radius=46)
    _draw_footer(c18, 18, total_slides, accent_rgb)
    emit(c18, "18-power-nav-appinfo", f"{pack_name} — Multicolor Power Menu, Navigation Bar & App Info Icons", force_png=True)

    # Slide 19: Lock Screen & Fingerprint Sensor Custom Art + Full Pack Inventory
    c19 = backdrop.copy()
    _draw_header(c19, pack_name, "Multicolor Lock Screen & Fingerprint Art · Complete Pack Summary", "LOCK SCREEN & OVERVIEW", accent_rgb, swatches)
    sw, sh = 760, 1020
    s19 = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    d19 = ImageDraw.Draw(s19)
    _draw_status_bar(d19, sw, ink_rgb)
    d19.rounded_rectangle([24, 72, sw - 24, 468], radius=28, fill=_rgba(card_rgb, 240), outline=_rgba(accent_rgb, 175), width=3)
    d19.text((48, 96), "Lock Screen & Fingerprint Custom Art", fill=_rgba(accent_rgb, 250), font=_load_font(26, bold=True))
    if lock_icons:
        col_w = (sw - 96) // len(lock_icons)
        for li, (lbl, lim) in enumerate(lock_icons):
            lx = 48 + li * col_w + (col_w - 170) // 2
            s19.paste(lim.resize((170, 170), Image.Resampling.LANCZOS), (lx, 156), _rounded_mask((170, 170), 34))
            bb = d19.textbbox((0, 0), lbl, font=_load_font(18, bold=True))
            d19.text((lx + (170 - (bb[2] - bb[0])) // 2, 344), lbl, fill=_rgba(ink_rgb, 240), font=_load_font(18, bold=True))

    d19.rounded_rectangle([24, 496, sw - 24, sh - 28], radius=28, fill=_rgba(card_rgb, 240), outline=_rgba(second_rgb, 165), width=2)
    d19.text((48, 522), f"Inside {pack_name} (#Hex Next 3.0)", fill=_rgba(second_rgb, 250), font=_load_font(26, bold=True))
    summary_rows = [
        f"• {len(settings_icons)} Multicolor Settings Icons + Light & Dark Backgrounds & Headers",
        f"• {len(myfiles_icons)} Multicolor My Files Icons",
        f"• {len(qs_icons)} Multicolor Quick Panel Tile Glyphs",
        f"• {len(power_icons)} Power Menu · {len(navbar_icons)} Navigation Bar · {len(appinfo_icons)} App Info Icons",
        f"• {len(lock_icons)} Lock Screen & Fingerprint Sensor Icons",
        "• Light & Dark Notification Cards, Samsung Keyboard & Phone Dialer Art",
        "• Full-Bleed Wallpaper + Dual-Mode Dark & Light One UI Palette",
    ]
    ry = 576
    for row_txt in summary_rows:
        d19.text((48, ry), row_txt, fill=_rgba(ink_rgb, 238), font=_load_font(20, bold=False))
        ry += 54
    _draw_phone(c19, s19, ((CANVAS_W - 790) // 2, 206, (CANVAS_W + 790) // 2, 206 + 1050), accent_rgb, bezel=15, outer_radius=46)
    _draw_footer(c19, 19, total_slides, accent_rgb)
    emit(c19, "19-lockscreen-fingerprint", f"{pack_name} — Lock Screen, Fingerprint Art & Full Pack Summary", force_png=True)

    surfaces = ["Full-Bleed Wallpaper"]
    if card_night or card_day:
        surfaces.append("Light & Dark Notification Cards")
    if settings_bg_night or settings_hdr_night:
        surfaces.append("Settings Backgrounds & Collapsing Headers")
    if kb_night or kb_day:
        surfaces.append("Samsung Keyboard (Light & Dark)")
    if dial_night or dial_day:
        surfaces.append("Phone Dialer Keypad & Action Buttons")

    part_counts = [
        {"key": p["k"], "label": p["label"], "count": len(p.get("names") or [])}
        for p in layout.get("parts", [])
    ]

    return {
        "id": pack_id,
        "name": pack_name,
        "colors": c,
        "slides": slides_meta,
        "surfaces": surfaces,
        "partCounts": part_counts,
    }


def load_site_manifest(repo_root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    order = json.loads((repo_root / "tools" / "themes.json").read_text(encoding="utf-8")).get("order", [])
    html_text = (repo_root / "index.html").read_text(encoding="utf-8")
    m = re.search(
        r'<script\s+[^>]*id=["\']themes-data["\'][^>]*>(.*?)</script>',
        html_text,
        re.S | re.IGNORECASE,
    )
    if not m:
        raise RuntimeError("index.html is missing #themes-data manifest")
    manifest = json.loads(m.group(1))
    layouts = manifest["layouts"]
    by_id = {t["id"]: t for t in manifest["themes"]}
    packs = []
    for pid in order:
        meta = by_id.get(pid)
        if meta:
            packs.append({"id": pid, "name": meta["name"], "colors": meta["c"], "l": meta.get("l", 0)})
    return packs, layouts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--out", type=Path, default=BOT_DIR / "previews")
    parser.add_argument("--only", default="", help="Optional comma-separated pack IDs to render")
    parser.add_argument("--workers", type=int, default=max(1, min(8, (os.cpu_count() or 2))))
    args = parser.parse_args(argv)

    packs, layouts = load_site_manifest(args.repo_root)
    if args.only.strip():
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        packs = [p for p in packs if p["id"] in wanted]

    args.out.mkdir(parents=True, exist_ok=True)
    tasks = [(p, layouts[p["l"]], str(args.repo_root), str(args.out)) for p in packs]

    if args.workers <= 1 or len(tasks) <= 1:
        results = [render_single_pack(t) for t in tasks]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(render_single_pack, tasks))

    catalog = {
        "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "totalPacks": len(results),
        "playBadgePath": "hex-next-bot/assets/google-play-badge.png",
        "packs": results,
    }
    (args.out / "catalog.json").write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_bytes = sum(f.stat().st_size for f in args.out.rglob("*") if f.is_file())
    print(f"Rendered {len(results)} packs ({sum(len(r['slides']) for r in results)} slides), {total_bytes / (1024 * 1024):.1f} MB total.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
