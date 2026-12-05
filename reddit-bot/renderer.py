"""High-resolution lossless PNG phone-mockup gallery renderer for #Hex Next theme packs."""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

BOT_DIR = Path(__file__).resolve().parent
PLAY_BADGE_PATH = BOT_DIR / "assets" / "google-play-badge.png"

# Portrait 4:5 (1440x1800) is ideal for Reddit mobile & desktop galleries at maximum sharpness.
CANVAS_W = 1440
CANVAS_H = 1800


@dataclass(frozen=True)
class RenderedSlide:
    path: Path
    caption: str
    outbound_url: str = ""


def _hex_to_rgb(value: str, fallback: tuple[int, int, int] = (20, 26, 40)) -> tuple[int, int, int]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 8:
        raw = raw[2:]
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


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/data/user/0/com.agy/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/system/fonts/Roboto-Bold.ttf",
        "/system/fonts/Roboto-Regular.ttf",
    ]
    regular_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/data/user/0/com.agy/files/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/system/fonts/Roboto-Regular.ttf",
    ]
    for path in (bold_candidates if bold else regular_candidates):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    w, h = size
    # Supersample mask 2x for clean anti-aliased corners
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


def _open_pack_image(
    pack_dir: Path,
    site_filename: str,
    pack_zip: zipfile.ZipFile | None = None,
    zip_candidates: tuple[str, ...] = (),
) -> Image.Image | None:
    """Opens the highest-resolution available artwork image (raw zip PNG preferred over site WebP)."""
    if pack_zip is not None and zip_candidates:
        names = set(pack_zip.namelist())
        for cand in zip_candidates:
            if cand in names:
                try:
                    return Image.open(io.BytesIO(pack_zip.read(cand))).convert("RGBA")
                except Exception:
                    pass
    path = pack_dir / site_filename
    if path.is_file():
        try:
            return Image.open(path).convert("RGBA")
        except Exception:
            return None
    return None


def _slice_atlas_tiles(
    atlas_img: Image.Image,
    part: dict[str, Any],
    atlas_dims: list[int],
    limit: int = 16,
) -> list[tuple[str, Image.Image]]:
    """Extracts crisp individual icon tiles from a look-*.webp sprite sheet."""
    tile = int(part.get("t", 72))
    y_start = int(part.get("y", 0))
    atlas_w = int(atlas_dims[0]) if atlas_dims else atlas_img.width
    cols = max(1, atlas_w // tile)
    scale_x = atlas_img.width / float(atlas_w) if atlas_w else 1.0
    scale_y = atlas_img.height / float(atlas_dims[1]) if len(atlas_dims) > 1 and atlas_dims[1] else scale_x

    results: list[tuple[str, Image.Image]] = []
    names = part.get("names") or []
    for idx, label in enumerate(names[:limit]):
        c = idx % cols
        r = idx // cols
        x0 = int(round((c * tile) * scale_x))
        y0 = int(round((y_start + r * tile) * scale_y))
        x1 = int(round(((c + 1) * tile) * scale_x))
        y1 = int(round((y_start + (r + 1) * tile) * scale_y))
        if x1 <= atlas_img.width and y1 <= atlas_img.height and x1 > x0 and y1 > y0:
            results.append((str(label), atlas_img.crop((x0, y0, x1, y1)).convert("RGBA")))
    return results


def _slice_parts_tile(
    parts_img: Image.Image,
    sheet_meta: list[Any],
    col: int,
    row: int,
    span_cols: int = 1,
) -> Image.Image | None:
    cols = int(sheet_meta[1]) if len(sheet_meta) >= 3 else 8
    rows = int(sheet_meta[2]) if len(sheet_meta) >= 3 else 7
    tw = parts_img.width / float(cols)
    th = parts_img.height / float(rows)
    x0 = int(round(col * tw))
    y0 = int(round(row * th))
    x1 = int(round((col + span_cols) * tw))
    y1 = int(round((row + 1) * th))
    if x1 <= parts_img.width and y1 <= parts_img.height and x1 > x0 and y1 > y0:
        return parts_img.crop((x0, y0, x1, y1)).convert("RGBA")
    return None


def _make_studio_backdrop(
    wallpaper: Image.Image | None,
    bg_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
) -> Image.Image:
    """Builds a rich, color-matched ambient backdrop from the pack's wallpaper and palette."""
    base_dark = _blend(bg_rgb, (6, 8, 14), 0.45)
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), _rgba(base_dark, 255))

    if wallpaper is not None:
        blurred = ImageOps.fit(wallpaper.convert("RGBA"), (CANVAS_W, CANVAS_H), method=Image.Resampling.LANCZOS)
        blurred = blurred.filter(ImageFilter.GaussianBlur(radius=46))
        # Darken heavily so foreground phone and crisp artwork pop cleanly
        veil = Image.new("RGBA", (CANVAS_W, CANVAS_H), _rgba(base_dark, 185))
        blurred = Image.alpha_composite(blurred, veil)
        canvas = Image.alpha_composite(canvas, blurred)

    # Add soft Material 3 Expressive ambient color blooms
    glow = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-180, -140, 880, 920], fill=_rgba(accent_rgb, 68))
    gd.ellipse([640, 960, 1680, 1980], fill=_rgba(second_rgb, 62))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
    return Image.alpha_composite(canvas, glow)


