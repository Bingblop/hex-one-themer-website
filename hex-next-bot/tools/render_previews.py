#!/usr/bin/env python3
"""Parallel high-resolution phone-mockup preview renderer for the #Hex Next Devvit bot.

Generates 14 crisp phone-frame custom artwork slides per theme pack covering every artwork surface:
- Lock screen hero with clock art, wallpaper, notification card & fingerprint art
- Dual-mode wallpaper & palette, Quick Panel with pack-art brightness/volume bars
- Dark & Light Settings dashboards, Settings backgrounds & collapsing headers
- Samsung Keyboard (Dark & Light), Phone Dialer with custom keypad keys & call controls
- Custom pack switches, One UI switches with pack art, volume/brightness bars & controls
- 2-up close-up icon showcase slides pairing Frameless & Framed (Unique) and Frameless & Framed
  (Universal) with 24 curated cross-One-UI icons per panel (Settings, Galaxy AI, Accessibility,
  My Files, Power Menu & App Info) plus full per-pack icon counts in the header
- Close-up Quick Panel glyphs, Status Bar icons, Navigation Bar, and Lock Screen PIN + Pattern previews
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import io
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

BOT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BOT_DIR.parent

CANVAS_W = 1080
CANVAS_H = 1350
PNG_SIZE_CAP_BYTES = 560 * 1024  # Keeps 50 packs x 19 slides comfortably under GitHub Pages' 1 GB limit

DIAL_KEYS: list[tuple[str, str]] = [
    ("1", ""), ("2", "ABC"), ("3", "DEF"),
    ("4", "GHI"), ("5", "JKL"), ("6", "MNO"),
    ("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ"),
    ("*", ""), ("0", "+"), ("#", ""),
]

PIN_KEYS: list[tuple[str, str]] = [
    ("1", ""), ("2", "ABC"), ("3", "DEF"),
    ("4", "GHI"), ("5", "JKL"), ("6", "MNO"),
    ("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ"),
    ("", ""), ("0", ""), ("OK", ""),
]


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


def _rel_luminance(rgb: tuple[int, int, int]) -> float:
    def ch(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def _contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la = _rel_luminance(a)
    lb = _rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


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
    r, g, b, a = fitted.split()
    a = ImageChops.multiply(a, mask)
    base.alpha_composite(Image.merge("RGBA", (r, g, b, a)), (x0, y0))


def _alpha_paste_clipped(
    base: Image.Image,
    img: Image.Image,
    xy: tuple[int, int],
    radius: int | None = None,
) -> None:
    """Alpha-composites an RGBA image onto `base` while preserving its own transparency."""
    rgba = img.convert("RGBA")
    if radius is not None and radius > 0:
        clip = _rounded_mask(rgba.size, radius)
        r, g, b, a = rgba.split()
        a = ImageChops.multiply(a, clip)
        rgba = Image.merge("RGBA", (r, g, b, a))
    base.alpha_composite(rgba, xy)


def _strip_baked_bg(
    tile: Image.Image,
    expected_bg: tuple[int, int, int] | None = None,
    *,
    tol_hard: float = 20.0,
    tol_soft: float = 48.0,
) -> Image.Image:
    """Removes opaque solid-color sprite-sheet tile backing via border-connected flood-fill."""
    rgba = tile.convert("RGBA")
    a_min, _ = rgba.getchannel("A").getextrema()
    if a_min < 245:
        return rgba

    w, h = rgba.size
    if w < 4 or h < 4:
        return rgba

    px = list(rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data") else rgba.getdata())

    def rgb_dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
        dr = c1[0] - c2[0]
        dg = c1[1] - c2[1]
        db = c1[2] - c2[2]
        return math.sqrt(dr * dr + dg * dg + db * db)

    corners = [
        px[0][:3],
        px[w - 1][:3],
        px[(h - 1) * w][:3],
        px[(h - 1) * w + (w - 1)][:3],
    ]
    best_cluster: list[tuple[int, int, int]] = []
    for cand in corners:
        cluster = [c for c in corners if rgb_dist(c, cand) <= 24.0]
        if len(cluster) > len(best_cluster):
            best_cluster = cluster
    if len(best_cluster) >= 2:
        bg_rgb = (
            int(round(sum(c[0] for c in best_cluster) / len(best_cluster))),
            int(round(sum(c[1] for c in best_cluster) / len(best_cluster))),
            int(round(sum(c[2] for c in best_cluster) / len(best_cluster))),
        )
    elif expected_bg is not None:
        bg_rgb = expected_bg
    else:
        bg_rgb = corners[0]

    visited = bytearray(w * h)
    q: collections.deque[tuple[int, int]] = collections.deque()

    def try_seed(x: int, y: int) -> None:
        idx = y * w + x
        if visited[idx]:
            return
        if rgb_dist(px[idx][:3], bg_rgb) <= tol_hard:
            visited[idx] = 1
            q.append((x, y))

    for x in range(w):
        try_seed(x, 0)
        try_seed(x, h - 1)
    for y in range(1, h - 1):
        try_seed(0, y)
        try_seed(w - 1, y)

    if not q:
        return rgba

    while q:
        x, y = q.popleft()
        if x > 0:
            try_seed(x - 1, y)
        if x + 1 < w:
            try_seed(x + 1, y)
        if y > 0:
            try_seed(x, y - 1)
        if y + 1 < h:
            try_seed(x, y + 1)

    out = list(px)
    br, bg_g, bb = bg_rgb
    for i, is_bg in enumerate(visited):
        if is_bg:
            out[i] = (0, 0, 0, 0)

    soft_span = max(1.0, tol_soft - 10.0)
    for y in range(h):
        row_off = y * w
        for x in range(w):
            idx = row_off + x
            if visited[idx]:
                continue
            touches_bg = False
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= h:
                    continue
                nrow = ny * w
                for dx in (-1, 0, 1):
                    nx = x + dx
                    if 0 <= nx < w and visited[nrow + nx]:
                        touches_bg = True
                        break
                if touches_bg:
                    break
            if not touches_bg:
                continue
            r, g, b, _ = px[idx]
            d = rgb_dist((r, g, b), bg_rgb)
            if d < tol_soft:
                alpha_f = max(0.0, min(1.0, (d - 10.0) / soft_span))
                if alpha_f <= 0.04:
                    out[idx] = (0, 0, 0, 0)
                else:
                    inv = 1.0 - alpha_f
                    denom = max(alpha_f, 0.14)
                    fr = max(0, min(255, int(round((r - inv * br) / denom))))
                    fg = max(0, min(255, int(round((g - inv * bg_g) / denom))))
                    fb = max(0, min(255, int(round((b - inv * bb) / denom))))
                    out[idx] = (fr, fg, fb, int(round(alpha_f * 255)))

    res = Image.new("RGBA", (w, h))
    res.putdata(out)
    return res


def _crop_to_visible(img: Image.Image, pad: int = 1) -> Image.Image:
    rgba = img.convert("RGBA")
    bbox = rgba.getbbox()
    if not bbox:
        return rgba
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(rgba.width, bbox[2] + pad)
    y1 = min(rgba.height, bbox[3] + pad)
    return rgba.crop((x0, y0, x1, y1))


def _sample_center_rgb(img: Image.Image, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    x0, x1 = w // 4, max(w // 4 + 1, (3 * w) // 4)
    y0, y1 = h // 4, max(h // 4 + 1, (3 * h) // 4)
    rs, gs, bs = [], [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b, a = rgba.getpixel((x, y))
            if a >= 140:
                rs.append(r)
                gs.append(g)
                bs.append(b)
    if not rs:
        return fallback
    rs.sort()
    gs.sort()
    bs.sort()
    mid = len(rs) // 2
    return (rs[mid], gs[mid], bs[mid])


def _open_img(path: Path) -> Image.Image | None:
    if not path.is_file():
        return None
    try:
        with Image.open(path) as img:
            return img.convert("RGBA")
    except Exception:
        return None


def _save_highest_quality(canvas: Image.Image, out_dir: Path, stem: str, force_png: bool = False) -> str:
    """Saves deterministic highest-quality outputs: lossless PNG for icon grids/UI, 4:4:4 q97 JPEG for photo slides."""
    rgb = canvas.convert("RGB")
    if force_png:
        png_path = out_dir / f"{stem}.png"
        rgb.save(png_path, "PNG", optimize=True)
        return png_path.name

    jpg_path = out_dir / f"{stem}.jpg"
    rgb.save(jpg_path, "JPEG", quality=97, subsampling=0, optimize=True)
    return jpg_path.name


def _slice_atlas_all(
    atlas_img: Image.Image,
    part: dict[str, Any],
    atlas_dims: list[int] | None,
    expected_bg: tuple[int, int, int],
) -> list[tuple[str, Image.Image]]:
    """Extracts ALL individual icon tiles for a category with transparent backgrounds."""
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
            cropped = atlas_img.crop((x0, y0, x1, y1)).convert("RGBA")
            out.append((str(label), _strip_baked_bg(cropped, expected_bg)))
    return out


def _slice_parts(
    parts_img: Image.Image,
    sheet_meta: list[Any] | None,
    col: int,
    row: int,
    expected_bg: tuple[int, int, int],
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
        cropped = parts_img.crop((x0, y0, x1, y1)).convert("RGBA")
        return _strip_baked_bg(cropped, expected_bg)
    return None


def _slice_status_bar(
    sb_img: Image.Image | None,
    sb_meta: list[Any] | None,
) -> list[tuple[str, Image.Image]]:
    if sb_img is None or not sb_meta or len(sb_meta) < 4:
        return []
    cols = max(1, int(sb_meta[1]))
    rows = max(1, int(sb_meta[2]))
    labels = sb_meta[3] if isinstance(sb_meta[3], list) else []
    tw = sb_img.width / float(cols)
    th = sb_img.height / float(rows)
    out: list[tuple[str, Image.Image]] = []
    for idx, lbl in enumerate(labels):
        c = idx % cols
        r = idx // cols
        x0 = int(round(c * tw))
        y0 = int(round(r * th))
        x1 = int(round((c + 1) * tw))
        y1 = int(round((r + 1) * th))
        if x1 <= sb_img.width and y1 <= sb_img.height and x1 > x0 and y1 > y0:
            out.append((str(lbl), sb_img.crop((x0, y0, x1, y1)).convert("RGBA")))
    return out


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
    d.rounded_rectangle([bx, by, bx + pw, by + 38], radius=19, fill=_rgba(accent_rgb, 215), outline=_rgba(accent_rgb, 245), width=2)
    badge_txt = (16, 20, 32, 255) if _rel_luminance(accent_rgb) >= 0.42 else (248, 250, 255, 255)
    d.text((bx + 16, by + 8), badge, fill=badge_txt, font=f_badge)

    sx = CANVAS_W - 56
    for col in reversed(swatches[:5]):
        d.rounded_rectangle([sx - 34, by + 2, sx, by + 36], radius=9, fill=_rgba(col, 255), outline=(255, 255, 255, 130), width=2)
        sx -= 44

    d.text((56, 98), pack_name, fill=(255, 255, 255, 255), font=f_title)
    max_sub_w = CANVAS_W - 112
    sub_size = 22
    f_sub = _load_font(sub_size, bold=False)
    while sub_size > 16:
        sb = d.textbbox((0, 0), subtitle, font=f_sub)
        if (sb[2] - sb[0]) <= max_sub_w:
            break
        sub_size -= 1
        f_sub = _load_font(sub_size, bold=False)
    d.text((56, 154), subtitle, fill=(214, 224, 242, 232), font=f_sub)


def _draw_footer(canvas: Image.Image, idx: int, total: int, accent_rgb: tuple[int, int, int]) -> None:
    d = ImageDraw.Draw(canvas)
    f = _load_font(18, bold=True)
    d.text((56, CANVAS_H - 48), "#Hex Next · Frameless & Framed Multicolor Art Pack", fill=(210, 220, 238, 195), font=f)
    lbl = f"{idx} / {total}"
    bb = d.textbbox((0, 0), lbl, font=f)
    d.text((CANVAS_W - 56 - (bb[2] - bb[0]), CANVAS_H - 48), lbl, fill=_rgba(_blend(accent_rgb, (255, 255, 255), 0.35), 240), font=f)


def _draw_status_bar(
    scr: Image.Image,
    draw: ImageDraw.ImageDraw,
    width: int,
    ink: tuple[int, int, int],
    sb_map: dict[str, Image.Image] | None = None,
    y: int = 18,
) -> None:
    draw.text((28, y), "12:45", fill=_rgba(ink, 242), font=_load_font(20, bold=True))
    if sb_map:
        right_keys = ["Alarm", "Wi-Fi", "5G", "Signal", "Charging"]
        chosen = [sb_map[k] for k in right_keys if k in sb_map]
        if chosen:
            cx = width - 26
            for im in reversed(chosen):
                icon = _crop_to_visible(im, pad=1)
                icon.thumbnail((24, 22), Image.Resampling.LANCZOS)
                cx -= icon.width
                _alpha_paste_clipped(scr, icon, (cx, y + (22 - icon.height) // 2))
                cx -= 7
            return
    rx = width - 92
    for i, bh in enumerate((8, 11, 14, 17)):
        draw.rounded_rectangle([rx + i * 7, y + 18 - bh, rx + i * 7 + 4, y + 18], radius=1, fill=_rgba(ink, 230))
    bx = width - 56
    draw.rounded_rectangle([bx, y + 3, bx + 32, y + 18], radius=4, outline=_rgba(ink, 230), width=2)
    draw.rounded_rectangle([bx + 3, y + 6, bx + 25, y + 15], radius=2, fill=_rgba(ink, 235))


def _draw_pack_slider_bar(
    scr: Image.Image,
    box: tuple[int, int, int, int],
    *,
    bar_art: Image.Image | None,
    fill_ratio: float,
    label: str,
    card_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    dark: bool,
) -> None:
    """Draws an authentic One UI Volume / Brightness slider bar filled with the pack's `bar/track` artwork."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    rad = h // 2
    d = ImageDraw.Draw(scr, "RGBA")
    track_bg = _blend(card_rgb, (255, 255, 255) if dark else (0, 0, 0), 0.12)
    d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=_rgba(track_bg, 235), outline=_rgba(accent_rgb, 145), width=2)

    fill_w = max(h, int(w * max(0.25, min(0.96, fill_ratio))))
    fx1 = x0 + fill_w
    if bar_art is not None:
        _paste_rounded(scr, bar_art, (x0 + 2, y0 + 2, fx1 - 2, y1 - 2), max(4, rad - 2))
        fill_sample = _sample_center_rgb(bar_art, accent_rgb)
    else:
        d.rounded_rectangle([x0 + 2, y0 + 2, fx1 - 2, y1 - 2], radius=max(4, rad - 2), fill=_rgba(accent_rgb, 240))
        fill_sample = accent_rgb

    # Clean circular slider knob at right edge of active fill
    kr = max(8, rad - 5)
    kx = fx1 - rad
    ky = (y0 + y1) // 2
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(255, 255, 255, 248), outline=_rgba(accent_rgb, 200), width=2)

    # Crisp label inside active bar with contrast-checked ink + subtle shadow
    txt_rgb = (16, 20, 32) if _rel_luminance(fill_sample) >= 0.45 else (255, 255, 255)
    sh_rgba = (255, 255, 255, 130) if txt_rgb == (16, 20, 32) else (0, 0, 0, 150)
    f = _load_font(15 if h >= 40 else 13, bold=True)
    bb = d.textbbox((0, 0), label, font=f)
    ty = y0 + (h - (bb[3] - bb[1])) // 2 - bb[1]
    d.text((x0 + 18 + 1, ty + 1), label, fill=sh_rgba, font=f)
    d.text((x0 + 18, ty), label, fill=_rgba(txt_rgb, 248), font=f)


# Curated 24-icon cross-One-UI selection (Settings, Galaxy AI, Accessibility, My Files, Power Menu, App Info)
CURATED_ONE_UI_ICONS: list[tuple[str, tuple[str, ...], str]] = [
    # Row 1: Settings Dashboard + Galaxy AI (8)
    ("settings", ("connections",), "Connections"),
    ("settings", ("display",), "Display"),
    ("settings", ("battery",), "Battery"),
    ("settings", ("notifications",), "Notifications"),
    ("settings", ("themes",), "Themes"),
    ("settings", ("wallpaper",), "Wallpaper"),
    ("settings", ("hx ai galaxy ai", "ai features"), "Galaxy AI"),
    ("settings", ("hx ai ai call", "hx ai ai notes"), "AI Assist"),
    # Row 2: Accessibility + My Files (8)
    ("settings", ("accessibility setting list ic visibility", "visibility"), "Vision"),
    ("settings", ("accessibility setting list ic hearing", "hearing"), "Hearing"),
    ("settings", ("a11y setting talkback", "talkback"), "TalkBack"),
    ("myfiles", ("download",), "Downloads"),
    ("myfiles", ("images", "image"), "Images"),
    ("myfiles", ("video",), "Videos"),
    ("myfiles", ("audio",), "Audio"),
    ("myfiles", ("apk",), "APKs"),
    # Row 3: My Files Storage + Power Menu + App Info (8)
    ("myfiles", ("documents", "document"), "Docs"),
    ("myfiles", ("folder", "internal storage"), "Folders"),
    ("power", ("power off",), "Power Off"),
    ("power", ("restart",), "Restart"),
    ("power", ("emergency sos", "emergency mode"), "SOS"),
    ("power", ("lockdown", "safe mode"), "Lockdown"),
    ("appinfo", ("app info button open", "open"), "Open"),
    ("appinfo", ("app info button force stop", "force stop"), "Force Stop"),
]

CURATED_QS_GLYPHS: list[tuple[tuple[str, ...], str]] = [
    (("wi-fi on", "wi-fi"), "Wi-Fi"),
    (("bluetooth",), "Bluetooth"),
    (("flashlight on", "flashlight"), "Flashlight"),
    (("airplane on", "airplane mode dim"), "Airplane"),
    (("do not disturb on", "do not disturb"), "DND"),
    (("location on", "location"), "Location"),
    (("sound", "sound mode on"), "Sound"),
    (("eye comfort shield on", "eye comfort shield"), "Eye Shield"),
    (("mobile hotspot on", "mobile hotspot"), "Hotspot"),
    (("nfc",), "NFC"),
    (("auto rotate portrait on", "auto rotate landscape on"), "Rotate"),
    (("display night theme",), "Dark Mode"),
    (("power share",), "PowerShare"),
    (("screen recording",), "Screen Rec"),
    (("screen cast",), "Smart View"),
    (("modes",), "Modes"),
    (("dolby atmos",), "Dolby"),
    (("link to pc",), "Link PC"),
    (("qr scanner",), "QR Scan"),
    (("battery mode",), "Power Save"),
    (("protect battery",), "Battery"),
    (("share nearby",), "Quick Share"),
    (("secure wi-fi",), "Secure Wi-Fi"),
    (("desktop mode",), "DeX"),
    (("one-handed mode",), "One-Hand"),
    (("camera on", "camera access"), "Camera"),
    (("microphone on", "microphone access"), "Mic"),
    (("always on display",), "AOD"),
    (("smart capture",), "Capture"),
    (("search",), "Search"),
]


def _pick_icon(
    pool: list[tuple[str, Image.Image]],
    used_indices: set[int],
    patterns: tuple[str, ...],
) -> tuple[int, Image.Image] | None:
    for pat in patterns:
        p_low = pat.lower()
        for idx, (lbl, im) in enumerate(pool):
            if idx not in used_indices and lbl.strip().lower() == p_low:
                return idx, im
        for idx, (lbl, im) in enumerate(pool):
            if idx not in used_indices and p_low in lbl.strip().lower():
                return idx, im
    return None