def _draw_phone_frame(
    canvas: Image.Image,
    screen_img: Image.Image,
    rect: tuple[int, int, int, int],
    accent_rgb: tuple[int, int, int],
    bezel: int = 20,
    outer_radius: int = 72,
) -> None:
    """Draws a sleek Galaxy flagship phone frame with drop shadow, metallic rim, punch-hole camera, and crisp screen."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0

    # Ambient drop shadow
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.rounded_rectangle([x0 - 6, y0 + 26, x1 + 6, y1 + 38], radius=outer_radius + 6, fill=(0, 0, 0, 170))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=34))
    canvas.alpha_composite(shadow_layer)

    # Outer metallic titanium frame + subtle accent rim
    frame_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame_layer)
    rim_col = _blend(accent_rgb, (215, 224, 240), 0.65)
    fd.rounded_rectangle([x0, y0, x1, y1], radius=outer_radius, fill=(11, 14, 22, 255), outline=_rgba(rim_col, 130), width=4)
    # Side power/volume hardware accents
    fd.rounded_rectangle([x1 - 1, y0 + int(h * 0.22), x1 + 5, y0 + int(h * 0.34)], radius=3, fill=_rgba(rim_col, 150))
    fd.rounded_rectangle([x1 - 1, y0 + int(h * 0.38), x1 + 5, y0 + int(h * 0.46)], radius=3, fill=_rgba(rim_col, 150))
    canvas.alpha_composite(frame_layer)

    # Inner screen image
    sx0, sy0, sx1, sy1 = x0 + bezel, y0 + bezel, x1 - bezel, y1 - bezel
    inner_r = max(16, outer_radius - bezel + 2)
    _paste_rounded(canvas, screen_img, (sx0, sy0, sx1, sy1), inner_r)

    # Punch-hole selfie camera + subtle glass inner bezel stroke
    cam_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(cam_layer)
    cx = (sx0 + sx1) // 2
    cam_r = max(10, int((sx1 - sx0) * 0.022))
    cy = sy0 + cam_r + 16
    cd.ellipse([cx - cam_r, cy - cam_r, cx + cam_r, cy + cam_r], fill=(8, 10, 15, 255), outline=(45, 52, 68, 200), width=2)
    cd.rounded_rectangle([sx0, sy0, sx1, sy1], radius=inner_r, outline=(255, 255, 255, 36), width=2)
    canvas.alpha_composite(cam_layer)


def _draw_header(
    canvas: Image.Image,
    pack_name: str,
    subtitle: str,
    badge_text: str,
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]] | None = None,
) -> None:
    d = ImageDraw.Draw(canvas)
    f_badge = _load_font(26, bold=True)
    f_title = _load_font(62, bold=True)
    f_sub = _load_font(30, bold=False)

    # Top-left pill badge
    bx, by = 76, 62
    bbox = d.textbbox((0, 0), badge_text, font=f_badge)
    pw = (bbox[2] - bbox[0]) + 42
    ph = 50
    d.rounded_rectangle([bx, by, bx + pw, by + ph], radius=25, fill=_rgba(accent_rgb, 48), outline=_rgba(accent_rgb, 190), width=2)
    d.text((bx + 21, by + 10), badge_text, fill=(248, 250, 255, 255), font=f_badge)

    # Top-right color swatches
    if swatches:
        sx = CANVAS_W - 76
        for col in reversed(swatches[:5]):
            d.rounded_rectangle([sx - 44, by + 3, sx, by + 47], radius=12, fill=_rgba(col, 255), outline=(255, 255, 255, 110), width=2)
            sx -= 56

    d.text((76, 132), pack_name, fill=(255, 255, 255, 255), font=f_title)
    d.text((76, 206), subtitle, fill=(214, 224, 242, 230), font=f_sub)


def _draw_footer_watermark(canvas: Image.Image, slide_num: int, total_slides: int, accent_rgb: tuple[int, int, int]) -> None:
    d = ImageDraw.Draw(canvas)
    f = _load_font(24, bold=True)
    d.text((76, CANVAS_H - 64), "#Hex Next · One UI Custom Art Pack", fill=(210, 220, 238, 195), font=f)
    label = f"{slide_num} / {total_slides}"
    bbox = d.textbbox((0, 0), label, font=f)
    tw = bbox[2] - bbox[0]
    d.text((CANVAS_W - 76 - tw, CANVAS_H - 64), label, fill=_rgba(_blend(accent_rgb, (255, 255, 255), 0.35), 235), font=f)


def _draw_status_bar(draw: ImageDraw.ImageDraw, width: int, ink: tuple[int, int, int], y: int = 24) -> None:
    f = _load_font(26, bold=True)
    draw.text((42, y), "12:45", fill=_rgba(ink, 240), font=f)
    # Signal bars + battery icon on right
    rx = width - 122
    for i, bh in enumerate((10, 14, 18, 22)):
        draw.rounded_rectangle([rx + i * 9, y + 24 - bh, rx + i * 9 + 6, y + 24], radius=2, fill=_rgba(ink, 230))
    bx = width - 74
    draw.rounded_rectangle([bx, y + 4, bx + 42, y + 24], radius=5, outline=_rgba(ink, 230), width=2)
    draw.rounded_rectangle([bx + 4, y + 8, bx + 34, y + 20], radius=2, fill=_rgba(ink, 235))
    draw.rectangle([bx + 43, y + 10, bx + 47, y + 18], fill=_rgba(ink, 230))


def _render_slide_hero(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    card_night: Image.Image | None,
    card_day: Image.Image | None,
    lock_icons: list[tuple[str, Image.Image]],
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    _draw_header(
        canvas,
        pack["name"],
        "Lock Screen · Full-Bleed Wallpaper · Notification Card Art",
        "HEX NEXT · THEME PACK",
        accent_rgb,
        swatches,
    )

    # Build Lock Screen inside phone
    sw, sh = 660, 1360
    screen = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        wp = ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS)
        screen.paste(wp, (0, 0))

    # Top & bottom subtle legibility gradient
    grad = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for yy in range(320):
        a = int(120 * (1.0 - yy / 320.0))
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, a))
    for yy in range(sh - 420, sh):
        a = int(145 * ((yy - (sh - 420)) / 420.0))
        gd.line([(0, yy), (sw, yy)], fill=(0, 0, 0, a))
    screen = Image.alpha_composite(screen, grad)

    sd = ImageDraw.Draw(screen)
    _draw_status_bar(sd, sw, (255, 255, 255))

    # Stylized One UI Lock Screen Clock in pack accent tint
    f_clock = _load_font(138, bold=True)
    f_date = _load_font(30, bold=True)
    clock_text = "12:45"
    cb = sd.textbbox((0, 0), clock_text, font=f_clock)
    cx = (sw - (cb[2] - cb[0])) // 2
    clock_col = _blend(accent_rgb, (255, 255, 255), 0.55)
    sd.text((cx + 3, 152), clock_text, fill=(0, 0, 0, 110), font=f_clock)
    sd.text((cx, 148), clock_text, fill=_rgba(clock_col, 250), font=f_clock)

    date_text = "Sat, Dec 5  ·  #Hex Next"
    db = sd.textbbox((0, 0), date_text, font=f_date)
    sd.text(((sw - (db[2] - db[0])) // 2, 308), date_text, fill=(248, 250, 255, 235), font=f_date)

    # Notification Card Artwork preview near lower third
    notif_art = card_night or card_day
    if notif_art is not None:
        nx0, ny0, nx1, ny1 = 36, sh - 460, sw - 36, sh - 210
        _paste_rounded(screen, notif_art, (nx0, ny0, nx1, ny1), 34)
        # Tapered accent outline around the notification card
        sd.rounded_rectangle([nx0, ny0, nx1, ny1], radius=34, outline=_rgba(accent_rgb, 215), width=4)
        # Subtle notification text overlay chip
        chip = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        chd = ImageDraw.Draw(chip)
        chd.rounded_rectangle([nx0 + 20, ny0 + 22, nx0 + 290, ny0 + 66], radius=22, fill=(8, 12, 22, 185))
        chd.text((nx0 + 38, ny0 + 31), f"{pack['name']} · Active", fill=(255, 255, 255, 240), font=_load_font(22, bold=True))
        screen = Image.alpha_composite(screen, chip)
        sd = ImageDraw.Draw(screen)

    # Fingerprint sensor custom icon (if present in pack)
    fp_icon = None
    for lbl, tile in lock_icons:
        if "fingerprint" in lbl.lower():
            fp_icon = tile
            break
    if fp_icon is not None:
        fp_resized = fp_icon.resize((112, 112), Image.Resampling.LANCZOS)
        screen.alpha_composite(fp_resized, ((sw - 112) // 2, sh - 168))
    else:
        fx, fy = sw // 2, sh - 112
        sd.ellipse([fx - 46, fy - 46, fx + 46, fy + 46], fill=(10, 14, 24, 150), outline=_rgba(accent_rgb, 210), width=4)
        sd.ellipse([fx - 26, fy - 26, fx + 26, fy + 26], outline=_rgba(accent_rgb, 180), width=3)

    # Center flagship phone
    px0 = (CANVAS_W - (sw + 40)) // 2
    py0 = 282
    _draw_phone_frame(canvas, screen, (px0, py0, px0 + sw + 40, py0 + sh + 40), accent_rgb)
    _draw_footer_watermark(canvas, 1, total_slides, accent_rgb)

    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"{pack['name']} — Full-bleed Wallpaper, Lock Screen & Notification Card Art",
    )


def _render_slide_quick_panel(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    card_night: Image.Image | None,
    card_day: Image.Image | None,
    qs_icons: list[tuple[str, Image.Image]],
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    _draw_header(
        canvas,
        pack["name"],
        "Quick Panel Full-Color Tiles · Brightness Bar · Light & Dark Notification Art",
        "QUICK PANEL & NOTIFICATIONS",
        accent_rgb,
        swatches,
    )

    sw, sh = 660, 1360
    screen = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if wallpaper is not None:
        wp = ImageOps.fit(wallpaper, (sw, sh), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=32))
        veil = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 200))
        screen = Image.alpha_composite(wp, veil)

    sd = ImageDraw.Draw(screen)
    _draw_status_bar(sd, sw, ink_rgb)

    # Quick panel header
    sd.text((40, 86), "12:45", fill=_rgba(ink_rgb, 250), font=_load_font(44, bold=True))
    sd.text((40, 138), "Sat, Dec 5", fill=_rgba(ink_rgb, 180), font=_load_font(24, bold=False))

    # Top Quick Panel Tile Container (4x3 grid of real full-color QS glyphs from the pack!)
    box_x0, box_y0, box_x1, box_y1 = 30, 192, sw - 30, 628
    sd.rounded_rectangle(
        [box_x0, box_y0, box_x1, box_y1],
        radius=38,
        fill=_rgba(card_rgb, 228),
        outline=_rgba(accent_rgb, 120),
        width=3,
    )

    # Pick 12 distinct visually interesting QS glyphs (spread across the atlas)
    chosen_qs: list[Image.Image] = []
    if qs_icons:
        step = max(1, len(qs_icons) // 12)
        for i in range(0, len(qs_icons), step):
            chosen_qs.append(qs_icons[i][1])
            if len(chosen_qs) >= 12:
                break

    cols, rows = 4, 3
    cell_w = (box_x1 - box_x0 - 48) // cols
    cell_h = (box_y1 - box_y0 - 44) // rows
    active_indices = {0, 1, 2, 4, 5, 7, 9, 10}
    for idx in range(cols * rows):
        c = idx % cols
        r = idx // cols
        cx = box_x0 + 24 + c * cell_w + cell_w // 2
        cy = box_y0 + 22 + r * cell_h + cell_h // 2
        rad = 48
        is_on = idx in active_indices
        circle_fill = _rgba(accent_rgb if idx % 2 == 0 else second_rgb, 235) if is_on else _rgba(_blend(card_rgb, ink_rgb, 0.14), 220)
        sd.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=circle_fill, outline=_rgba(ink_rgb, 45), width=2)
        if idx < len(chosen_qs):
            icon_sz = 64
            tile = chosen_qs[idx].resize((icon_sz, icon_sz), Image.Resampling.LANCZOS)
            mask = _rounded_mask((icon_sz, icon_sz), icon_sz // 2)
            screen.paste(tile, (cx - icon_sz // 2, cy - icon_sz // 2), mask)

    # Alternate Brightness Slider Bar with gradient fill
    by0, by1 = 656, 738
    sd.rounded_rectangle([30, by0, sw - 30, by1], radius=41, fill=_rgba(card_rgb, 230), outline=_rgba(accent_rgb, 120), width=2)
    sd.rounded_rectangle([46, by0 + 16, sw - 160, by1 - 16], radius=25, fill=_rgba(accent_rgb, 240))
    sd.text((70, by0 + 24), "Brightness · Pack Accent", fill=(10, 14, 22, 235), font=_load_font(22, bold=True))

    # Dark Mode Notification Card Art
    y_cursor = 768
    if card_night is not None:
        sd.text((40, y_cursor), "DARK MODE NOTIFICATION CARD", fill=_rgba(ink_rgb, 185), font=_load_font(20, bold=True))
        y_cursor += 30
        _paste_rounded(screen, card_night, (30, y_cursor, sw - 30, y_cursor + 236), 34)
        sd.rounded_rectangle([30, y_cursor, sw - 30, y_cursor + 236], radius=34, outline=_rgba(accent_rgb, 210), width=4)
        y_cursor += 260

    # Light Mode Notification Card Art
    if card_day is not None:
        sd.text((40, y_cursor), "LIGHT MODE NOTIFICATION CARD", fill=_rgba(ink_rgb, 185), font=_load_font(20, bold=True))
        y_cursor += 30
        _paste_rounded(screen, card_day, (30, y_cursor, sw - 30, min(sh - 30, y_cursor + 236)), 34)
        sd.rounded_rectangle([30, y_cursor, sw - 30, min(sh - 30, y_cursor + 236)], radius=34, outline=_rgba(second_rgb, 210), width=4)

    px0 = (CANVAS_W - (sw + 40)) // 2
    py0 = 282
    _draw_phone_frame(canvas, screen, (px0, py0, px0 + sw + 40, py0 + sh + 40), accent_rgb)
    _draw_footer_watermark(canvas, 2, total_slides, accent_rgb)

    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"{pack['name']} — Full-Color Quick Panel Tiles & Light/Dark Notification Card Art",
    )


def _render_slide_settings(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    settings_bg: Image.Image | None,
    settings_header: Image.Image | None,
    settings_icons: list[tuple[str, Image.Image]],
    switch_tiles: list[tuple[str, Image.Image]],
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    _draw_header(
        canvas,
        pack["name"],
        "Settings Dashboard · Custom Icons · Card Outlines & Pack Switches",
        "SETTINGS & CONTROLS",
        accent_rgb,
        swatches,
    )

    sw, sh = 660, 1360
    screen = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    if settings_bg is not None:
        sbg = ImageOps.fit(settings_bg, (sw, sh), method=Image.Resampling.LANCZOS)
        veil = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 115))
        screen = Image.alpha_composite(sbg, veil)

    sd = ImageDraw.Draw(screen)
    _draw_status_bar(sd, sw, ink_rgb)

    # Collapsing Settings Header Banner (if available) or crisp One UI header
    if settings_header is not None:
        _paste_rounded(screen, settings_header, (28, 76, sw - 28, 290), 34)
        sd.rounded_rectangle([28, 76, sw - 28, 290], radius=34, outline=_rgba(accent_rgb, 175), width=3)
        sd.text((54, 212), "Settings", fill=(255, 255, 255, 250), font=_load_font(54, bold=True))
    else:
        sd.text((44, 150), "Settings", fill=_rgba(ink_rgb, 255), font=_load_font(62, bold=True))

    # Settings icon list card with real Settings icons from the pack
    card_y0, card_y1 = 316, 1020
    sd.rounded_rectangle(
        [28, card_y0, sw - 28, card_y1],
        radius=36,
        fill=_rgba(card_rgb, 224),
        outline=_rgba(accent_rgb, 165),
        width=3,
    )

    preferred_rows = ["Connections", "Notifications", "Display", "Wallpaper", "Lock screen", "Device care", "Battery", "Themes"]
    picked_rows: list[tuple[str, Image.Image]] = []
    used = set()
    for pref in preferred_rows:
        for lbl, img in settings_icons:
            if pref.lower() in lbl.lower() and lbl not in used:
                picked_rows.append((lbl, img))
                used.add(lbl)
                break
    for lbl, img in settings_icons:
        if len(picked_rows) >= 8:
            break
        if lbl not in used:
            picked_rows.append((lbl, img))
            used.add(lbl)

    f_row = _load_font(28, bold=True)
    ry = card_y0 + 26
    for idx, (lbl, tile) in enumerate(picked_rows[:8]):
        icon_sz = 62
        resized = tile.resize((icon_sz, icon_sz), Image.Resampling.LANCZOS)
        mask = _rounded_mask((icon_sz, icon_sz), 18)
        screen.paste(resized, (52, ry), mask)
        clean_lbl = lbl[:24] + ("…" if len(lbl) > 24 else "")
        sd.text((134, ry + 14), clean_lbl, fill=_rgba(ink_rgb, 245), font=f_row)
        if idx < 7:
            sd.line([(134, ry + 74), (sw - 54, ry + 74)], fill=_rgba(ink_rgb, 28), width=2)
        ry += 84

    # Switches showcase card at bottom of phone
    sw_y0, sw_y1 = 1044, sh - 34
    sd.rounded_rectangle(
        [28, sw_y0, sw - 28, sw_y1],
        radius=36,
        fill=_rgba(card_rgb, 232),
        outline=_rgba(second_rgb, 165),
        width=3,
    )
    sd.text((54, sw_y0 + 22), "PACK SWITCHES", fill=_rgba(accent_rgb, 240), font=_load_font(22, bold=True))
    sy = sw_y0 + 62
    for lbl, sw_img in switch_tiles[:3]:
        sd.text((54, sy + 14), f"Toggle · {lbl}", fill=_rgba(ink_rgb, 240), font=_load_font(25, bold=True))
        sw_res = sw_img.resize((124, 62), Image.Resampling.LANCZOS)
        screen.alpha_composite(sw_res, (sw - 180, sy))
        sy += 70

    px0 = (CANVAS_W - (sw + 40)) // 2
    py0 = 282
    _draw_phone_frame(canvas, screen, (px0, py0, px0 + sw + 40, py0 + sh + 40), accent_rgb)
    _draw_footer_watermark(canvas, 3, total_slides, accent_rgb)

    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"{pack['name']} — Settings Dashboard, Custom Icons & Pack Switches",
    )


def _render_slide_keyboard_and_dialer(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    keyboard_night: Image.Image | None,
    keyboard_day: Image.Image | None,
    dialpad_night: Image.Image | None,
    dial_icons: list[tuple[str, Image.Image]],
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    _draw_header(
        canvas,
        pack["name"],
        "Samsung Keyboard Light & Dark Skins · Phone Dialer & Action Buttons",
        "KEYBOARD & DIALER ART",
        accent_rgb,
        swatches,
    )

    # Dual phone layout side by side!
    sw, sh = 560, 1180
    # Left phone: Phone Dialer
    dial_scr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    dd = ImageDraw.Draw(dial_scr)
    _draw_status_bar(dd, sw, ink_rgb)
    dd.text((40, 118), "Phone", fill=_rgba(ink_rgb, 250), font=_load_font(44, bold=True))
    dd.text((126, 210), "555-0199", fill=_rgba(accent_rgb, 255), font=_load_font(56, bold=True))

    if dialpad_night is not None:
        _paste_rounded(dial_scr, dialpad_night, (26, 306, sw - 26, 970), 34)
        dd.rounded_rectangle([26, 306, sw - 26, 970], radius=34, outline=_rgba(accent_rgb, 150), width=3)

    # Dialer action buttons row at bottom
    if dial_icons:
        row_icons = dial_icons[:5]
        step = (sw - 64) // max(1, len(row_icons))
        for i, (_, d_img) in enumerate(row_icons):
            ix = 32 + i * step + (step - 84) // 2
            d_res = d_img.resize((84, 84), Image.Resampling.LANCZOS)
            mask = _rounded_mask((84, 84), 24)
            dial_scr.paste(d_res, (ix, 1020), mask)

    # Right phone: Samsung Keyboard Dark + Light Showcase
    kb_scr = Image.new("RGBA", (sw, sh), _rgba(bg_rgb, 255))
    kd = ImageDraw.Draw(kb_scr)
    _draw_status_bar(kd, sw, ink_rgb)
    kd.text((34, 96), "Samsung Keyboard", fill=_rgba(ink_rgb, 250), font=_load_font(38, bold=True))

    if keyboard_night is not None:
        kd.text((34, 162), "DARK MODE SKIN", fill=_rgba(accent_rgb, 235), font=_load_font(20, bold=True))
        _paste_rounded(kb_scr, keyboard_night, (24, 198, sw - 24, 620), 28)
        kd.rounded_rectangle([24, 198, sw - 24, 620], radius=28, outline=_rgba(accent_rgb, 160), width=3)

    if keyboard_day is not None:
        kd.text((34, 666), "LIGHT MODE SKIN", fill=_rgba(second_rgb, 235), font=_load_font(20, bold=True))
        _paste_rounded(kb_scr, keyboard_day, (24, 702, sw - 24, 1124), 28)
        kd.rounded_rectangle([24, 702, sw - 24, 1124], radius=28, outline=_rgba(second_rgb, 160), width=3)

    _draw_phone_frame(canvas, dial_scr, (86, 336, 86 + sw + 32, 336 + sh + 32), accent_rgb, bezel=16, outer_radius=58)
    _draw_phone_frame(canvas, kb_scr, (CANVAS_W - 86 - (sw + 32), 380, CANVAS_W - 86, 380 + sh + 32), second_rgb, bezel=16, outer_radius=58)
    _draw_footer_watermark(canvas, 4, total_slides, accent_rgb)

    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"{pack['name']} — Phone Dialer Keypad & Samsung Keyboard (Light + Dark)",
    )


def _render_slide_icon_looks(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    look_images: dict[str, Image.Image],
    layout: dict[str, Any] | None,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    _draw_header(
        canvas,
        pack["name"],
        "Tri-Look Icon Synthesis · My Files · Power Menu · Navigation & App Info",
        "FULL ICON & ART SHEET",
        accent_rgb,
        swatches,
    )

    d = ImageDraw.Draw(canvas)
    atlas_dims = layout.get("atlas", [720, 1254]) if layout else [720, 1254]
    parts_by_k = {p["k"]: p for p in (layout.get("parts") or [])} if layout else {}

    # Card 1: Tri-Look Comparison (Multicolor / Signature Color / Accent Tint)
    c1_y0, c1_y1 = 290, 910
    d.rounded_rectangle([72, c1_y0, CANVAS_W - 72, c1_y1], radius=38, fill=_rgba(card_rgb, 232), outline=_rgba(accent_rgb, 150), width=3)
    d.text((110, c1_y0 + 28), "TRI-LOOK CHROMATIC ICON SYNTHESIS", fill=_rgba(accent_rgb, 250), font=_load_font(26, bold=True))

    look_specs = [
        ("multicolor", "Multicolor"),
        ("signature", "Signature Color"),
        ("accent", "Accent Tint"),
    ]
    sample_part = parts_by_k.get("settingsicon") or (next(iter(parts_by_k.values())) if parts_by_k else None)
    row_y = c1_y0 + 82
    for key, label in look_specs:
        d.text((110, row_y + 4), label, fill=_rgba(ink_rgb, 245), font=_load_font(28, bold=True))
        img = look_images.get(key)
        if img is not None and sample_part is not None:
            tiles = _slice_atlas_tiles(img, sample_part, atlas_dims, limit=10)
            ix = 110
            for _, tile in tiles[:10]:
                t_res = tile.resize((104, 104), Image.Resampling.LANCZOS)
                mask = _rounded_mask((104, 104), 24)
                canvas.paste(t_res, (ix, row_y + 44), mask)
                ix += 122
        row_y += 174

    # Card 2: My Files, Power Menu, Navigation Bar & Lock Screen Artwork
    c2_y0, c2_y1 = 944, 1690
    d.rounded_rectangle([72, c2_y0, CANVAS_W - 72, c2_y1], radius=38, fill=_rgba(card_rgb, 232), outline=_rgba(second_rgb, 150), width=3)
    d.text((110, c2_y0 + 28), "MY FILES · POWER MENU · NAVIGATION · LOCK SCREEN ART", fill=_rgba(second_rgb, 250), font=_load_font(26, bold=True))

    multi_img = look_images.get("multicolor") or next(iter(look_images.values()), None)
    showcase_sections = [
        ("myfilesicon", "My Files", 10),
        ("powermenu", "Power Menu", 8),
        ("navbar", "Navigation Bar", 10),
        ("appinfo", "App Info & Lock Screen", 10),
    ]
    sy = c2_y0 + 82
    for part_k, heading, count in showcase_sections:
        part_def = parts_by_k.get(part_k)
        tiles: list[tuple[str, Image.Image]] = []
        if multi_img is not None and part_def is not None:
            tiles = _slice_atlas_tiles(multi_img, part_def, atlas_dims, limit=count)
        if part_k == "appinfo" and multi_img is not None and "lockscreen" in parts_by_k:
            lock_tiles = _slice_atlas_tiles(multi_img, parts_by_k["lockscreen"], atlas_dims, limit=3)
            tiles = tiles[:7] + lock_tiles
        d.text((110, sy), heading, fill=_rgba(ink_rgb, 240), font=_load_font(24, bold=True))
        ix = 110
        for _, tile in tiles[:10]:
            t_res = tile.resize((98, 98), Image.Resampling.LANCZOS)
            mask = _rounded_mask((98, 98), 22)
            canvas.paste(t_res, (ix, sy + 36), mask)
            ix += 120
        sy += 156

    _draw_footer_watermark(canvas, 5, total_slides, accent_rgb)
    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"{pack['name']} — Multicolor, Signature Color & Accent Tint + System Icons",
    )


def _render_slide_play_cta(
    pack: dict[str, Any],
    wallpaper: Image.Image | None,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
    play_store_url: str,
    total_slides: int,
    out_path: Path,
) -> RenderedSlide:
    canvas = _make_studio_backdrop(wallpaper, bg_rgb, accent_rgb, second_rgb)
    d = ImageDraw.Draw(canvas)

    # Center card
    cx0, cy0, cx1, cy1 = 120, 220, CANVAS_W - 120, CANVAS_H - 220
    d.rounded_rectangle([cx0, cy0, cx1, cy1], radius=52, fill=_rgba(card_rgb, 232), outline=_rgba(accent_rgb, 180), width=4)

    f_eyebrow = _load_font(30, bold=True)
    f_big = _load_font(74, bold=True)
    f_sub = _load_font(34, bold=False)

    eyebrow = "AVAILABLE IN #HEX NEXT"
    eb = d.textbbox((0, 0), eyebrow, font=f_eyebrow)
    d.text(((CANVAS_W - (eb[2] - eb[0])) // 2, cy0 + 110), eyebrow, fill=_rgba(accent_rgb, 255), font=f_eyebrow)

    title = pack["name"]
    tb = d.textbbox((0, 0), title, font=f_big)
    d.text(((CANVAS_W - (tb[2] - tb[0])) // 2, cy0 + 175), title, fill=(255, 255, 255, 255), font=f_big)

    sub = "Full One UI Custom Artwork · 50+ Packs · AI Themes"
    sb = d.textbbox((0, 0), sub, font=f_sub)
    d.text(((CANVAS_W - (sb[2] - sb[0])) // 2, cy0 + 285), sub, fill=(212, 222, 240, 230), font=f_sub)

    # Mini phone wallpaper showcase in middle
    if wallpaper is not None:
        mw, mh = 340, 620
        mx0 = (CANVAS_W - mw) // 2
        my0 = cy0 + 380
        _draw_phone_frame(canvas, wallpaper, (mx0, my0, mx0 + mw, my0 + mh), accent_rgb, bezel=12, outer_radius=42)

    # Official-layout crisp Google Play Store badge at bottom of card
    if PLAY_BADGE_PATH.is_file():
        badge = Image.open(PLAY_BADGE_PATH).convert("RGBA")
        bw = 740
        bh = int(round(badge.height * (bw / badge.width)))
        badge = badge.resize((bw, bh), Image.Resampling.LANCZOS)
        canvas.alpha_composite(badge, ((CANVAS_W - bw) // 2, cy1 - bh - 84))

    _draw_footer_watermark(canvas, total_slides, total_slides, accent_rgb)
    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return RenderedSlide(
        path=out_path,
        caption=f"Get #Hex Next on Google Play — Explore {pack['name']} & 50+ Theme Packs",
        outbound_url=play_store_url,
    )


def render_theme_gallery(
    pack: dict[str, Any],
    layout: dict[str, Any] | None,
    *,
    repo_root: Path,
    out_dir: Path,
    settings: dict[str, Any],
    packs_zip_dir: Path | None = None,
) -> tuple[list[RenderedSlide], list[str]]:
    """Renders all high-resolution lossless PNG slides for a single theme pack."""
    pack_id = pack["id"]
    pack_dir = repo_root / "assets" / "themes" / pack_id
    out_dir.mkdir(parents=True, exist_ok=True)

    colors = pack.get("colors", {})
    bg_rgb = _hex_to_rgb(colors.get("bg", "#0A0E18"))
    card_rgb = _hex_to_rgb(colors.get("card", "#161E30"))
    ink_rgb = _hex_to_rgb(colors.get("ink", "#FFFFFF"), (255, 255, 255))
    accent_rgb = _hex_to_rgb(colors.get("accent", "#4FD1FF"), (79, 209, 255))
    second_rgb = _hex_to_rgb(colors.get("second", "#A998FF"), (169, 152, 255))
    page_accent_rgb = _hex_to_rgb(colors.get("pageAccent", "#006A8A"), (0, 106, 138))
    swatches = [accent_rgb, second_rgb, card_rgb, bg_rgb, page_accent_rgb]

    pack_zip: zipfile.ZipFile | None = None
    if packs_zip_dir is not None:
        zip_path = packs_zip_dir / f"{pack_id}.zip"
        if zip_path.is_file():
            pack_zip = zipfile.ZipFile(zip_path, "r")

    try:
        wallpaper = _open_pack_image(
            pack_dir,
            "wallpaper.webp",
            pack_zip,
            ("wallpaper.png", "wallpaper.webp", "wallpaper.jpg"),
        )
        card_night = _open_pack_image(
            pack_dir,
            "card-night.webp",
            pack_zip,
            ("notification/card_night.png", "card_night.png"),
        )
        card_day = _open_pack_image(
            pack_dir,
            "card.webp",
            pack_zip,
            ("notification/card_day.png", "notification/card.png", "card.png"),
        )
        settings_bg = _open_pack_image(
            pack_dir,
            "settings-bg-night.webp",
            pack_zip,
            ("settings/bg_night.png",),
        ) or _open_pack_image(pack_dir, "settings-bg.webp", pack_zip, ("settings/bg_day.png",))
        settings_header = _open_pack_image(
            pack_dir,
            "settings-header-night.webp",
            pack_zip,
            ("settings/header_night.png",),
        ) or _open_pack_image(pack_dir, "settings-header.webp", pack_zip, ("settings/header_day.png",))
        keyboard_night = _open_pack_image(
            pack_dir,
            "keyboard-night.webp",
            pack_zip,
            ("keyboard/bg_night.png", "keyboard_night.png"),
        )
        keyboard_day = _open_pack_image(
            pack_dir,
            "keyboard.webp",
            pack_zip,
            ("keyboard/bg_day.png", "keyboard.png"),
        )
        dialpad_night = _open_pack_image(
            pack_dir,
            "dialpad-night.webp",
            pack_zip,
            ("dialpad_night.png",),
        ) or _open_pack_image(pack_dir, "dialpad.webp", pack_zip, ("dialpad.png",))

        look_images: dict[str, Image.Image] = {}
        for lk_key in ("multicolor", "signature", "accent"):
            im = _open_pack_image(pack_dir, f"look-{lk_key}.webp")
            if im is not None:
                look_images[lk_key] = im

        parts_img = _open_pack_image(pack_dir, "parts.webp")
    finally:
        if pack_zip is not None:
            pack_zip.close()

    available_pics = [p.name for p in pack_dir.glob("*.webp")] if pack_dir.is_dir() else []

    atlas_dims = layout.get("atlas", [720, 1254]) if layout else [720, 1254]
    parts_by_k = {p["k"]: p for p in (layout.get("parts") or [])} if layout else {}
    multi_img = look_images.get("multicolor") or next(iter(look_images.values()), None)

    qs_icons = _slice_atlas_tiles(multi_img, parts_by_k["qsglyph"], atlas_dims, limit=60) if (multi_img and "qsglyph" in parts_by_k) else []
    settings_icons = _slice_atlas_tiles(multi_img, parts_by_k["settingsicon"], atlas_dims, limit=40) if (multi_img and "settingsicon" in parts_by_k) else []
    lock_icons = _slice_atlas_tiles(multi_img, parts_by_k["lockscreen"], atlas_dims, limit=3) if (multi_img and "lockscreen" in parts_by_k) else []

    switch_tiles: list[tuple[str, Image.Image]] = []
    dial_icons: list[tuple[str, Image.Image]] = []
    if parts_img is not None and layout and layout.get("modes"):
        sheet_meta = layout.get("sheet", ["parts.webp", 8, 7])
        night_mode = next((m for m in layout["modes"] if m.get("k") == "night"), layout["modes"][0])
        for lbl, c, r in night_mode.get("switches", []):
            tile = _slice_parts_tile(parts_img, sheet_meta, int(c), int(r), span_cols=2)
            if tile is not None:
                switch_tiles.append((str(lbl), tile))
        for lbl, c, r in night_mode.get("dial", []):
            tile = _slice_parts_tile(parts_img, sheet_meta, int(c), int(r), span_cols=1)
            if tile is not None:
                dial_icons.append((str(lbl), tile))

    play_url = str(settings.get("play_store_url") or "").strip()
    website_url = str(settings.get("website_url") or "https://bingblop.github.io/hexnext-site/").strip()
    include_play_slide = bool(play_url and settings.get("include_play_badge_slide", True))
    total_slides = 6 if include_play_slide else 5

    slides: list[RenderedSlide] = [
        _render_slide_hero(
            pack, wallpaper, card_night, card_day, lock_icons,
            bg_rgb, card_rgb, accent_rgb, second_rgb, swatches,
            total_slides, out_dir / f"{pack_id}-01-hero.png",
        ),
        _render_slide_quick_panel(
            pack, wallpaper, card_night, card_day, qs_icons,
            bg_rgb, card_rgb, ink_rgb, accent_rgb, second_rgb, swatches,
            total_slides, out_dir / f"{pack_id}-02-quick-panel.png",
        ),
        _render_slide_settings(
            pack, wallpaper, settings_bg, settings_header, settings_icons, switch_tiles,
            bg_rgb, card_rgb, ink_rgb, accent_rgb, second_rgb, swatches,
            total_slides, out_dir / f"{pack_id}-03-settings.png",
        ),
        _render_slide_keyboard_and_dialer(
            pack, wallpaper, keyboard_night, keyboard_day, dialpad_night, dial_icons,
            bg_rgb, card_rgb, ink_rgb, accent_rgb, second_rgb, swatches,
            total_slides, out_dir / f"{pack_id}-04-keyboard-dialer.png",
        ),
        _render_slide_icon_looks(
            pack, wallpaper, look_images, layout,
            bg_rgb, card_rgb, ink_rgb, accent_rgb, second_rgb, swatches,
            total_slides, out_dir / f"{pack_id}-05-icon-looks.png",
        ),
    ]

    # Attach website outbound URL to the first slide so tapping links cleanly to the site
    slides[0] = RenderedSlide(path=slides[0].path, caption=slides[0].caption, outbound_url=website_url)

    if include_play_slide:
        slides.append(
            _render_slide_play_cta(
                pack, wallpaper, bg_rgb, card_rgb, accent_rgb, second_rgb,
                play_url, total_slides, out_dir / f"{pack_id}-06-google-play.png",
            )
        )

    return slides, available_pics