def _clean_icon_label(name: str, max_len: int = 12) -> str:
    clean = re.sub(
        r"^(?:Accessibility|Hx\s+Ai|A11y\s+Settings?|App\s+Info\s+Button|Settings?|Myfiles|Qs)\s+",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    clean = re.sub(r"^(?:setting\s+list\s+|list\s+)?(?:ic\s+)?", "", clean, flags=re.IGNORECASE).strip() or name
    clean = clean[0].upper() + clean[1:] if clean else clean
    return clean if len(clean) <= max_len else clean[: max_len - 1] + "…"


def _curate_one_ui_icons(
    settings_icons: list[tuple[str, Image.Image]],
    myfiles_icons: list[tuple[str, Image.Image]],
    power_icons: list[tuple[str, Image.Image]],
    appinfo_icons: list[tuple[str, Image.Image]],
    target: int = 24,
) -> list[tuple[str, Image.Image]]:
    """Selects a balanced 24-icon close-up showcase spanning Settings, Galaxy AI, Accessibility, My Files, Power Menu & App Info."""
    pools: dict[str, list[tuple[str, Image.Image]]] = {
        "settings": settings_icons,
        "myfiles": myfiles_icons,
        "power": power_icons,
        "appinfo": appinfo_icons,
    }
    used: dict[str, set[int]] = {k: set() for k in pools}
    chosen: list[tuple[str, Image.Image]] = []

    for bucket, patterns, display in CURATED_ONE_UI_ICONS:
        if len(chosen) >= target:
            break
        hit = _pick_icon(pools[bucket], used[bucket], patterns)
        if hit is not None:
            idx, im = hit
            used[bucket].add(idx)
            chosen.append((display, im))

    # Fill any remaining slots across buckets if a pack omits one of the named icons
    for bucket in ("settings", "myfiles", "power", "appinfo"):
        for idx, (lbl, im) in enumerate(pools[bucket]):
            if len(chosen) >= target:
                break
            if idx not in used[bucket]:
                used[bucket].add(idx)
                chosen.append((_clean_icon_label(lbl), im))
    return chosen[:target]


def _curate_qs_glyphs(
    qs_icons: list[tuple[str, Image.Image]],
    target: int = 30,
) -> list[tuple[str, Image.Image]]:
    used: set[int] = set()
    chosen: list[tuple[str, Image.Image]] = []
    for patterns, display in CURATED_QS_GLYPHS:
        if len(chosen) >= target:
            break
        hit = _pick_icon(qs_icons, used, patterns)
        if hit is not None:
            idx, im = hit
            used.add(idx)
            chosen.append((display, im))
    for idx, (lbl, im) in enumerate(qs_icons):
        if len(chosen) >= target:
            break
        if idx not in used:
            used.add(idx)
            chosen.append((_clean_icon_label(lbl, max_len=11), im))
    return chosen[:target]


def _render_dual_icon_closeup_slide(
    backdrop: Image.Image,
    pack_name: str,
    subtitle: str,
    badge: str,
    panels: list[tuple[str, str, list[tuple[str, Image.Image]], tuple[int, int, int]]],
    *,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    slide_idx: int,
    total_slides: int,
) -> Image.Image:
    """Renders 2 large close-up icon preview cards (Frameless top, Framed bottom) with 24 curated cross-One-UI icons each."""
    canvas = backdrop.copy()
    _draw_header(canvas, pack_name, subtitle, badge, accent_rgb, swatches)
    d = ImageDraw.Draw(canvas, "RGBA")

    panel_rects = [
        (40, 206, CANVAS_W - 40, 730),
        (40, 752, CANVAS_W - 40, 1276),
    ]
    f_ptitle = _load_font(25, bold=True)
    f_pill = _load_font(15, bold=True)
    f_psub = _load_font(14, bold=False)
    f_lbl = _load_font(13, bold=True)

    for (x0, y0, x1, y1), (p_title, p_count_pill, p_icons, rim_rgb) in zip(panel_rects, panels):
        # Soft elevation shadow
        shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        sd_sh = ImageDraw.Draw(shadow)
        sd_sh.rounded_rectangle([x0 - 2, y0 + 10, x1 + 2, y1 + 14], radius=30, fill=(0, 0, 0, 125))
        canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(radius=16)))
        d = ImageDraw.Draw(canvas, "RGBA")

        # Main showcase card
        panel_fill = _blend(bg_rgb, card_rgb, 0.72)
        d.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=_rgba(panel_fill, 244), outline=_rgba(rim_rgb, 185), width=3)

        # Top header bar inside card
        d.text((x0 + 24, y0 + 18), p_title, fill=_rgba(ink_rgb, 252), font=f_ptitle)
        pb = d.textbbox((0, 0), p_count_pill, font=f_pill)
        pw = (pb[2] - pb[0]) + 28
        ph = 32
        px0 = x1 - 24 - pw
        py0 = y0 + 16
        d.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=16, fill=_rgba(rim_rgb, 228))
        pill_txt = (14, 18, 28, 255) if _rel_luminance(rim_rgb) >= 0.42 else (250, 252, 255, 255)
        d.text((px0 + 14, py0 + 6), p_count_pill, fill=pill_txt, font=f_pill)

        d.text(
            (x0 + 24, y0 + 52),
            "24 Close-Up Highlights · Settings · Galaxy AI · Accessibility · My Files · Power Menu · App Info",
            fill=_rgba(ink_rgb, 185),
            font=f_psub,
        )

        # Inner recessed icon tray
        gx0, gy0, gx1, gy1 = x0 + 18, y0 + 80, x1 - 18, y1 - 16
        d.rounded_rectangle([gx0, gy0, gx1, gy1], radius=22, fill=_rgba(card_rgb, 238), outline=_rgba(rim_rgb, 80), width=1)

        cols = 8
        rows = 3
        pad_x, pad_y = 14, 12
        inner_w = (gx1 - gx0) - pad_x * 2
        inner_h = (gy1 - gy0) - pad_y * 2
        cell_w = inner_w / cols
        cell_h = inner_h / rows
        label_h = 22
        icon_sz = max(64, min(88, int(cell_w - 24), int(cell_h - label_h - 14)))

        for i, (lbl, tile) in enumerate(p_icons[: cols * rows]):
            c = i % cols
            r = i // cols
            cx = int(gx0 + pad_x + c * cell_w + cell_w / 2.0)
            cy = int(gy0 + pad_y + r * cell_h + (cell_h - label_h) / 2.0)
            resized = tile.resize((icon_sz, icon_sz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(canvas, resized, (cx - icon_sz // 2, cy - icon_sz // 2))
            short = lbl if len(lbl) <= 13 else lbl[:12] + "…"
            bb = d.textbbox((0, 0), short, font=f_lbl)
            tw = bb[2] - bb[0]
            d.text((cx - tw // 2, cy + icon_sz // 2 + 5), short, fill=_rgba(ink_rgb, 224), font=f_lbl)

    _draw_footer(canvas, slide_idx, total_slides, accent_rgb)
    return canvas


def _render_qs_closeup_slide(
    backdrop: Image.Image,
    pack_name: str,
    subtitle: str,
    badge: str,
    glyphs: list[tuple[str, Image.Image]],
    total_glyph_count: int,
    *,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    slide_idx: int,
    total_slides: int,
) -> Image.Image:
    """Renders 30 large close-up Quick Panel tile glyphs with total glyph count header."""
    canvas = backdrop.copy()
    _draw_header(canvas, pack_name, subtitle, badge, accent_rgb, swatches)
    d = ImageDraw.Draw(canvas, "RGBA")

    x0, y0, x1, y1 = 40, 206, CANVAS_W - 40, 1276
    panel_fill = _blend(bg_rgb, card_rgb, 0.72)
    d.rounded_rectangle([x0, y0, x1, y1], radius=30, fill=_rgba(panel_fill, 244), outline=_rgba(accent_rgb, 185), width=3)
    d.text((x0 + 28, y0 + 22), "Quick Panel Tile Glyphs (Close-Up)", fill=_rgba(ink_rgb, 252), font=_load_font(26, bold=True))

    pill_text = f"{total_glyph_count} CUSTOM GLYPHS PER PACK"
    f_pill = _load_font(15, bold=True)
    pb = d.textbbox((0, 0), pill_text, font=f_pill)
    pw = (pb[2] - pb[0]) + 28
    px0 = x1 - 28 - pw
    d.rounded_rectangle([px0, y0 + 20, px0 + pw, y0 + 54], radius=17, fill=_rgba(accent_rgb, 232))
    pill_txt = (14, 18, 28, 255) if _rel_luminance(accent_rgb) >= 0.42 else (250, 252, 255, 255)
    d.text((px0 + 14, y0 + 27), pill_text, fill=pill_txt, font=f_pill)

    gx0, gy0, gx1, gy1 = x0 + 20, y0 + 74, x1 - 20, y1 - 20
    d.rounded_rectangle([gx0, gy0, gx1, gy1], radius=24, fill=_rgba(card_rgb, 238), outline=_rgba(accent_rgb, 80), width=1)

    cols, rows = 5, 6
    pad_x, pad_y = 20, 18
    cell_w = ((gx1 - gx0) - pad_x * 2) / cols
    cell_h = ((gy1 - gy0) - pad_y * 2) / rows
    label_h = 24
    tile_r = 46
    glyph_sz = 68
    f_lbl = _load_font(14, bold=True)

    for i, (lbl, tile) in enumerate(glyphs[: cols * rows]):
        c, r = i % cols, i // cols
        cx = int(gx0 + pad_x + c * cell_w + cell_w / 2.0)
        cy = int(gy0 + pad_y + r * cell_h + (cell_h - label_h) / 2.0)
        is_on = (i % 3) != 2
        if is_on:
            tile_col = _blend(card_rgb, accent_rgb if (i % 2 == 0) else second_rgb, 0.34)
            ring_col = accent_rgb if (i % 2 == 0) else second_rgb
        else:
            tile_col = _blend(card_rgb, ink_rgb, 0.10)
            ring_col = _blend(card_rgb, ink_rgb, 0.25)
        d.ellipse(
            [cx - tile_r, cy - tile_r, cx + tile_r, cy + tile_r],
            fill=_rgba(tile_col, 240),
            outline=_rgba(ring_col, 170),
            width=2,
        )
        resized = tile.resize((glyph_sz, glyph_sz), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(canvas, resized, (cx - glyph_sz // 2, cy - glyph_sz // 2), radius=glyph_sz // 2)
        short = lbl if len(lbl) <= 12 else lbl[:11] + "…"
        bb = d.textbbox((0, 0), short, font=f_lbl)
        d.text((cx - (bb[2] - bb[0]) // 2, cy + tile_r + 6), short, fill=_rgba(ink_rgb, 224), font=f_lbl)

    _draw_footer(canvas, slide_idx, total_slides, accent_rgb)
    return canvas


def _draw_dialpad_keys(
    scr: Image.Image,
    box: tuple[int, int, int, int],
    *,
    keypad_btn: Image.Image | None,
    dark_mode: bool,
    digit_pref: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
) -> None:
    """Renders the 12 Samsung Phone dialpad keys (1-9, *, 0, #) using the pack's own `keypad_button_bg` art."""
    x0, y0, x1, y1 = box
    pad_x = int((x1 - x0) * 0.045)
    pad_y = int((y1 - y0) * 0.05)
    gx0, gy0 = x0 + pad_x, y0 + pad_y
    gw = (x1 - x0) - pad_x * 2
    gh = (y1 - y0) - pad_y * 2
    cell_w = gw / 3.0
    cell_h = gh / 4.0

    key_art: Image.Image | None = None
    key_w = max(56, int(cell_w * 0.88))
    key_h = max(44, int(cell_h * 0.78))
    if key_w / max(1, key_h) > 1.45:
        key_w = int(key_h * 1.38)
    elif key_h / max(1, key_w) > 0.82:
        key_h = int(key_w * 0.76)

    key_face_rgb = (24, 28, 38) if dark_mode else (240, 244, 250)
    if keypad_btn is not None:
        cropped = _crop_to_visible(keypad_btn, pad=1)
        if cropped.width >= 8 and cropped.height >= 8:
            key_art = cropped.resize((key_w, key_h), Image.Resampling.LANCZOS)
            key_face_rgb = _sample_center_rgb(key_art, key_face_rgb)

    if _contrast_ratio(digit_pref, key_face_rgb) >= 4.5:
        num_rgb = digit_pref
    elif _rel_luminance(key_face_rgb) < 0.42:
        num_rgb = (255, 255, 255)
    else:
        num_rgb = (18, 22, 34)

    if _contrast_ratio(accent_rgb, key_face_rgb) >= 3.2:
        sub_rgb = accent_rgb
    else:
        sub_rgb = _blend(num_rgb, key_face_rgb, 0.25)

    shadow_rgba = (0, 0, 0, 145) if _rel_luminance(num_rgb) > 0.45 else (255, 255, 255, 155)
    f_num = _load_font(34, bold=True)
    f_sub = _load_font(12, bold=True)
    draw = ImageDraw.Draw(scr, "RGBA")

    for idx, (digit, letters) in enumerate(DIAL_KEYS):
        col = idx % 3
        row = idx // 3
        cx = int(gx0 + col * cell_w + cell_w / 2.0)
        cy = int(gy0 + row * cell_h + cell_h / 2.0)
        if key_art is not None:
            _alpha_paste_clipped(scr, key_art, (cx - key_w // 2, cy - key_h // 2))
        else:
            pill_fill = (16, 20, 30, 130) if dark_mode else (255, 255, 255, 165)
            draw.rounded_rectangle(
                [cx - key_w // 2, cy - key_h // 2, cx + key_w // 2, cy + key_h // 2],
                radius=20,
                fill=pill_fill,
            )

        nb = draw.textbbox((0, 0), digit, font=f_num)
        nw = nb[2] - nb[0]
        nh = nb[3] - nb[1]
        if letters:
            sb = draw.textbbox((0, 0), letters, font=f_sub)
            sw_l = sb[2] - sb[0]
            sh_l = sb[3] - sb[1]
            total_h = nh + 4 + sh_l
            ny = cy - total_h // 2 - nb[1]
            sy = ny + nb[3] + 4 - sb[1]
            draw.text((cx - nw // 2 + 1, ny + 1), digit, fill=shadow_rgba, font=f_num)
            draw.text((cx - nw // 2, ny), digit, fill=_rgba(num_rgb, 252), font=f_num)
            draw.text((cx - sw_l // 2 + 1, sy + 1), letters, fill=shadow_rgba, font=f_sub)
            draw.text((cx - sw_l // 2, sy), letters, fill=_rgba(sub_rgb, 228), font=f_sub)
        else:
            ny = cy - nh // 2 - nb[1]
            draw.text((cx - nw // 2 + 1, ny + 1), digit, fill=shadow_rgba, font=f_num)
            draw.text((cx - nw // 2, ny), digit, fill=_rgba(num_rgb, 252), font=f_num)


def render_single_pack(task: tuple[dict[str, Any], dict[str, Any], str, str]) -> dict[str, Any]:
    """Renders all 19 multicolor custom art slides (framed + frameless + lockscreen + status bar + bars)."""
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
    bar_night = _open_img(pack_dir / "bar-night.webp")
    bar_day = _open_img(pack_dir / "bar.webp")
    lock_clock = _open_img(pack_dir / "lock-clock.webp")
    lock_pin = _open_img(pack_dir / "lock-pin.webp")
    lock_pattern = _open_img(pack_dir / "lock-pattern.webp")
    sb_sheet = _open_img(pack_dir / "status-bar.webp")

    # Strictly use the 4 RGBA MULTICOLOR atlases in exact order (skip accent/signature looks):
    # 1. Unique frameless, 2. Unique framed, 3. Regular frameless, 4. Regular framed
    unique_frameless_atlas = _open_img(pack_dir / "look-uniqueframeless.webp")
    unique_framed_atlas = _open_img(pack_dir / "look-uniqueframed.webp")
    regular_frameless_atlas = _open_img(pack_dir / "look-regularframeless.webp")
    regular_framed_atlas = _open_img(pack_dir / "look-regularframed.webp")
    base_atlas = regular_framed_atlas or unique_framed_atlas or unique_frameless_atlas or regular_frameless_atlas
    unique_frameless_atlas = unique_frameless_atlas or base_atlas
    unique_framed_atlas = unique_framed_atlas or base_atlas
    regular_frameless_atlas = regular_frameless_atlas or base_atlas
    regular_framed_atlas = regular_framed_atlas or base_atlas
    parts_img = _open_img(pack_dir / "parts.webp")

    atlas_dims = layout.get("atlas", [720, 1746])
    parts_by_k = {p["k"]: p for p in layout.get("parts", [])}

    def get_icons(atlas: Image.Image | None, k: str) -> list[tuple[str, Image.Image]]:
        if atlas is None or k not in parts_by_k:
            return []
        return _slice_atlas_all(atlas, parts_by_k[k], atlas_dims, card_rgb)

    settings_unique_frameless = get_icons(unique_frameless_atlas, "settingsicon")
    settings_unique_framed = get_icons(unique_framed_atlas, "settingsicon")
    settings_regular_frameless = get_icons(regular_frameless_atlas, "settingsicon")
    settings_regular_framed = get_icons(regular_framed_atlas, "settingsicon")

    myfiles_unique_frameless = get_icons(unique_frameless_atlas, "myfilesicon")
    myfiles_unique_framed = get_icons(unique_framed_atlas, "myfilesicon")
    myfiles_regular_frameless = get_icons(regular_frameless_atlas, "myfilesicon")
    myfiles_regular_framed = get_icons(regular_framed_atlas, "myfilesicon")

    power_unique_frameless = get_icons(unique_frameless_atlas, "powermenu")
    power_unique_framed = get_icons(unique_framed_atlas, "powermenu")
    power_regular_frameless = get_icons(regular_frameless_atlas, "powermenu")
    power_regular_framed = get_icons(regular_framed_atlas, "powermenu")

    appinfo_unique_frameless = get_icons(unique_frameless_atlas, "appinfo")
    appinfo_unique_framed = get_icons(unique_framed_atlas, "appinfo")
    appinfo_regular_frameless = get_icons(regular_frameless_atlas, "appinfo")
    appinfo_regular_framed = get_icons(regular_framed_atlas, "appinfo")

    qs_icons = get_icons(base_atlas, "qsglyph")
    navbar_icons = get_icons(base_atlas, "navbar")
    lock_icons = get_icons(base_atlas, "lockscreen")

    sb_icons = _slice_status_bar(sb_sheet, layout.get("statusBar"))
    sb_map = {lbl: im for lbl, im in sb_icons}

    sheet_meta = layout.get("sheet", ["parts.webp", 8, 7])
    modes = {m["k"]: m for m in layout.get("modes", [])}

    def slice_mode(mode_key: str, field: str, span: int = 1) -> list[tuple[str, Image.Image]]:
        out: list[tuple[str, Image.Image]] = []
        if parts_img is None or mode_key not in modes:
            return out
        expected = card_rgb if mode_key == "night" else page_rgb
        for entry in modes[mode_key].get(field, []):
            lbl, col, row = entry[0], entry[1], entry[2]
            im = _slice_parts(parts_img, sheet_meta, int(col), int(row), expected, span_cols=span)
            if im is not None:
                out.append((str(lbl), im))
        return out

    sw_night = slice_mode("night", "switches", 2)
    sw_day = slice_mode("day", "switches", 2)
    oneui_sw_night = slice_mode("night", "oneuiSwitches", 2)
    oneui_sw_day = slice_mode("day", "oneuiSwitches", 2)
    ctrl_night = slice_mode("night", "controls", 1)
    ctrl_day = slice_mode("day", "controls", 1)
    dial_btn_night = slice_mode("night", "dial", 1)
    dial_btn_day = slice_mode("day", "dial", 1)

    backdrop = _make_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    total_slides = 14
    slides_meta: list[dict[str, str]] = []

    def emit(canvas: Image.Image, stem: str, caption: str, force_png: bool = False) -> None:
        fname = _save_highest_quality(canvas, out_dir, stem, force_png=force_png)
        slides_meta.append({"file": fname, "caption": caption})

    # Slide 1: Hero Lock Screen + Wallpaper + Clock Art + Notification Art + Fingerprint + Status Bar
    c1 = backdrop.copy()
    _draw_header(c1, pack_name, "Lock Screen · Clock Art · Wallpaper · Notification & Fingerprint", "HEX NEXT · THEME PACK", accent_rgb, swatches)
    sw, sh = 500, 1020
    scr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        scr.paste(ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS), (0, 0))
    grad = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for yy in range(260):
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, int(115 * (1.0 - yy / 260.0))))
    for yy in range(sh - 330, sh):
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, int(145 * ((yy - (sh - 330)) / 330.0))))
    scr = Image.alpha_composite(scr, grad)
    sd = ImageDraw.Draw(scr)
    _draw_status_bar(scr, sd, sw, (255, 255, 255), sb_map)

    if lock_clock is not None:
        clk_img = _crop_to_visible(lock_clock, pad=2)
        clk_w = 340
        clk_h = max(90, int(round(clk_img.height * clk_w / max(1, clk_img.width))))
        clk_res = clk_img.resize((clk_w, clk_h), Image.Resampling.LANCZOS)
        clk_x = (sw - clk_w) // 2
        clk_y = 88
        _alpha_paste_clipped(scr, clk_res, (clk_x, clk_y))
        clk_face = _sample_center_rgb(clk_res, (20, 24, 36))
        clk_ink = (255, 255, 255) if _rel_luminance(clk_face) < 0.45 else (20, 24, 36)
        f_clk = _load_font(76, bold=True)
        cb = sd.textbbox((0, 0), "12:45", font=f_clk)
        cx = (sw - (cb[2] - cb[0])) // 2
        cy_t = clk_y + int(clk_h * 0.56) - (cb[3] - cb[1]) // 2 - cb[1]
        sd.text((cx, cy_t), "12:45", fill=_rgba(clk_ink, 252), font=f_clk)
        date_y = clk_y + clk_h + 14
    else:
        f_clk = _load_font(104, bold=True)
        cb = sd.textbbox((0, 0), "12:45", font=f_clk)
        cx = (sw - (cb[2] - cb[0])) // 2
        sd.text((cx + 2, 114), "12:45", fill=(0, 0, 0, 110), font=f_clk)
        sd.text((cx, 110), "12:45", fill=_rgba(_blend(accent_rgb, (255, 255, 255), 0.55), 250), font=f_clk)
        date_y = 232

    f_dt = _load_font(22, bold=True)
    db = sd.textbbox((0, 0), "Sat, Dec 5  ·  #Hex Next", font=f_dt)
    sd.text(((sw - (db[2] - db[0])) // 2, date_y), "Sat, Dec 5  ·  #Hex Next", fill=(248, 250, 255, 238), font=f_dt)
    notif = card_night or card_day
    if notif is not None:
        _paste_rounded(scr, notif, (26, sh - 350, sw - 26, sh - 160), 26)
        sd.rounded_rectangle([26, sh - 350, sw - 26, sh - 160], radius=26, outline=_rgba(accent_rgb, 215), width=3)
    if lock_icons:
        fp = lock_icons[0][1].resize((86, 86), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(scr, fp, ((sw - 86) // 2, sh - 128), radius=43)
    px0 = (CANVAS_W - (sw + 30)) // 2
    _draw_phone(c1, scr, (px0, 210, px0 + sw + 30, 210 + sh + 30), accent_rgb)
    _draw_footer(c1, 1, total_slides, accent_rgb)
    emit(c1, "01-lockscreen-hero", f"{pack_name} — Lock Screen, Clock Art, Wallpaper & Fingerprint")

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

    # Slide 3: Quick Panel (Dark Mode) — Multicolor Tiles + Pack-Art Brightness & Volume Bars + Cards
    c3 = backdrop.copy()
    _draw_header(c3, pack_name, "Quick Panel Tiles · Pack-Art Brightness & Volume Bars · Cards", "QUICK PANEL & BARS", accent_rgb, swatches)
    sw, sh = 500, 1020
    qscr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        qscr = Image.alpha_composite(
            ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=24)),
            Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 200)),
        )
    qd = ImageDraw.Draw(qscr)
    _draw_status_bar(qscr, qd, sw, ink_rgb, sb_map)
    qd.text((28, 56), "12:45", fill=_rgba(ink_rgb, 250), font=_load_font(32, bold=True))
    qd.rounded_rectangle([22, 108, sw - 22, 434], radius=28, fill=_rgba(card_rgb, 232), outline=_rgba(accent_rgb, 130), width=2)
    sample_qs = [qs_icons[i][1] for i in range(0, len(qs_icons), max(1, len(qs_icons) // 12))][:12]
    for idx in range(12):
        col, row = idx % 4, idx // 4
        cx = 22 + 20 + col * 108 + 54
        cy = 108 + 18 + row * 102 + 48
        on = idx in {0, 1, 2, 4, 5, 7, 9, 10}
        fill = _rgba(accent_rgb if idx % 2 == 0 else second_rgb, 235) if on else _rgba(_blend(card_rgb, ink_rgb, 0.14), 220)
        qd.ellipse([cx - 36, cy - 36, cx + 36, cy + 36], fill=fill)
        if idx < len(sample_qs):
            im = sample_qs[idx].resize((48, 48), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(qscr, im, (cx - 24, cy - 24), radius=24)

    # Brightness & Volume Bars using actual `bar-night.webp` / `bar.webp` pack artwork
    _draw_pack_slider_bar(
        qscr, (22, 452, sw - 22, 502),
        bar_art=bar_night or bar_day,
        fill_ratio=0.78,
        label="Brightness · Pack Bar Art",
        card_rgb=card_rgb, accent_rgb=accent_rgb, ink_rgb=ink_rgb, dark=True,
    )
    _draw_pack_slider_bar(
        qscr, (22, 514, sw - 22, 564),
        bar_art=bar_night or bar_day,
        fill_ratio=0.64,
        label="Volume · Pack Bar Art",
        card_rgb=card_rgb, accent_rgb=second_rgb, ink_rgb=ink_rgb, dark=True,
    )

    if card_night is not None:
        _paste_rounded(qscr, card_night, (22, 586, sw - 22, 774), 26)
        qd.rounded_rectangle([22, 586, sw - 22, 774], radius=26, outline=_rgba(accent_rgb, 210), width=3)
    if card_day is not None:
        _paste_rounded(qscr, card_day, (22, 794, sw - 22, 982), 26)
        qd.rounded_rectangle([22, 794, sw - 22, 982], radius=26, outline=_rgba(second_rgb, 210), width=3)
    _draw_phone(c3, qscr, ((CANVAS_W - 530) // 2, 210, (CANVAS_W + 530) // 2, 210 + 1050), accent_rgb)
    _draw_footer(c3, 3, total_slides, accent_rgb)
    emit(c3, "03-quick-panel-dark", f"{pack_name} — Quick Panel Multicolor Tiles, Pack-Art Bars & Cards")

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

    # Slide 5: Settings Dashboard (Dark & Light) on Dual Galaxy Phones — Unique Frameless & Unique Framed
    c5 = backdrop.copy()
    _draw_header(
        c5,
        pack_name,
        "Settings Dashboard (Dark & Light) · Background, Header & Unique Icons",
        "SETTINGS · DARK & LIGHT",
        accent_rgb,
        swatches,
    )
    for idx, (dark, icon_source, style_lbl, x_pos, rim) in enumerate([
        (True, settings_unique_frameless, "Frameless (Unique)", 64, accent_rgb),
        (False, settings_unique_framed, "Framed (Unique)", CANVAS_W - 64 - 456, second_rgb),
    ]):
        sw, sh = 430, 880
        s_bg = bg_rgb if dark else page_rgb
        s_card = card_rgb if dark else page_card_rgb
        s_ink = ink_rgb if dark else page_ink_rgb
        s_acc = accent_rgb if dark else page_accent_rgb
        s_bg_img = settings_bg_night if dark else settings_bg_day
        s_hdr_img = settings_hdr_night if dark else settings_hdr_day
        s_switches = sw_night if dark else sw_day
        s_oneui = oneui_sw_night if dark else oneui_sw_day

        scr = Image.new("RGBA", (sw, sh), _rgba(s_bg, 255))
        if s_bg_img is not None:
            scr = Image.alpha_composite(
                ImageOps.fit(s_bg_img, (sw, sh), method=Image.Resampling.LANCZOS),
                Image.new("RGBA", (sw, sh), _rgba(s_bg, 95 if dark else 75)),
            )
        sd = ImageDraw.Draw(scr)
        _draw_status_bar(scr, sd, sw, s_ink, sb_map)
        if s_hdr_img is not None:
            _paste_rounded(scr, s_hdr_img, (16, 52, sw - 16, 186), 22)
            sd.rounded_rectangle([16, 52, sw - 16, 186], radius=22, outline=_rgba(s_acc, 185), width=2)
            sd.text((32, 134), "Settings", fill=(255, 255, 255, 250) if dark else _rgba(s_ink, 250), font=_load_font(34, bold=True))
        else:
            sd.text((28, 92), "Settings", fill=_rgba(s_ink, 255), font=_load_font(38, bold=True))

        sd.rounded_rectangle([16, 200, sw - 16, 668], radius=24, fill=_rgba(s_card, 226), outline=_rgba(s_acc, 165), width=2)
        sd.text((32, 212), f"{'DARK' if dark else 'LIGHT'} · {style_lbl.upper()}", fill=_rgba(s_acc, 240), font=_load_font(12, bold=True))
        prefs = ["Connections", "Notifications", "Display", "Wallpaper", "Lock screen", "Device care", "Battery", "Themes"]
        picked: list[tuple[str, Image.Image]] = []
        used = set()
        for pref in prefs:
            for lbl, im in icon_source:
                if pref.lower() in lbl.lower() and lbl not in used:
                    picked.append((lbl, im))
                    used.add(lbl)
                    break
        for lbl, im in icon_source:
            if len(picked) >= 8:
                break
            if lbl not in used:
                picked.append((lbl, im))
                used.add(lbl)
        ry = 236
        for row_i, (lbl, im) in enumerate(picked[:8]):
            res = im.resize((40, 40), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(scr, res, (30, ry))
            sd.text((84, ry + 9), lbl[:20], fill=_rgba(s_ink, 245), font=_load_font(18, bold=True))
            if row_i < len(picked) - 1:
                sd.line([(84, ry + 47), (sw - 32, ry + 47)], fill=_rgba(s_ink, 30), width=1)
            ry += 53

        sd.rounded_rectangle([16, 682, sw - 16, sh - 20], radius=24, fill=_rgba(s_card, 232), outline=_rgba(s_acc, 160), width=2)
        switch_preview_rows: list[tuple[str, Image.Image]] = []
        if s_switches:
            switch_preview_rows.append(("Pack Switch · On", s_switches[0][1]))
        if s_oneui:
            switch_preview_rows.append(("One UI Art · On", s_oneui[0][1]))
            if len(s_oneui) > 1:
                switch_preview_rows.append(("One UI Art · Off", s_oneui[1][1]))
        elif len(s_switches) > 1:
            switch_preview_rows.append(("Pack Switch · Off", s_switches[1][1]))
            if len(s_switches) > 2:
                switch_preview_rows.append(("Pack Switch · Disabled", s_switches[2][1]))
        sy = 700
        for lbl, sw_im in switch_preview_rows[:3]:
            sd.text((30, sy + 10), lbl, fill=_rgba(s_ink, 240), font=_load_font(16, bold=True))
            scr.alpha_composite(sw_im.resize((84, 42), Image.Resampling.LANCZOS), (sw - 114, sy))
            sy += 52

        _draw_phone(c5, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c5, 5, total_slides, accent_rgb)
    emit(c5, "05-settings-dark-light", f"{pack_name} — Settings Dashboard (Dark & Light) with Unique Multicolor Icons")

    # Slide 6: Settings Backgrounds & Collapsing Headers Showcase (Dark & Light)
    c6 = backdrop.copy()
    _draw_header(c6, pack_name, "Settings Backgrounds & Collapsing Header Banners (Dark & Light)", "SETTINGS ARTWORK", accent_rgb, swatches)
    d6 = ImageDraw.Draw(c6)
    if settings_bg_night is not None:
        _draw_phone(c6, ImageOps.fit(settings_bg_night, (410, 680), method=Image.Resampling.LANCZOS), (82, 216, 82 + 436, 216 + 706), accent_rgb, bezel=13, outer_radius=42)
    if settings_bg_day is not None:
        _draw_phone(c6, ImageOps.fit(settings_bg_day, (410, 680), method=Image.Resampling.LANCZOS), (CANVAS_W - 82 - 436, 216, CANVAS_W - 82, 216 + 706), second_rgb, bezel=13, outer_radius=42)
    if settings_hdr_night is not None:
        _paste_rounded(c6, settings_hdr_night, (82, 956, CANVAS_W // 2 - 14, 1110), 22)
        d6.rounded_rectangle([82, 956, CANVAS_W // 2 - 14, 1110], radius=22, outline=_rgba(accent_rgb, 195), width=3)
        d6.text((92, 1122), "Dark Collapsing Header", fill=(230, 238, 250, 225), font=_load_font(18, bold=True))
    if settings_hdr_day is not None:
        _paste_rounded(c6, settings_hdr_day, (CANVAS_W // 2 + 14, 956, CANVAS_W - 82, 1110), 22)
        d6.rounded_rectangle([CANVAS_W // 2 + 14, 956, CANVAS_W - 82, 1110], radius=22, outline=_rgba(second_rgb, 195), width=3)
        d6.text((CANVAS_W // 2 + 24, 1122), "Light Collapsing Header", fill=(230, 238, 250, 225), font=_load_font(18, bold=True))
    _draw_footer(c6, 6, total_slides, accent_rgb)
    emit(c6, "06-settings-backgrounds-headers", f"{pack_name} — Settings Light/Dark Backgrounds & Collapsing Headers")

    # Slide 7: Samsung Keyboard (Dark & Light) on Dual Galaxy Phones
    c7 = backdrop.copy()
    _draw_header(c7, pack_name, "Samsung Keyboard Custom Skins · Dark & Light Mode", "SAMSUNG KEYBOARD", accent_rgb, swatches)
    for idx, (kb_im, dark_mode, x_pos, rim) in enumerate([(kb_night, True, 64, accent_rgb), (kb_day, False, CANVAS_W - 64 - 456, second_rgb)]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        s_card = card_rgb if dark_mode else page_card_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        kd = ImageDraw.Draw(scr)
        _draw_status_bar(scr, kd, 430, s_ink, sb_map)
        kd.text((24, 62), "Messages", fill=_rgba(s_ink, 245), font=_load_font(30, bold=True))
        kd.rounded_rectangle([24, 126, 350, 206], radius=22, fill=_rgba(s_card, 235))
        kd.text((42, 152), f"{pack_name} keyboard looks crisp!", fill=_rgba(s_ink, 235), font=_load_font(18, bold=False))
        kd.rounded_rectangle([90, 228, 406, 308], radius=22, fill=_rgba(rim, 235))
        kd.text((110, 254), "Dark + Light skins included", fill=(10, 14, 22, 240), font=_load_font(18, bold=True))
        kd.text((24, 490), "DARK SKIN" if dark_mode else "LIGHT SKIN", fill=_rgba(rim, 240), font=_load_font(16, bold=True))
        if kb_im is not None:
            _paste_rounded(scr, kb_im, (14, 520, 416, 862), 22)
        _draw_phone(c7, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c7, 7, total_slides, accent_rgb)
    emit(c7, "07-keyboard-dark-light", f"{pack_name} — Samsung Keyboard Artwork (Dark & Light Mode)")

    # Slide 8: Phone Dialer Keypad (Custom Number Keys & Action Buttons · Dark & Light)
    c8 = backdrop.copy()
    _draw_header(c8, pack_name, "Phone Dialer Custom Keys (1–9, *, 0, #) & Call Buttons · Dark & Light", "PHONE DIALER ART", accent_rgb, swatches)
    for idx, (dp_im, btns, dark_mode, x_pos, rim) in enumerate([
        (dial_night, dial_btn_night, True, 64, accent_rgb),
        (dial_day, dial_btn_day, False, CANVAS_W - 64 - 456, second_rgb),
    ]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        s_acc = accent_rgb if dark_mode else page_accent_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        dd = ImageDraw.Draw(scr)
        _draw_status_bar(scr, dd, 430, s_ink, sb_map)
        dd.text((26, 68), "Phone", fill=_rgba(s_ink, 245), font=_load_font(30, bold=True))
        dd.text((92, 132), "555-0199", fill=_rgba(s_acc, 255), font=_load_font(44, bold=True))

        btn_map = {lbl.lower(): im for lbl, im in btns}
        keypad_btn = btn_map.get("keypad button")
        call_fab = btn_map.get("call button")
        call_ic = btn_map.get("call")
        video_ic = btn_map.get("video call")
        msg_ic = btn_map.get("message")
        del_ic = btn_map.get("delete")
        plus_ic = btn_map.get("call plus")

        kp_box = (18, 206, 412, 728)
        if dp_im is not None:
            _paste_rounded(scr, dp_im, kp_box, 26)
        else:
            dd.rounded_rectangle(kp_box, radius=26, fill=_rgba(card_rgb if dark_mode else page_card_rgb, 245))
        _draw_dialpad_keys(
            scr,
            kp_box,
            keypad_btn=keypad_btn,
            dark_mode=dark_mode,
            digit_pref=s_ink,
            accent_rgb=s_acc,
        )
        dd.rounded_rectangle(kp_box, radius=26, outline=_rgba(rim, 165), width=2)

        action_y = 758
        slots: list[Image.Image | None] = [video_ic, msg_ic, None, del_ic, plus_ic]
        step_b = (430 - 36) // 5
        for bi, bim in enumerate(slots):
            cx_b = 18 + bi * step_b + step_b // 2
            if bi == 2:
                fab_sz = 76
                if call_fab is not None:
                    fab_img = _crop_to_visible(call_fab, pad=0).resize((fab_sz, fab_sz), Image.Resampling.LANCZOS)
                    _alpha_paste_clipped(scr, fab_img, (cx_b - fab_sz // 2, action_y - 8), radius=fab_sz // 2)
                else:
                    dd.ellipse([cx_b - 38, action_y - 8, cx_b + 38, action_y + 68], fill=_rgba(s_acc, 245))
                if call_ic is not None:
                    ci = _crop_to_visible(call_ic, pad=1).resize((40, 40), Image.Resampling.LANCZOS)
                    _alpha_paste_clipped(scr, ci, (cx_b - 20, action_y + 10))
            elif bi == 4 and bim is not None:
                mini_sz = 54
                cy_b = action_y + 30
                if call_fab is not None:
                    mfab = _crop_to_visible(call_fab, pad=0).resize((mini_sz, mini_sz), Image.Resampling.LANCZOS)
                    _alpha_paste_clipped(scr, mfab, (cx_b - mini_sz // 2, cy_b - mini_sz // 2), radius=mini_sz // 2)
                else:
                    dd.ellipse([cx_b - 27, cy_b - 27, cx_b + 27, cy_b + 27], fill=_rgba(s_acc, 235))
                im_b = _crop_to_visible(bim, pad=1)
                im_b.thumbnail((32, 32), Image.Resampling.LANCZOS)
                _alpha_paste_clipped(scr, im_b, (cx_b - im_b.width // 2, cy_b - im_b.height // 2))
            elif bim is not None:
                im_b = _crop_to_visible(bim, pad=1)
                im_b.thumbnail((48, 48), Image.Resampling.LANCZOS)
                _alpha_paste_clipped(scr, im_b, (cx_b - im_b.width // 2, action_y + 30 - im_b.height // 2))
        _draw_phone(c8, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c8, 8, total_slides, accent_rgb)
    emit(c8, "08-dialer-dark-light", f"{pack_name} — Phone Dialer Custom Keys & Call Controls (Dark & Light)")

    # Slide 9: Custom Switches, One UI Pack-Art Switches, Volume/Brightness Bars & Controls/Scrubbers (Dark & Light)
    c9 = backdrop.copy()
    _draw_header(c9, pack_name, "Pack Switches · One UI Art Switches · Bars · Scrubbers & Controls", "SWITCHES, BARS & CONTROLS", accent_rgb, swatches)
    for idx, (sws, osws, bar_im, ctrls, dark_mode, x_pos, rim) in enumerate([
        (sw_night, oneui_sw_night, bar_night or bar_day, ctrl_night, True, 64, accent_rgb),
        (sw_day, oneui_sw_day, bar_day or bar_night, ctrl_day, False, CANVAS_W - 64 - 456, second_rgb),
    ]):
        s_bg = bg_rgb if dark_mode else page_rgb
        s_card = card_rgb if dark_mode else page_card_rgb
        s_ink = ink_rgb if dark_mode else page_ink_rgb
        s_acc = accent_rgb if dark_mode else page_accent_rgb
        scr = Image.new("RGBA", (430, 880), _rgba(s_bg, 255))
        cd = ImageDraw.Draw(scr)
        _draw_status_bar(scr, cd, 430, s_ink, sb_map)
        cd.text((22, 56), "Dark Controls" if dark_mode else "Light Controls", fill=_rgba(s_ink, 250), font=_load_font(25, bold=True))

        cd.rounded_rectangle([16, 98, 414, 246], radius=20, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        cd.text((30, 110), "Custom Pack Switch", fill=_rgba(s_acc, 245), font=_load_font(15, bold=True))
        for si, (lbl, im) in enumerate(sws[:3]):
            sx = 26 + si * 128
            scr.alpha_composite(im.resize((104, 52), Image.Resampling.LANCZOS), (sx, 140))
            bb = cd.textbbox((0, 0), lbl, font=_load_font(14, bold=True))
            cd.text((sx + (104 - (bb[2] - bb[0])) // 2, 204), lbl, fill=_rgba(s_ink, 225), font=_load_font(14, bold=True))

        cd.rounded_rectangle([16, 260, 414, 408], radius=20, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        cd.text((30, 272), "One UI Switch · Pack Art", fill=_rgba(s_acc, 245), font=_load_font(15, bold=True))
        src_oneui = osws if osws else sws
        for si, (lbl, im) in enumerate(src_oneui[:3]):
            sx = 26 + si * 128
            scr.alpha_composite(im.resize((104, 52), Image.Resampling.LANCZOS), (sx, 302))
            bb = cd.textbbox((0, 0), lbl, font=_load_font(14, bold=True))
            cd.text((sx + (104 - (bb[2] - bb[0])) // 2, 366), lbl, fill=_rgba(s_ink, 225), font=_load_font(14, bold=True))

        cd.rounded_rectangle([16, 422, 414, 566], radius=20, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        cd.text((30, 434), "Volume & Brightness Bars", fill=_rgba(s_acc, 245), font=_load_font(15, bold=True))
        _draw_pack_slider_bar(
            scr, (28, 464, 402, 504),
            bar_art=bar_im, fill_ratio=0.80, label="Brightness",
            card_rgb=s_card, accent_rgb=s_acc, ink_rgb=s_ink, dark=dark_mode,
        )
        _draw_pack_slider_bar(
            scr, (28, 514, 402, 554),
            bar_art=bar_im, fill_ratio=0.62, label="Media Volume",
            card_rgb=s_card, accent_rgb=s_acc, ink_rgb=s_ink, dark=dark_mode,
        )

        cd.rounded_rectangle([16, 580, 414, 862], radius=20, fill=_rgba(s_card, 240), outline=_rgba(rim, 145), width=2)
        cd.text((30, 594), "Scrubbers, Checkboxes & Radios", fill=_rgba(s_acc, 245), font=_load_font(15, bold=True))
        for ci, (_, cim) in enumerate(ctrls[:12]):
            cc, cr = ci % 4, ci // 4
            cx = 40 + cc * 92
            cy = 628 + cr * 76
            scr.alpha_composite(cim.resize((60, 60), Image.Resampling.LANCZOS), (cx, cy))
        _draw_phone(c9, scr, (x_pos, 238 + idx * 36, x_pos + 456, 238 + idx * 36 + 906), rim, bezel=13, outer_radius=44)
    _draw_footer(c9, 9, total_slides, accent_rgb)
    emit(c9, "09-switches-bars-controls", f"{pack_name} — Pack Switches, One UI Art Switches, Bars, Scrubbers & Controls", force_png=True)

    # Exact per-pack custom art icon counts (shown prominently at the top of Slides 10–12)
    unique_frameless_total = (
        len(settings_unique_frameless)
        + len(myfiles_unique_frameless)
        + len(power_unique_frameless)
        + len(appinfo_unique_frameless)
    )
    unique_framed_total = (
        len(settings_unique_framed)
        + len(myfiles_unique_framed)
        + len(power_unique_framed)
        + len(appinfo_unique_framed)
    )
    universal_frameless_total = (
        len(settings_regular_frameless)
        + len(myfiles_regular_frameless)
        + len(power_regular_frameless)
        + len(appinfo_regular_frameless)
    )
    universal_framed_total = (
        len(settings_regular_framed)
        + len(myfiles_regular_framed)
        + len(power_regular_framed)
        + len(appinfo_regular_framed)
    )
    total_pack_icon_variants = (
        unique_frameless_total
        + unique_framed_total
        + universal_frameless_total
        + universal_framed_total
        + len(qs_icons)
        + len(navbar_icons)
        + len(lock_icons)
        + (300 if sb_icons else 0)
    )
    pack_icon_milestone = (total_pack_icon_variants // 50) * 50

    # Curated 24-icon close-up showcases across One UI (Settings, Galaxy AI, Accessibility, My Files, Power Menu & App Info)
    curated_unique_frameless = _curate_one_ui_icons(
        settings_unique_frameless, myfiles_unique_frameless, power_unique_frameless, appinfo_unique_frameless, target=24
    )
    curated_unique_framed = _curate_one_ui_icons(
        settings_unique_framed, myfiles_unique_framed, power_unique_framed, appinfo_unique_framed, target=24
    )
    curated_universal_frameless = _curate_one_ui_icons(
        settings_regular_frameless, myfiles_regular_frameless, power_regular_frameless, appinfo_regular_frameless, target=24
    )
    curated_universal_framed = _curate_one_ui_icons(
        settings_regular_framed, myfiles_regular_framed, power_regular_framed, appinfo_regular_framed, target=24
    )

    # Slide 10: 2-Up Close-Up — Frameless Icons (Unique) & Framed Icons (Unique)
    emit(
        _render_dual_icon_closeup_slide(
            backdrop,
            pack_name,
            f"{unique_frameless_total} Frameless Unique + {unique_framed_total} Framed Unique Icons · {pack_icon_milestone}+ Custom Icons per Pack",
            "UNIQUE ICONS · FRAMELESS & FRAMED",
            [
                ("Frameless Icons (Unique)", f"{unique_frameless_total} FRAMELESS UNIQUE ICONS", curated_unique_frameless, accent_rgb),
                ("Framed Icons (Unique)", f"{unique_framed_total} FRAMED UNIQUE ICONS", curated_unique_framed, second_rgb),
            ],
            bg_rgb=bg_rgb,
            card_rgb=card_rgb,
            ink_rgb=ink_rgb,
            accent_rgb=accent_rgb,
            swatches=swatches,
            slide_idx=10,
            total_slides=total_slides,
        ),
        "10-icons-unique-frameless-framed",
        f"{pack_name} — Frameless ({unique_frameless_total}) & Framed ({unique_framed_total}) Unique Icons Across One UI",
        force_png=True,
    )

    # Slide 11: 2-Up Close-Up — Frameless Icons (Universal) & Framed Icons (Universal)
    emit(
        _render_dual_icon_closeup_slide(
            backdrop,
            pack_name,
            f"{universal_frameless_total} Frameless Universal + {universal_framed_total} Framed Universal Icons · {pack_icon_milestone}+ Custom Icons per Pack",
            "UNIVERSAL ICONS · FRAMELESS & FRAMED",
            [
                ("Frameless Icons (Universal)", f"{universal_frameless_total} FRAMELESS UNIVERSAL ICONS", curated_universal_frameless, accent_rgb),
                ("Framed Icons (Universal)", f"{universal_framed_total} FRAMED UNIVERSAL ICONS", curated_universal_framed, second_rgb),
            ],
            bg_rgb=bg_rgb,
            card_rgb=card_rgb,
            ink_rgb=ink_rgb,
            accent_rgb=second_rgb,
            swatches=swatches,
            slide_idx=11,
            total_slides=total_slides,
        ),
        "11-icons-universal-frameless-framed",
        f"{pack_name} — Frameless ({universal_frameless_total}) & Framed ({universal_framed_total}) Universal Icons Across One UI",
        force_png=True,
    )

    # Slide 12: Close-Up Quick Panel Tile Glyphs (30 curated highlights out of all 129)
    curated_qs = _curate_qs_glyphs(qs_icons, target=30)
    emit(
        _render_qs_closeup_slide(
            backdrop,
            pack_name,
            f"{len(qs_icons)} Custom Quick Panel Glyphs Included per Pack · 30 Close-Up Highlights",
            "QUICK PANEL GLYPHS · CLOSE-UP",
            curated_qs,
            len(qs_icons),
            bg_rgb=bg_rgb,
            card_rgb=card_rgb,
            ink_rgb=ink_rgb,
            accent_rgb=accent_rgb,
            second_rgb=second_rgb,
            swatches=swatches,
            slide_idx=12,
            total_slides=total_slides,
        ),
        "12-qs-glyphs-closeup",
        f"{pack_name} — {len(qs_icons)} Custom Quick Panel Glyphs (Close-Up Highlights)",
        force_png=True,
    )

    # Slide 13: Custom Status Bar Icons + Navigation Bar + All 4 Multicolor Icon Styles Comparison (Dark & Light)
    c13 = backdrop.copy()
    _draw_header(c13, pack_name, "Status Bar Icons (300+ per Pack) · Nav Bar · All 4 Icon Styles", "STATUS BAR & 4 ICON STYLES", accent_rgb, swatches)
    sw, sh = 760, 1020
    s13 = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    d13 = ImageDraw.Draw(s13)
    _draw_status_bar(s13, d13, sw, ink_rgb, sb_map)

    # Top card: 20 Custom Status Bar Icons (2 rows x 10 cols, crisp labeled preview!)
    d13.rounded_rectangle([24, 64, sw - 24, 330], radius=24, fill=_rgba(card_rgb, 244), outline=_rgba(accent_rgb, 165), width=2)
    d13.text((44, 78), f"Status Bar Icons ({len(sb_icons)} Shown · 300+ per Pack)", fill=_rgba(accent_rgb, 248), font=_load_font(20, bold=True))
    d13.rounded_rectangle([44, 110, sw // 2 - 8, 144], radius=12, fill=_rgba(bg_rgb, 255), outline=_rgba(accent_rgb, 110), width=1)
    d13.text((56, 117), "12:45", fill=_rgba(ink_rgb, 240), font=_load_font(16, bold=True))
    d13.rounded_rectangle([sw // 2 + 8, 110, sw - 44, 144], radius=12, fill=_rgba(page_rgb, 255), outline=_rgba(page_accent_rgb, 130), width=1)
    d13.text((sw // 2 + 20, 117), "12:45", fill=_rgba(page_ink_rgb, 240), font=_load_font(16, bold=True))
    strip_keys = ["Alarm", "Bluetooth", "Wi-Fi", "5G", "Signal", "Charging"]
    strip_ims = [sb_map[k] for k in strip_keys if k in sb_map]
    for bar_right in (sw // 2 - 18, sw - 54):
        rx = bar_right
        for im in reversed(strip_ims):
            ic = _crop_to_visible(im, pad=1)
            ic.thumbnail((22, 20), Image.Resampling.LANCZOS)
            rx -= ic.width
            _alpha_paste_clipped(s13, ic, (rx, 127 - ic.height // 2))
            rx -= 7
    sb_cols = 10
    sb_cw = (sw - 88) / sb_cols
    f_sb = _load_font(10, bold=False)
    sb_short_names = {
        "Power Save": "Save",
        "Data Saver": "Data",
        "Wi-Fi Call": "Wi-Fi+",
        "Charging": "Charge",
        "Bluetooth": "BT",
    }
    for si, (lbl, im) in enumerate(sb_icons[:20]):
        cc, cr = si % sb_cols, si // sb_cols
        cx = int(44 + cc * sb_cw + sb_cw / 2)
        cy = 176 + cr * 76
        ic = _crop_to_visible(im, pad=1)
        ic.thumbnail((40, 40), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(s13, ic, (cx - ic.width // 2, cy - ic.height // 2))
        short = sb_short_names.get(lbl, lbl[:9])
        bb = d13.textbbox((0, 0), short, font=f_sb)
        d13.text((cx - (bb[2] - bb[0]) // 2, cy + 24), short, fill=_rgba(ink_rgb, 210), font=f_sb)

    # Middle card: Navigation Bar Icons
    d13.rounded_rectangle([24, 344, sw - 24, 502], radius=24, fill=_rgba(card_rgb, 242), outline=_rgba(second_rgb, 150), width=2)
    d13.text((44, 358), f"Navigation Bar & Gesture Hints ({len(navbar_icons)})", fill=_rgba(second_rgb, 248), font=_load_font(19, bold=True))
    nav_cols = 6
    nav_cw = (sw - 88) / nav_cols
    for ii, (_, im) in enumerate(navbar_icons[:12]):
        cc, cr = ii % nav_cols, ii // nav_cols
        ix = int(44 + cc * nav_cw + (nav_cw - 48) / 2)
        iy = 392 + cr * 52
        _alpha_paste_clipped(s13, im.resize((48, 48), Image.Resampling.LANCZOS), (ix, iy))

    # Bottom dual cards: All 4 Multicolor Icon Styles in exact order on Dark (left) & Light (right)
    four_style_samples = [
        ("FRAMELESS ICONS (UNIQUE)", curated_unique_frameless[:4]),
        ("FRAMELESS ICONS (UNIVERSAL)", curated_universal_frameless[:4]),
        ("FRAMED ICONS (UNIQUE)", curated_unique_framed[:4]),
        ("FRAMED ICONS (UNIVERSAL)", curated_universal_framed[:4]),
    ]
    for is_light, x0_c, x1_c in ((False, 24, sw // 2 - 8), (True, sw // 2 + 8, sw - 24)):
        fc = page_card_rgb if is_light else card_rgb
        fi = page_ink_rgb if is_light else ink_rgb
        fa = page_accent_rgb if is_light else accent_rgb
        d13.rounded_rectangle([x0_c, 518, x1_c, 1002], radius=24, fill=_rgba(fc, 250), outline=_rgba(fa, 175), width=2)
        d13.text((x0_c + 18, 534), "Light · 4 Icon Styles" if is_light else "Dark · 4 Icon Styles", fill=_rgba(fi, 248), font=_load_font(18, bold=True))
        cw_cmp = (x1_c - x0_c - 28) / 4.0
        for row_idx, (row_lbl, row_items) in enumerate(four_style_samples):
            ry_lbl = 568 + row_idx * 106
            d13.text((x0_c + 18, ry_lbl), row_lbl, fill=_rgba(fa, 235), font=_load_font(12, bold=True))
            for ci, (_, im) in enumerate(row_items):
                ix = int(x0_c + 14 + ci * cw_cmp + (cw_cmp - 64) / 2)
                iy = ry_lbl + 20
                _alpha_paste_clipped(s13, im.resize((64, 64), Image.Resampling.LANCZOS), (ix, iy))

    _draw_phone(c13, s13, ((CANVAS_W - 790) // 2, 206, (CANVAS_W + 790) // 2, 206 + 1050), accent_rgb, bezel=15, outer_radius=46)
    _draw_footer(c13, 13, total_slides, accent_rgb)
    emit(c13, "13-statusbar-navbar-4looks", f"{pack_name} — Status Bar (300+), Nav Bar & All 4 Multicolor Icon Styles", force_png=True)

    # Slide 14: Lock Screen PIN Keypad, Pattern Unlock & Fingerprint Art on Dual Phones
    c14 = backdrop.copy()
    _draw_header(c14, pack_name, "Lock Screen PIN Keypad · Pattern Dots · Fingerprint Custom Art", "LOCK SCREEN SECURITY ART", accent_rgb, swatches)

    def make_lock_bg() -> Image.Image:
        base = Image.new("RGBA", (430, 880), _rgba(bg_rgb, 255))
        if wallpaper is not None:
            wp_b = ImageOps.fit(wallpaper, (430, 880), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=14))
            base = Image.alpha_composite(wp_b, Image.new("RGBA", (430, 880), _rgba(bg_rgb, 145)))
        return base

    def draw_centered_text(draw_ctx: ImageDraw.ImageDraw, text: str, y_pos: int, width: int, fill: tuple[int, int, int, int], font: Any) -> None:
        bb_t = draw_ctx.textbbox((0, 0), text, font=font)
        draw_ctx.text(((width - (bb_t[2] - bb_t[0])) // 2, y_pos), text, fill=fill, font=font)

    # Left phone: Lock Screen PIN Keypad (`lock-pin.webp`)
    pin_scr = make_lock_bg()
    pd = ImageDraw.Draw(pin_scr, "RGBA")
    _draw_status_bar(pin_scr, pd, 430, (255, 255, 255), sb_map)
    draw_centered_text(pd, "12:45", 62, 430, (255, 255, 255, 245), _load_font(50, bold=True))
    draw_centered_text(pd, "Enter PIN · Custom Art", 134, 430, (235, 240, 252, 225), _load_font(16, bold=True))
    # 4 PIN dots centered across 430px (2 filled, 2 outlined)
    dot_start = (430 - 3 * 42) // 2
    for di in range(4):
        dx = dot_start + di * 42
        dy = 186
        if di < 2:
            pd.ellipse([dx - 9, dy - 9, dx + 9, dy + 9], fill=_rgba(accent_rgb, 250))
        else:
            pd.ellipse([dx - 9, dy - 9, dx + 9, dy + 9], outline=(255, 255, 255, 200), width=3)

    pin_btn_sz = 92
    pin_art: Image.Image | None = None
    pin_face = card_rgb
    if lock_pin is not None:
        cropped_pin = _crop_to_visible(lock_pin, pad=1)
        pin_art = cropped_pin.resize((pin_btn_sz, pin_btn_sz), Image.Resampling.LANCZOS)
        pin_face = _sample_center_rgb(pin_art, card_rgb)
    pin_num_rgb = (255, 255, 255) if _rel_luminance(pin_face) < 0.45 else (18, 22, 34)
    pin_sub_rgb = accent_rgb if _contrast_ratio(accent_rgb, pin_face) >= 3.0 else _blend(pin_num_rgb, pin_face, 0.25)
    f_pnum = _load_font(30, bold=True)
    f_psub = _load_font(10, bold=True)
    f_pok = _load_font(20, bold=True)
    for pi, (dig, sub) in enumerate(PIN_KEYS):
        if not dig:
            continue
        col, row = pi % 3, pi // 3
        cx = 77 + col * 138
        cy = 282 + row * 114
        if pin_art is not None:
            _alpha_paste_clipped(pin_scr, pin_art, (cx - pin_btn_sz // 2, cy - pin_btn_sz // 2))
        else:
            pd.ellipse([cx - 44, cy - 44, cx + 44, cy + 44], fill=_rgba(card_rgb, 210), outline=_rgba(accent_rgb, 180), width=2)
        if dig == "OK":
            bb = pd.textbbox((0, 0), dig, font=f_pok)
            pd.text((cx - (bb[2] - bb[0]) // 2, cy - (bb[3] - bb[1]) // 2 - bb[1]), dig, fill=_rgba(pin_num_rgb, 248), font=f_pok)
        else:
            nb = pd.textbbox((0, 0), dig, font=f_pnum)
            nw, nh = nb[2] - nb[0], nb[3] - nb[1]
            if sub:
                sb_b = pd.textbbox((0, 0), sub, font=f_psub)
                ny = cy - (nh + 14) // 2 - nb[1]
                pd.text((cx - nw // 2, ny), dig, fill=_rgba(pin_num_rgb, 252), font=f_pnum)
                pd.text((cx - (sb_b[2] - sb_b[0]) // 2, ny + nb[3] + 3 - sb_b[1]), sub, fill=_rgba(pin_sub_rgb, 230), font=f_psub)
            else:
                pd.text((cx - nw // 2, cy - nh // 2 - nb[1]), dig, fill=_rgba(pin_num_rgb, 252), font=f_pnum)
    if lock_icons:
        fp_l = lock_icons[0][1].resize((76, 76), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(pin_scr, fp_l, ((430 - 76) // 2, 760), radius=38)
    _draw_phone(c14, pin_scr, (64, 238, 64 + 456, 238 + 906), accent_rgb, bezel=13, outer_radius=44)

    # Right phone: Lock Screen Pattern (`lock-pattern.webp`) + Fingerprint Icons
    pat_scr = make_lock_bg()
    ptd = ImageDraw.Draw(pat_scr, "RGBA")
    _draw_status_bar(pat_scr, ptd, 430, (255, 255, 255), sb_map)
    draw_centered_text(ptd, "12:45", 62, 430, (255, 255, 255, 245), _load_font(50, bold=True))
    draw_centered_text(ptd, "Draw Pattern · Custom Dots", 134, 430, (235, 240, 252, 225), _load_font(16, bold=True))

    # 3x3 Pattern grid with soft luminous accent glow + unlock trace
    grid_pts: list[tuple[int, int]] = []
    for gr in range(3):
        for gc in range(3):
            grid_pts.append((95 + gc * 120, 248 + gr * 120))
    path_indices = [0, 3, 4, 5, 8]
    glow_layer = Image.new("RGBA", pat_scr.size, (0, 0, 0, 0))
    gld = ImageDraw.Draw(glow_layer, "RGBA")
    for a_i, b_i in zip(path_indices, path_indices[1:]):
        gld.line([grid_pts[a_i], grid_pts[b_i]], fill=_rgba(accent_rgb, 220), width=14)
    for gi in path_indices:
        gx, gy = grid_pts[gi]
        gld.ellipse([gx - 38, gy - 38, gx + 38, gy + 38], fill=_rgba(accent_rgb, 150))
    pat_scr = Image.alpha_composite(pat_scr, glow_layer.filter(ImageFilter.GaussianBlur(radius=12)))
    ptd = ImageDraw.Draw(pat_scr, "RGBA")
    for a_i, b_i in zip(path_indices, path_indices[1:]):
        ptd.line([grid_pts[a_i], grid_pts[b_i]], fill=_rgba(accent_rgb, 215), width=8)
        ptd.line([grid_pts[a_i], grid_pts[b_i]], fill=(255, 255, 255, 235), width=3)

    pat_dot_art: Image.Image | None = None
    if lock_pattern is not None:
        pat_dot_art = _crop_to_visible(lock_pattern, pad=1)
    for gi, (gx, gy) in enumerate(grid_pts):
        active = gi in path_indices
        dsz = 64 if active else 50
        if pat_dot_art is not None:
            dot_im = pat_dot_art.resize((dsz, dsz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(pat_scr, dot_im, (gx - dsz // 2, gy - dsz // 2))
        else:
            ptd.ellipse([gx - 16, gy - 16, gx + 16, gy + 16], fill=_rgba(accent_rgb if active else (255, 255, 255), 240))

    # Bottom Fingerprint & Lock Icons card inside right phone
    ptd.rounded_rectangle([22, 578, 408, 846], radius=24, fill=_rgba(card_rgb, 224), outline=_rgba(second_rgb, 165), width=2)
    ptd.text((40, 594), "Fingerprint & Lock Icons", fill=_rgba(second_rgb, 248), font=_load_font(17, bold=True))
    if lock_icons:
        cw_l = (408 - 22 - 24) // max(1, len(lock_icons))
        for li, (lbl, lim) in enumerate(lock_icons[:3]):
            lx = 34 + li * cw_l + (cw_l - 96) // 2
            _alpha_paste_clipped(pat_scr, lim.resize((96, 96), Image.Resampling.LANCZOS), (lx, 636))
            low = lbl.lower()
            if "finger" in low:
                short_l = "Fingerprint"
            elif "unlock" in low:
                short_l = "Unlocked"
            elif "lock" in low:
                short_l = "Locked"
            else:
                short_l = lbl[:12]
            bb = ptd.textbbox((0, 0), short_l, font=_load_font(13, bold=True))
            ptd.text((lx + (96 - (bb[2] - bb[0])) // 2, 742), short_l, fill=_rgba(ink_rgb, 235), font=_load_font(13, bold=True))
    ptd.text((40, 786), "PIN · Pattern · Clock · Status Bar", fill=_rgba(ink_rgb, 215), font=_load_font(14, bold=False))
    ptd.text((40, 810), "All 4 Multicolor Icon Styles", fill=_rgba(accent_rgb, 235), font=_load_font(14, bold=True))
    _draw_phone(c14, pat_scr, (CANVAS_W - 64 - 456, 274, CANVAS_W - 64, 274 + 906), second_rgb, bezel=13, outer_radius=44)
    _draw_footer(c14, 14, total_slides, accent_rgb)
    emit(c14, "14-lockscreen-pin-pattern-fingerprint", f"{pack_name} — Lock Screen PIN Keypad, Pattern Dots & Fingerprint Art", force_png=True)

    surfaces = ["Full-Bleed Wallpaper"]
    if lock_clock or lock_pin or lock_pattern:
        surfaces.append("Lock Screen Clock, PIN Keypad & Pattern Art")
    if sb_icons:
        surfaces.append("300+ Custom Status Bar Icons")
    if card_night or card_day:
        surfaces.append("Light & Dark Notification Cards")
    if settings_bg_night or settings_hdr_night:
        surfaces.append("Settings Backgrounds & Collapsing Headers")
    if bar_night or bar_day:
        surfaces.append("Volume & Brightness Pack-Art Bars + One UI Art Switches")
    if kb_night or kb_day:
        surfaces.append("Samsung Keyboard (Light & Dark)")
    if dial_night or dial_day:
        surfaces.append("Phone Dialer Custom Keys & Action Buttons")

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
        try:
            with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
                results = list(pool.map(render_single_pack, tasks))
        except PermissionError:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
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
