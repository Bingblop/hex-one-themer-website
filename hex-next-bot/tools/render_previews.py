#!/usr/bin/env python3
"""Parallel high-resolution website-style artwork renderer for the Hex One Themer Devvit bot.

Generates 16 crisp, frameless, website-style custom artwork slides per theme pack (no phone frames
or mockups), matching the exact visual style of https://hex-one-themer.com/:

  01  Pack Wallpaper (Cover picture in the Reddit post)
  02  Frameless Icons (Unique) — All 31 Settings dashboard icons + 24 other app icons sample
  03  Frameless Icons (Universal / Generic) — All 31 Settings dashboard icons + 24 other app icons
  04  Framed Icons (Unique) — All 31 Settings dashboard icons + 24 other app icons sample
  05  Framed Icons (Universal / Generic) — All 31 Settings dashboard icons + 24 other app icons
  06  Dark Mode Stacked — Settings Header, Notification Card & Samsung Keyboard (Dark)
  07  Light Mode Stacked — Settings Header, Notification Card & Samsung Keyboard (Light)
  08  Settings Background Split — Dark Mode (left) & Light Mode (right) with center dividing line
  09  Quick Panel / QS Tile 3D Art — All Quick Panel 3D glyphs on one page
  10  Flat Quick Panel Icons — All Flat Quick Panel glyphs on active pack tiles
  11  Lock Screen Art — Clock Art, Lock/Unlock & Fingerprint Icons, Fingerprint Unlock Animation
  12  Lock Screen PIN & Pattern — Custom PIN Keypad & Custom Pattern Dots stacked
  13  Controls (Dark & Light) — Custom Switches, One UI Switches, Checkboxes, Radios & Scrubbers
  14  Multicolor Status Bar Art — Dark & Light live strips + 20 featured icons (300+ per pack)
  15  More Custom Art — Phone Dialer (Dark & Light), Volume/Brightness Bars, Nav Bar & Dialog Boxes
  16  Application Icons — All 103 custom Samsung & Google application icons with labels
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import hashlib
import json
import math
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

BOT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BOT_DIR.parent

CANVAS_W = 1080
CANVAS_H = 1350

# Short, plain-English visual descriptions for all theme packs.
# Focuses strictly on look, palette vibe, and icon quality — zero jargon, zero design process, zero AI mention.
PACK_DESCRIPTIONS: dict[str, str] = {
    "galaxy": "Deep-space blacks lit by vivid saber blues, electric yellows, and starry glow. Crisp, high-contrast multicolor icons stand out sharply across every dark and light screen.",
    "heroes": "Bold comic-book reds, royal blues, and golden yellow accents bursting with heroic energy. Clean, punchy icons pop with sharp outlines and vivid color depth.",
    "kameha": "Blazing orange and super-gold energy tones set against deep midnight navy. High-detail, vibrant icons bring bold contrast and crisp edges to every menu.",
    "anime": "Vibrant neon pink, violet, and cyan stage glow paired with dreamy starlight accents. Glossy, colorful icons look crisp, playful, and sharp on every surface.",
    "athletics": "Stadium-night navy energized with bright orange, electric blue, and crisp lime highlights. Clean, bold icons stay super legible and sharp in both dark and light modes.",
    "beachday": "Warm golden sand, turquoise surf, and sunny coral tones for a bright coastal feel. Cheerful, crisp icons keep every menu looking fresh, colorful, and easy to read.",
    "medieval": "Rich torchlit oak, stone charcoal, royal crimson, and gleaming gold accents. Detailed crest-inspired icons bring warm depth and sharp clarity across the interface.",
    "aquatica": "Deep ocean blues illuminated by glowing teal reefs and soft coral highlights. Luminous, crisp icons stay vivid and easy to spot on both dark and light panels.",
    "rainforest": "Deep canopy greens paired with bright lime foliage and warm tropical amber accents. Lush, sharp multicolor icons bring rich color and crisp detail to every screen.",
    "arcticfreeze": "Crystalline ice blues, polar navy, and frosted aurora violet highlights. Clean, razor-sharp icons gleam with cool contrast across dark and light menus.",
    "fluffkins": "Cozy pastel pinks, soft lavender, and sky-blue cloud tones with warm plush charm. Cute, bright icons stay clean, sharp, and effortless to read everywhere.",
    "galactica": "Swirling violet nebulae, magenta starfields, and cosmic cyan accents on deep space black. Vivid, sharp icons shine with rich glow and crisp legibility.",
    "magical": "Enchanted midnight purples accented with sparkling gold and dreamy pastel rose. Crisp, luminous icons give every menu a bright storybook shimmer.",
    "america": "Classic midnight blue, bold crimson red, and crisp starlight white with festive energy. Clean, high-contrast icons stand out sharply across every screen.",
    "earth": "Deep orbital blues and lush emerald greens bathed in warm sunrise light. Crisp, natural multicolor icons bring clean balance and clarity to dark and light views.",
    "bluedudes": "Playful sky-blue and storybook forest tones accented with bright mushroom reds and soft white. Cheerful, sharp icons keep every row colorful and easy to scan.",
    "nostalgia": "Bold 90s throwback purples paired with electric orange, bright lime, and teal pops. Fun, high-contrast icons stay crisp and punchy across every menu.",
    "videogames1": "Bright retro-arcade reds, sunny gold coins, and vivid primary colors on deep navy. Sharp, playful icons pop with crisp edges and cheerful clarity.",
    "videogames2": "Cinematic midnight blues lit by electric cyan glow and cool metallic tones. Sleek, high-detail icons stay razor-sharp and readable on dark and light screens.",
    "pocketmonsters": "Energetic cobalt blues, bright lightning yellow, and fiery red adventure accents. Crisp, vibrant multicolor icons look lively and unmistakable across every screen.",
    "weather": "Stormy slate blues lit by sky cyan and bright golden sunbreaks. Clean, sharp icons bring crisp contrast and an airy, polished look to every menu.",
    "autumn": "Cozy espresso browns warmed by maple orange, crimson leaf reds, and golden amber. Rich, crisp icons deliver inviting seasonal color with sharp clarity.",
    "junkfood": "Sweet berry plum paired with cotton-candy pink, mint, and glossy sprinkle colors. Bright, playful icons pop with clean shapes and crisp detail.",
    "luxurycars": "Sleek carbon black accented with gleaming champagne gold and glossy crimson highlights. Ultra-clean, refined icons deliver sharp contrast and a high-end finish.",
    "heartattack": "Bold diner reds, warm cheddar gold, and rich dark espresso backdrops. Vivid, crisp icons pack punchy color and sharp detail into every menu.",
    "sky": "Calm azure and powder blues brightened by soft cloud whites and warm golden sunbeams. Crisp, airy icons keep both dark and light screens clean and effortless to read.",
    "upsetbirds": "Lively navy skies paired with bold cartoon red, sunny yellow, and sky-blue pops. Crisp, expressive icons stand out immediately with clean lines and vivid color.",
    "zombieplanters": "Playful midnight garden greens lit by neon leaf lime and sunny marigold accents. Bold, sharp icons bring punchy color and crisp clarity to every screen.",
    "fantasy": "Deep emerald forest tones enriched with antique gold and warm ember orange. Rich, crisp icons pair atmospheric color with sharp, clean legibility.",
    "mmo": "Deep midnight navy paired with glowing quest gold, royal blue, and bold crimson banners. Crisp, chunky multicolor icons stand out clearly across dark and light screens.",
    "ff": "Deep sapphire blues accented with luminous crystal cyan and soft silver-violet light. Crisp, elegant icons shine with clean contrast and refined detail.",
    "pixelized": "Clean dark charcoal and crisp light surfaces accented with soft sky blue and fresh mint green. Minimal, sharp icons keep every menu sleek, balanced, and easy to scan.",
    "miui": "Smooth slate charcoal paired with lively tangerine orange and crisp aqua accents. Clean, bright icons stay bold, modern, and effortless to read.",
    "apples": "True-black dark mode and bright clean light mode paired with vibrant ocean blue and fresh green. Glossy, super-crisp icons bring sharp polish to every screen.",
    "color": "Crisp obsidian and pure white surfaces brightened with fresh emerald green and vivid sky blue. Clean, balanced icons pop with sharp shapes and high clarity.",
    "hyper": "Pure-black surfaces lit by electric royal blue and energetic orange accents. Smooth, glowing icons stay ultra-crisp and vibrant across both dark and light screens.",
    "computer": "Cool graphite darks and clean light surfaces accented with luminous sky blue and fresh green. Frosted, sharp icons bring crisp clarity and a sleek desktop feel.",
    "mac": "Refined graphite gray paired with smooth periwinkle indigo and warm amber accents. Glossy, clean icons deliver razor-sharp detail and calm contrast everywhere.",
    "fruity": "Deep berry purple energized with juicy citrus orange, zesty lime, and bright melon hues. Crisp, vibrant icons look fresh, colorful, and super clear on every screen.",
    "beanie": "Warm plum tones brightened by soft rose pink and playful pastel lavender accents. Cozy, crisp icons keep every menu friendly, colorful, and sharp.",
    "stoneage": "Warm earth browns and carved sandstone tones accented with fiery orange and turquoise. Bold, high-contrast icons stand out with crisp edges and rugged warmth.",
    "future": "Retro-futuristic midnight navy lit by bright atomic teal and warm coral accents. Sleek, sharp icons bring clean lines and vivid contrast across dark and light screens.",
    "oz": "Deep emerald greens sparkling with vivid jewel tones, ruby red, and bright rose highlights. Crisp, radiant icons shine with rich color and sharp definition.",
    "steroids": "Bold midnight slate energized by vivid electric blue and bright emerald accents. Chunky, glossy 3D-style icons pop with ultra-sharp depth and crystal-clear contrast.",
    "oceanlife": "Open-water navy illuminated by bright surf cyan and warm sunlit coral hues. Clean, crisp icons stay refreshing, colorful, and easy to read on every panel.",
    "safari": "Rich savanna earth tones accented with warm sunset amber and fresh acacia green. Warm, crisp icons bring bold contrast and natural clarity to every screen.",
    "overdrive": "Midnight black-navy charged with neon racing green and electric cyan highlights. Razor-sharp glowing icons deliver high-voltage contrast across dark and light modes.",
    "afterglow": "Smooth twilight charcoal glowing with soft periwinkle blue and warm coral-pink light. Sleek, crisp icons pair subtle neon edges with effortless readability.",
    "rockpaperscissors": "Pure obsidian black cut through with punchy neon lime and warm gold accents. Ultra-sharp line icons glow brightly with bold contrast on every screen.",
    "titanium": "Stealth true black accented with brushed warm titanium gold and muted olive green. Ultra-clean, precision icons look crisp, understated, and razor-sharp.",
    "parasite": "Moody charcoal ink-wash textures and deep teal smoke on pitch-black surfaces, sparked with electric cyan-blue and bright mint highlights. Razor-sharp neon icons leap off every dark and light screen.",
    "aosp": "Deep ocean-teal wave tones paired with classic charcoal, clean white, and vibrant Android blue accents. Ultra-clean, sharp icons keep every menu minimal, timeless, and effortless to read.",
    "picasso": "Sleek dark monochrome geometry contrasted with bold neon lime, bright aqua, and vivid gallery colors. Striking, ultra-crisp multicolor icons bring high-energy clarity to every screen.",
    "dc": "Midnight city blues energized by heroic crimson, bold cobalt, and gleaming gold comic highlights. Sharp, high-contrast multicolor icons pop with crisp ink lines across dark and light screens.",
    "hogwart": "Gold light spills from the towers of a moonlit academy onto a deep blue lake. Emerald and sapphire icons echo the stained glass, with fine brass edges and tiny stars.",
}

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

# Authentic One UI Settings dashboard ordering for the 31 top-level Settings dashboard icons.
SETTINGS_DASHBOARD_ORDER: list[tuple[str, str]] = [
    ("connections", "Connections"),
    ("multi devices", "Connected"),
    ("modes", "Modes"),
    ("sound", "Sound"),
    ("notifications", "Notifications"),
    ("display", "Display"),
    ("wallpaper", "Wallpaper"),
    ("themes", "Themes"),
    ("home screen", "Home Screen"),
    ("lock screen", "Lock Screen"),
    ("biometrics and security", "Security"),
    ("privacy", "Privacy"),
    ("location", "Location"),
    ("emergency", "Safety"),
    ("cloud and account", "Accounts"),
    ("services", "Google"),
    ("ai features", "Galaxy AI"),
    ("advanced feature", "Advanced"),
    ("digital wellbeing", "Wellbeing"),
    ("parental controls", "Parental"),
    ("device care", "Device Care"),
    ("battery", "Battery"),
    ("applications", "Apps"),
    ("general device management", "General"),
    ("accessibility", "Accessibility"),
    ("software update", "Update"),
    ("tips", "Tips"),
    ("user manual", "Manual"),
    ("about", "About Phone"),
    ("warranty care", "Warranty"),
    ("settings development", "Developer"),
]

# 24 curated cross-One-UI sample icons (Galaxy AI, Accessibility, My Files, Power Menu, App Info).
OTHER_APP_ICON_SAMPLES: list[tuple[str, tuple[str, ...], str]] = [
    # Row 1: Galaxy AI (4) + Accessibility (4)
    ("galaxy_ai", ("hx ai galaxy ai",), "Galaxy AI"),
    ("galaxy_ai", ("hx ai ai brief",), "Now Brief"),
    ("galaxy_ai", ("hx ai ai call",), "Call Assist"),
    ("galaxy_ai", ("hx ai ai notes", "hx ai ai waveform"), "Note Assist"),
    ("a11y", ("accessibility setting list ic visibility", "visibility"), "Vision"),
    ("a11y", ("accessibility setting list ic hearing", "hearing"), "Hearing"),
    ("a11y", ("a11y setting talkback", "talkback"), "TalkBack"),
    ("a11y", ("accessibility setting list ic interaction", "interaction"), "Dexterity"),
    # Row 2: My Files (8)
    ("myfiles", ("images", "image"), "Images"),
    ("myfiles", ("video", "videos"), "Videos"),
    ("myfiles", ("audio",), "Audio"),
    ("myfiles", ("documents", "document"), "Docs"),
    ("myfiles", ("download", "downloads"), "Downloads"),
    ("myfiles", ("apk",), "APKs"),
    ("myfiles", ("folder", "internal storage"), "Folders"),
    ("myfiles", ("internal storage", "cloud drive", "recent"), "Storage"),
    # Row 3: Power Menu (4) + App Info (4)
    ("power", ("power off",), "Power Off"),
    ("power", ("restart",), "Restart"),
    ("power", ("emergency sos", "emergency mode"), "SOS"),
    ("power", ("lockdown", "safe mode"), "Lockdown"),
    ("appinfo", ("app info button open", "open"), "Open"),
    ("appinfo", ("app info button force stop", "force stop"), "Force Stop"),
    ("appinfo", ("app info button clear storage", "clear storage", "clear"), "Storage"),
    ("appinfo", ("app info button uninstall", "uninstall"), "Uninstall"),
]

ICON_SLIDE_SPECS: list[tuple[str, str, str, str, str]] = [
    (
        "02-icons-frameless-unique",
        "look-uniqueframeless.webp",
        "FRAMELESS ICONS (UNIQUE)",
        "Frameless Icons (Unique)",
        "All 31 Settings Dashboard Icons + Other App Icons Sample",
    ),
    (
        "03-icons-frameless-universal",
        "look-regularframeless.webp",
        "FRAMELESS ICONS (UNIVERSAL)",
        "Frameless Icons (Universal / Generic)",
        "All 31 Settings Dashboard Icons + Other App Icons Sample",
    ),
    (
        "04-icons-framed-unique",
        "look-uniqueframed.webp",
        "FRAMED ICONS (UNIQUE)",
        "Framed Icons (Unique)",
        "All 31 Settings Dashboard Icons + Other App Icons Sample",
    ),
    (
        "05-icons-framed-universal",
        "look-regularframed.webp",
        "FRAMED ICONS (UNIVERSAL)",
        "Framed Icons (Universal / Generic)",
        "All 31 Settings Dashboard Icons + Other App Icons Sample",
    ),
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


def _ink_on(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return (16, 20, 28) if _rel_luminance(rgb) > 0.4 else (255, 255, 255)


def _readable_accent(
    accent: tuple[int, int, int],
    bg: tuple[int, int, int],
    fallback: tuple[int, int, int],
    min_ratio: float = 3.6,
) -> tuple[int, int, int]:
    """Returns [accent] if it meets [min_ratio] against [bg], else blends smoothly toward [fallback]."""
    if _contrast_ratio(accent, bg) >= min_ratio:
        return accent
    for step in range(1, 11):
        cand = _blend(accent, fallback, step / 10.0)
        if _contrast_ratio(cand, bg) >= min_ratio:
            return cand
    return fallback if _contrast_ratio(fallback, bg) >= _contrast_ratio(_ink_on(bg), bg) else _ink_on(bg)


_FONT_LOCAL = threading.local()


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cache: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] | None = getattr(
        _FONT_LOCAL, "cache", None
    )
    if cache is None:
        cache = {}
        _FONT_LOCAL.cache = cache
    key = (size, bold)
    if key in cache:
        return cache[key]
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
    cache[key] = font
    return font


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    w, h = size
    mask = Image.new("L", (w * 2, h * 2), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=radius * 2, fill=255)
    return mask.resize((w, h), Image.Resampling.LANCZOS)


def _paste_rounded(
    base: Image.Image,
    img: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    centering: tuple[float, float] = (0.5, 0.5),
) -> None:
    x0, y0, x1, y1 = box
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    fitted = ImageOps.fit(img.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS, centering=centering)
    mask = _rounded_mask((w, h), radius)
    r, g, b, a = fitted.split()
    a = ImageChops.multiply(a, mask)
    base.alpha_composite(Image.merge("RGBA", (r, g, b, a)), (x0, y0))


def _paste_contained_rounded(
    base: Image.Image,
    img: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    bg_fill: tuple[int, int, int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Draws [img] proportionally inside [box] without cropping, optionally on a rounded fill."""
    x0, y0, x1, y1 = box
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    if bg_fill is not None:
        ImageDraw.Draw(base, "RGBA").rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=bg_fill)
    rgba = img.convert("RGBA")
    scale = min(w / max(1, rgba.width), h / max(1, rgba.height))
    nw = max(1, int(round(rgba.width * scale)))
    nh = max(1, int(round(rgba.height * scale)))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = x0 + (w - nw) // 2
    oy = y0 + (h - nh) // 2
    inner_r = min(radius, max(6, min(nw, nh) // 16))
    _alpha_paste_clipped(base, resized, (ox, oy), radius=inner_r)
    return (ox, oy, ox + nw, oy + nh)


def _alpha_paste_clipped(
    base: Image.Image,
    img: Image.Image,
    xy: tuple[int, int],
    radius: int | None = None,
) -> None:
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


def _save_highest_quality(canvas: Image.Image, out_dir: Path, stem: str, force_png: bool = False) -> tuple[str, str]:
    """Saves deterministic highest-quality slide and returns (filename, 8-char content SHA-256)."""
    rgb = canvas.convert("RGB")
    if force_png:
        path = out_dir / f"{stem}.png"
        rgb.save(path, "PNG", optimize=True)
    else:
        path = out_dir / f"{stem}.jpg"
        rgb.save(path, "JPEG", quality=96, subsampling=0, optimize=True)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    return path.name, digest


def _slice_atlas_all(
    atlas_img: Image.Image,
    part: dict[str, Any],
    atlas_dims: list[int] | None,
    expected_bg: tuple[int, int, int],
) -> list[tuple[str, Image.Image]]:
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


def _slice_flat_qs(
    flat_img: Image.Image | None,
    flat_meta: list[Any] | None,
) -> list[tuple[str, Image.Image]]:
    return _slice_status_bar(flat_img, flat_meta)


# --- Website-style canvas, header, cards, pills & footer (NO phone frames!) -------------------

def _make_site_canvas(
    base_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    *,
    light: bool = False,
) -> Image.Image:
    """Clean solid website canvas matching `.pack-body` (no phone frame or blurred wallpaper)."""
    bg = _blend(base_rgb, (246, 248, 252), 0.10) if light else _blend(base_rgb, (8, 10, 16), 0.14)
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), _rgba(bg, 255))
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rectangle([0, 0, CANVAS_W, 5], fill=_rgba(accent_rgb, 240))
    return canvas


def _draw_site_header(
    canvas: Image.Image,
    pack_name: str,
    subtitle: str,
    badge: str,
    accent_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    *,
    light: bool = False,
) -> None:
    d = ImageDraw.Draw(canvas, "RGBA")
    f_badge = _load_font(16, bold=True)
    f_title = _load_font(40, bold=True)

    bx, by = 40, 26
    bb = d.textbbox((0, 0), badge, font=f_badge)
    pw = (bb[2] - bb[0]) + 28
    d.rounded_rectangle([bx, by, bx + pw, by + 32], radius=16, fill=_rgba(accent_rgb, 235))
    badge_ink = _ink_on(accent_rgb)
    d.text((bx + 14, by + 6), badge, fill=_rgba(badge_ink, 255), font=f_badge)

    # 6 website-style `.swatches` chips on top-right
    sx = CANVAS_W - 40
    border = (0, 0, 0, 56) if light else (255, 255, 255, 76)
    for col in reversed(swatches[:6]):
        d.rounded_rectangle([sx - 30, by + 1, sx, by + 31], radius=9, fill=_rgba(col, 255), outline=border, width=1)
        sx -= 38

    d.text((40, 64), pack_name, fill=_rgba(ink_rgb, 255), font=f_title)
    max_sub_w = CANVAS_W - 80
    sub_size = 18
    f_sub = _load_font(sub_size, bold=False)
    while sub_size > 13:
        sb = d.textbbox((0, 0), subtitle, font=f_sub)
        if (sb[2] - sb[0]) <= max_sub_w:
            break
        sub_size -= 1
        f_sub = _load_font(sub_size, bold=False)
    sub_alpha = 185 if light else 198
    d.text((40, 112), subtitle, fill=_rgba(ink_rgb, sub_alpha), font=f_sub)


def _draw_site_footer(
    canvas: Image.Image,
    idx: int,
    total: int,
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    *,
    light: bool = False,
) -> None:
    d = ImageDraw.Draw(canvas, "RGBA")
    f = _load_font(16, bold=True)
    left_txt = "Hex One Themer · hex-one-themer.com"
    d.text((40, CANVAS_H - 36), left_txt, fill=_rgba(ink_rgb, 155 if light else 170), font=f)
    lbl = f"{idx} / {total}"
    bb = d.textbbox((0, 0), lbl, font=f)
    num_rgb = accent_rgb if _contrast_ratio(accent_rgb, (245, 247, 251) if light else (14, 18, 28)) >= 3.2 else ink_rgb
    d.text((CANVAS_W - 40 - (bb[2] - bb[0]), CANVAS_H - 36), lbl, fill=_rgba(num_rgb, 235), font=f)


def _draw_art_card(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    title: str,
    sub: str,
    *,
    fill_rgb: tuple[int, int, int],
    border_rgba: tuple[int, int, int, int],
    title_rgb: tuple[int, int, int],
    sub_rgb: tuple[int, int, int],
    radius: int = 24,
) -> int:
    """Draws a website `.art` container card with `.art-head` and returns the y-coordinate below header."""
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=_rgba(fill_rgb, 255), outline=border_rgba, width=2)
    f_t = _load_font(20, bold=True)
    f_s = _load_font(14, bold=True)
    d.text((x0 + 20, y0 + 14), title, fill=_rgba(title_rgb, 250), font=f_t)
    if sub:
        safe_sub = _readable_accent(sub_rgb, fill_rgb, title_rgb, min_ratio=3.6)
        sb = d.textbbox((0, 0), sub, font=f_s)
        sw = sb[2] - sb[0]
        tb = d.textbbox((0, 0), title, font=f_t)
        if x0 + 20 + (tb[2] - tb[0]) + 18 + sw < x1 - 20:
            d.text((x1 - 20 - sw, y0 + 18), sub, fill=_rgba(safe_sub, 235), font=f_s)
            return y0 + 48
        d.text((x0 + 20, y0 + 40), sub, fill=_rgba(safe_sub, 230), font=f_s)
        return y0 + 62
    return y0 + 46


def _draw_caption_pill(
    canvas: Image.Image,
    x: int,
    y: int,
    text: str,
    *,
    bg_rgba: tuple[int, int, int, int] = (10, 14, 22, 198),
    fg_rgba: tuple[int, int, int, int] = (255, 255, 255, 248),
    font_size: int = 15,
) -> int:
    """Website `.pics figcaption` translucent pill. Returns pill width."""
    d = ImageDraw.Draw(canvas, "RGBA")
    f = _load_font(font_size, bold=True)
    bb = d.textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + 24, th + 12
    d.rounded_rectangle([x, y, x + pw, y + ph], radius=ph // 2, fill=bg_rgba, outline=(255, 255, 255, 45), width=1)
    d.text((x + 12, y + (ph - th) // 2 - bb[1]), text, fill=fg_rgba, font=f)
    return pw


def _draw_pack_slider_bar(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    *,
    bar_art: Image.Image | None,
    fill_ratio: float,
    label: str,
    card_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    dark: bool,
) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    rad = h // 2
    d = ImageDraw.Draw(canvas, "RGBA")
    track_bg = _blend(card_rgb, (255, 255, 255) if dark else (0, 0, 0), 0.14)
    d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=_rgba(track_bg, 240), outline=_rgba(accent_rgb, 140), width=2)

    fill_w = max(h, int(w * max(0.25, min(0.95, fill_ratio))))
    fx1 = x0 + fill_w
    if bar_art is not None:
        _paste_rounded(canvas, bar_art, (x0 + 2, y0 + 2, fx1 - 2, y1 - 2), max(4, rad - 2))
        fill_sample = _sample_center_rgb(bar_art, accent_rgb)
    else:
        d.rounded_rectangle([x0 + 2, y0 + 2, fx1 - 2, y1 - 2], radius=max(4, rad - 2), fill=_rgba(accent_rgb, 240))
        fill_sample = accent_rgb

    kr = max(7, rad - 5)
    kx = fx1 - rad
    ky = (y0 + y1) // 2
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(255, 255, 255, 248), outline=_rgba(accent_rgb, 210), width=2)

    txt_rgb = (16, 20, 32) if _rel_luminance(fill_sample) >= 0.45 else (255, 255, 255)
    sh_rgba = (255, 255, 255, 130) if txt_rgb == (16, 20, 32) else (0, 0, 0, 155)
    f = _load_font(14 if h >= 38 else 12, bold=True)
    bb = d.textbbox((0, 0), label, font=f)
    ty = y0 + (h - (bb[3] - bb[1])) // 2 - bb[1]
    d.text((x0 + 16 + 1, ty + 1), label, fill=sh_rgba, font=f)
    d.text((x0 + 16, ty), label, fill=_rgba(txt_rgb, 250), font=f)


# --- Icon partitioning & selection ------------------------------------------------------------

def _split_settings_icons(
    settings_icons: list[tuple[str, Image.Image]],
) -> tuple[list[tuple[str, Image.Image]], list[tuple[str, Image.Image]], list[tuple[str, Image.Image]]]:
    """Splits `settingsicon` into (all 31 dashboard icons, 12 a11y icons, 11 Galaxy AI icons)."""
    a11y: list[tuple[str, Image.Image]] = []
    galaxy_ai: list[tuple[str, Image.Image]] = []
    dash_raw: list[tuple[str, Image.Image]] = []
    for lbl, im in settings_icons:
        low = lbl.strip().lower()
        if low.startswith("accessibility setting list ") or low.startswith("a11y setting "):
            a11y.append((lbl, im))
        elif low.startswith("hx ai "):
            galaxy_ai.append((lbl, im))
        else:
            dash_raw.append((lbl, im))

    # Order dashboard icons in familiar One UI Settings dashboard order with concise labels.
    used: set[int] = set()
    ordered_dash: list[tuple[str, Image.Image]] = []
    for key_low, short_label in SETTINGS_DASHBOARD_ORDER:
        hit = next((i for i, (lbl, _) in enumerate(dash_raw) if i not in used and lbl.strip().lower() == key_low), None)
        if hit is None:
            hit = next((i for i, (lbl, _) in enumerate(dash_raw) if i not in used and key_low in lbl.strip().lower()), None)
        if hit is not None:
            used.add(hit)
            ordered_dash.append((short_label, dash_raw[hit][1]))
    for i, (lbl, im) in enumerate(dash_raw):
        if i not in used:
            ordered_dash.append((_clean_icon_label(lbl, 11), im))
    return ordered_dash, a11y, galaxy_ai


def _clean_icon_label(name: str, max_len: int = 11) -> str:
    clean = re.sub(
        r"^(?:Accessibility|Hx\s+Ai|A11y\s+Settings?|App\s+Info\s+Button|Settings?|Myfiles|Qs)\s+",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    clean = re.sub(r"^(?:setting\s+list\s+|list\s+)?(?:ic\s+)?", "", clean, flags=re.IGNORECASE).strip() or name
    clean = clean[0].upper() + clean[1:] if clean else clean
    return clean if len(clean) <= max_len else clean[: max_len - 1] + "…"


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


def _sample_other_app_icons(
    galaxy_ai: list[tuple[str, Image.Image]],
    a11y: list[tuple[str, Image.Image]],
    myfiles: list[tuple[str, Image.Image]],
    power: list[tuple[str, Image.Image]],
    appinfo: list[tuple[str, Image.Image]],
    target: int = 24,
) -> list[tuple[str, Image.Image]]:
    pools: dict[str, list[tuple[str, Image.Image]]] = {
        "galaxy_ai": galaxy_ai,
        "a11y": a11y,
        "myfiles": myfiles,
        "power": power,
        "appinfo": appinfo,
    }
    used: dict[str, set[int]] = {k: set() for k in pools}
    chosen: list[tuple[str, Image.Image]] = []
    for bucket, patterns, display in OTHER_APP_ICON_SAMPLES:
        if len(chosen) >= target:
            break
        hit = _pick_icon(pools[bucket], used[bucket], patterns)
        if hit is not None:
            idx, im = hit
            used[bucket].add(idx)
            chosen.append((display, im))
    for bucket in ("galaxy_ai", "a11y", "myfiles", "power", "appinfo"):
        for idx, (lbl, im) in enumerate(pools[bucket]):
            if len(chosen) >= target:
                break
            if idx not in used[bucket]:
                used[bucket].add(idx)
                chosen.append((_clean_icon_label(lbl), im))
    return chosen[:target]


def _draw_icon_grid_cells(
    canvas: Image.Image,
    items: list[tuple[str, Image.Image]],
    box: tuple[int, int, int, int],
    *,
    cols: int,
    cell_sz: int,
    icon_sz: int,
    row_h: int,
    cell_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    border_rgba: tuple[int, int, int, int],
    label_font_size: int = 12,
    center_last_row: bool = True,
) -> None:
    x0, y0, x1, _y1 = box
    inner_w = x1 - x0
    col_pitch = inner_w / float(cols)
    d = ImageDraw.Draw(canvas, "RGBA")
    f_lbl = _load_font(label_font_size, bold=True)
    total = len(items)
    rows = math.ceil(total / float(cols))
    for r in range(rows):
        row_items = items[r * cols : (r + 1) * cols]
        n_row = len(row_items)
        row_x_off = ((cols - n_row) * col_pitch / 2.0) if (center_last_row and n_row < cols) else 0.0
        cy = y0 + r * row_h
        for c, (lbl, im) in enumerate(row_items):
            cx = int(round(x0 + row_x_off + c * col_pitch + (col_pitch - cell_sz) / 2.0))
            d.rounded_rectangle(
                [cx, cy, cx + cell_sz, cy + cell_sz],
                radius=max(12, cell_sz // 5),
                fill=_rgba(cell_rgb, 255),
                outline=border_rgba,
                width=1,
            )
            ic = _crop_to_visible(im, pad=1)
            ic.thumbnail((icon_sz, icon_sz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(canvas, ic, (cx + (cell_sz - ic.width) // 2, cy + (cell_sz - ic.height) // 2))
            short = lbl if len(lbl) <= 14 else lbl[:13] + "…"
            use_font = f_lbl
            bb = d.textbbox((0, 0), short, font=use_font)
            tw = bb[2] - bb[0]
            if tw > int(col_pitch - 6):
                use_font = _load_font(max(10, label_font_size - 1), bold=True)
                bb = d.textbbox((0, 0), short, font=use_font)
                tw = bb[2] - bb[0]
            tx = cx + (cell_sz - tw) // 2
            d.text((tx, cy + cell_sz + 5), short, fill=_rgba(ink_rgb, 228), font=use_font)


# --- Individual Slide Builders (all website-style, zero phone frames) -------------------------

def _render_icon_look_slide(
    pack_name: str,
    badge: str,
    subtitle: str,
    dash_icons: list[tuple[str, Image.Image]],
    other_icons: list[tuple[str, Image.Image]],
    *,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    slide_idx: int,
    total_slides: int,
) -> Image.Image:
    canvas = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(canvas, pack_name, subtitle, badge, accent_rgb, ink_rgb, swatches)

    panel_bg = _blend(bg_rgb, card_rgb, 0.34)
    card_border = (255, 255, 255, 34)
    cell_border = (255, 255, 255, 28)

    # Top card: ALL 31 Settings Dashboard Icons (8 cols x 4 rows)
    top_y = _draw_art_card(
        canvas,
        (36, 140, CANVAS_W - 36, 738),
        f"Settings Dashboard Icons (All {len(dash_icons)})",
        "Every top-level One UI Settings icon included",
        fill_rgb=panel_bg,
        border_rgba=card_border,
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    _draw_icon_grid_cells(
        canvas,
        dash_icons[:32],
        (52, top_y + 10, CANVAS_W - 52, 728),
        cols=8,
        cell_sz=86,
        icon_sz=72,
        row_h=128,
        cell_rgb=card_rgb,
        ink_rgb=ink_rgb,
        border_rgba=cell_border,
        label_font_size=12,
        center_last_row=True,
    )

    # Bottom card: Sample of Other App Icons (24 icons: Galaxy AI, Accessibility, My Files, Power Menu, App Info)
    bot_y = _draw_art_card(
        canvas,
        (36, 754, CANVAS_W - 36, 1296),
        f"Other App Icons Sample ({len(other_icons)})",
        "Galaxy AI · Accessibility · My Files · Power Menu · App Info",
        fill_rgb=panel_bg,
        border_rgba=card_border,
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    d = ImageDraw.Draw(canvas, "RGBA")
    f_row_tag = _load_font(12, bold=True)
    row_tags = [
        ("Galaxy AI & Accessibility", bot_y + 6),
        ("My Files Categories & Storage", bot_y + 158),
        ("Power Menu & App Info Buttons", bot_y + 310),
    ]
    for r_idx, (tag_txt, ry) in enumerate(row_tags):
        d.text((56, ry), tag_txt.upper(), fill=_rgba(accent_rgb, 210), font=f_row_tag)
        row_slice = other_icons[r_idx * 8 : (r_idx + 1) * 8]
        _draw_icon_grid_cells(
            canvas,
            row_slice,
            (52, ry + 20, CANVAS_W - 52, ry + 144),
            cols=8,
            cell_sz=84,
            icon_sz=70,
            row_h=124,
            cell_rgb=card_rgb,
            ink_rgb=ink_rgb,
            border_rgba=cell_border,
            label_font_size=12,
            center_last_row=False,
        )

    _draw_site_footer(canvas, slide_idx, total_slides, ink_rgb, accent_rgb)
    return canvas


def _render_stacked_mode_slide(
    pack_name: str,
    *,
    light: bool,
    header_art: Image.Image | None,
    notif_art: Image.Image | None,
    kb_art: Image.Image | None,
    bg_rgb: tuple[int, int, int],
    card_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    swatches: list[tuple[int, int, int]],
    slide_idx: int,
    total_slides: int,
) -> Image.Image:
    mode_name = "Light Mode" if light else "Dark Mode"
    badge = "LIGHT MODE · STACKED" if light else "DARK MODE · STACKED"
    canvas = _make_site_canvas(bg_rgb, accent_rgb, light=light)
    _draw_site_header(
        canvas,
        pack_name,
        f"Settings Header · Notification Art · Samsung Keyboard ({mode_name})",
        badge,
        accent_rgb,
        ink_rgb,
        swatches,
        light=light,
    )

    panel_bg = _blend(bg_rgb, card_rgb, 0.45)
    border = (0, 0, 0, 38) if light else (255, 255, 255, 42)
    pill_bg = (255, 255, 255, 224) if light else (10, 14, 22, 212)
    pill_fg = (16, 20, 30, 255) if light else (255, 255, 255, 250)
    d = ImageDraw.Draw(canvas, "RGBA")

    # 1. Settings Header Art (full-width website card, zero letterboxing)
    hdr_box = (40, 140, CANVAS_W - 40, 426)
    d.rounded_rectangle(hdr_box, radius=24, fill=_rgba(panel_bg, 255), outline=border, width=2)
    if header_art is not None:
        _paste_rounded(canvas, header_art, (42, 142, CANVAS_W - 42, 424), 22, centering=(0.75, 0.5))
    _draw_caption_pill(canvas, 58, 376, f"Settings Header · {mode_name}", bg_rgba=pill_bg, fg_rgba=pill_fg)

    # 2. Notification Card Art (full-width website card matching 9:4 aspect cleanly, zero gray bars)
    notif_box = (40, 442, CANVAS_W - 40, 814)
    d.rounded_rectangle(notif_box, radius=24, fill=_rgba(panel_bg, 255), outline=border, width=2)
    if notif_art is not None:
        _paste_rounded(canvas, notif_art, (42, 444, CANVAS_W - 42, 812), 22, centering=(0.70, 0.5))
    _draw_caption_pill(canvas, 58, 764, f"Notification Card Art · {mode_name}", bg_rgba=pill_bg, fg_rgba=pill_fg)

    # 3. Samsung Keyboard (exact 720:504 card centered cleanly with zero empty side bars)
    kb_h = 464
    kb_w = int(round(kb_h * (720.0 / 504.0)))  # 663px exact native keyboard aspect
    kb_x0 = (CANVAS_W - kb_w) // 2
    kb_y0 = 830
    kb_box = (kb_x0, kb_y0, kb_x0 + kb_w, kb_y0 + kb_h)
    d.rounded_rectangle(kb_box, radius=24, fill=_rgba(panel_bg, 255), outline=border, width=2)
    if kb_art is not None:
        _paste_rounded(canvas, kb_art, (kb_x0 + 2, kb_y0 + 2, kb_x0 + kb_w - 2, kb_y0 + kb_h - 2), 22)
    _draw_caption_pill(canvas, kb_x0 + 18, kb_y0 + 14, f"Samsung Keyboard · {mode_name}", bg_rgba=pill_bg, fg_rgba=pill_fg)

    _draw_site_footer(canvas, slide_idx, total_slides, ink_rgb, accent_rgb, light=light)
    return canvas


def _draw_fp_anim_visual(
    canvas: Image.Image,
    center: tuple[int, int],
    radius: int,
    fp_anim: dict[str, Any] | None,
    fp_icon: Image.Image | None,
    accent_rgb: tuple[int, int, int],
    second_rgb: tuple[int, int, int],
) -> None:
    """Renders a crisp, stylized fingerprint unlock animation frame directly from `fp_anim.json`."""
    cx, cy = center
    prim = _hex_to_rgb(str((fp_anim or {}).get("primaryColor", "")), accent_rgb)
    sec = _hex_to_rgb(str((fp_anim or {}).get("secondaryColor", "")), second_rgb)
    glow = _hex_to_rgb(str((fp_anim or {}).get("glowColor", "")), prim)
    ring_count = max(2, min(6, int((fp_anim or {}).get("ringCount", 3))))
    particle_count = max(8, min(28, int((fp_anim or {}).get("particleCount", 16))))
    rot_deg = float((fp_anim or {}).get("rotationDeg", 45.0))
    shape = str((fp_anim or {}).get("shape", "star")).lower()

    # Soft radial aura
    aura = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ad = ImageDraw.Draw(aura, "RGBA")
    ad.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=_rgba(glow, 62))
    ad.ellipse([cx - int(radius * 0.68), cy - int(radius * 0.68), cx + int(radius * 0.68), cy + int(radius * 0.68)], fill=_rgba(prim, 82))
    aura = aura.filter(ImageFilter.GaussianBlur(radius=22))
    canvas.alpha_composite(aura)

    # Expanding concentric rings
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay, "RGBA")
    for r_idx in range(ring_count):
        frac = 0.44 + (r_idx / max(1, ring_count - 1)) * 0.50
        rr = int(radius * frac)
        col = prim if r_idx % 2 == 0 else sec
        alpha = int(215 - r_idx * (120 / max(1, ring_count)))
        od.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=_rgba(col, alpha), width=3 if r_idx == 0 else 2)

    # Orbital rays / particles in the pack's configured shape
    for i in range(particle_count):
        ang = math.radians((360.0 / particle_count) * i + rot_deg)
        dist = radius * (0.58 + 0.34 * ((i % 3) / 2.0))
        px = cx + math.cos(ang) * dist
        py = cy + math.sin(ang) * dist
        col = prim if i % 2 == 0 else sec
        p_sz = 6 if i % 3 == 0 else 4
        if shape in ("star", "spark", "burst"):
            pts: list[tuple[float, float]] = []
            for k in range(8):
                a2 = ang + k * (math.pi / 4.0)
                rad2 = p_sz * 1.55 if k % 2 == 0 else p_sz * 0.55
                pts.append((px + math.cos(a2) * rad2, py + math.sin(a2) * rad2))
            od.polygon(pts, fill=_rgba(col, 238))
        elif shape in ("diamond", "crystal", "shard"):
            pts = [(px, py - p_sz * 1.4), (px + p_sz, py), (px, py + p_sz * 1.4), (px - p_sz, py)]
            od.polygon(pts, fill=_rgba(col, 238))
        elif shape in ("hex", "hexagon", "polygon"):
            pts = [(px + math.cos(ang + k * math.pi / 3.0) * p_sz * 1.2, py + math.sin(ang + k * math.pi / 3.0) * p_sz * 1.2) for k in range(6)]
            od.polygon(pts, fill=_rgba(col, 232))
        else:
            od.ellipse([px - p_sz, py - p_sz, px + p_sz, py + p_sz], fill=_rgba(col, 235))
        # Subtle comet tail arc toward center
        tx = cx + math.cos(ang - 0.14) * (dist * 0.84)
        ty = cy + math.sin(ang - 0.14) * (dist * 0.84)
        od.line([(tx, ty), (px, py)], fill=_rgba(col, 125), width=2)

    canvas.alpha_composite(overlay)

    # Center custom fingerprint sensor icon
    if fp_icon is not None:
        ic = _crop_to_visible(fp_icon, pad=1)
        ic.thumbnail((104, 104), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(canvas, ic, (cx - ic.width // 2, cy - ic.height // 2))


def _draw_keypad_with_digits(
    canvas: Image.Image,
    dial_img: Image.Image | None,
    box: tuple[int, int, int, int],
    *,
    light: bool,
    fallback_bg: tuple[int, int, int],
    key_art: Image.Image | None = None,
    key_ink: tuple[int, int, int] | None = None,
) -> None:
    """Renders website `.keypad` with overlaid `1–9 * 0 #` digits matching `assets/themes.js`."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle([x0, y0, x1, y1], radius=16, fill=_rgba(fallback_bg, 255))
    if dial_img is not None:
        _paste_rounded(canvas, dial_img, box, 16)
    num_fg = (16, 21, 34, 248) if light else (255, 255, 255, 250)
    if key_art is not None and key_ink is not None:
        num_fg = _rgba(key_ink)
    num_sh = (255, 255, 255, 185) if _rel_luminance(num_fg[:3]) < 0.4 else (0, 0, 0, 195)
    f_num = _load_font(22, bold=True)
    f_sub = _load_font(9, bold=True)
    pad_x = int(w * 0.06)
    pad_top = int(h * 0.07)
    pad_bot = int(h * 0.08)
    cw = (w - 2 * pad_x) / 3.0
    ch = (h - pad_top - pad_bot) / 4.0
    key = None
    if key_art is not None:
        key = ImageOps.contain(key_art, (round(cw * 0.94), round(ch * 0.94)), method=Image.Resampling.LANCZOS)
    for idx, (dig, sub) in enumerate(DIAL_KEYS):
        col, row = idx % 3, idx // 3
        cx = int(x0 + pad_x + col * cw + cw / 2.0)
        cy = int(y0 + pad_top + row * ch + ch / 2.0)
        if key is not None:
            _alpha_paste_clipped(canvas, key, (cx - key.width // 2, cy - key.height // 2))
        nb = d.textbbox((0, 0), dig, font=f_num)
        nw, nh = nb[2] - nb[0], nb[3] - nb[1]
        ny = cy - nh // 2 - (4 if sub else 0) - nb[1]
        d.text((cx - nw // 2 + 1, ny + 1), dig, fill=num_sh, font=f_num)
        d.text((cx - nw // 2, ny), dig, fill=num_fg, font=f_num)
        if sub:
            sb = d.textbbox((0, 0), sub, font=f_sub)
            sw = sb[2] - sb[0]
            sy = ny + nb[3] - sb[1]
            d.text((cx - sw // 2 + 1, sy + 1), sub, fill=num_sh, font=f_sub)
            d.text((cx - sw // 2, sy), sub, fill=_rgba(num_fg[:3], 210), font=f_sub)


# --- Single Pack Renderer ---------------------------------------------------------------------

def render_single_pack(task: tuple[dict[str, Any], dict[str, Any], str, str]) -> dict[str, Any]:
    pack_meta, layout, repo_root_str, out_root_str = task
    repo_root = Path(repo_root_str)
    out_root = Path(out_root_str)

    pack_id: str = pack_meta["id"]
    pack_name: str = pack_meta["name"]
    art_version: str = str(pack_meta.get("v") or "")
    fp_anim: dict[str, Any] | None = pack_meta.get("fpAnim")
    c: dict[str, str] = pack_meta["colors"]

    bg_rgb = _hex_to_rgb(c.get("bg", "#10141C"), (16, 20, 28))
    card_rgb = _hex_to_rgb(c.get("card", "#1B2230"), (27, 34, 48))
    ink_rgb = _ink_on(bg_rgb)
    accent_rgb = _hex_to_rgb(c.get("accent", "#3DE0F5"), (61, 224, 245))
    second_rgb = _hex_to_rgb(c.get("second", "#FF6B5B"), (255, 107, 91))
    qs_tile_rgb = _hex_to_rgb(c.get("qsTile") or c.get("accent", "#3DE0F5"), accent_rgb)
    page_rgb = _hex_to_rgb(c.get("page", "#F2F4F8"), (242, 244, 248))
    page_card_rgb = _hex_to_rgb(c.get("pageCard", "#E3E7EE"), (227, 231, 238))
    page_ink_rgb = _ink_on(page_rgb)
    page_accent_rgb = _hex_to_rgb(c.get("pageAccent", "#1E6FD9"), (30, 111, 217))
    swatches = [bg_rgb, card_rgb, accent_rgb, second_rgb, page_rgb, page_accent_rgb]

    pack_dir = repo_root / "assets" / "themes" / pack_id
    out_dir = out_root / pack_id
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove any legacy slide filenames from previous layouts so stale files never linger
    for old_file in out_dir.glob("*"):
        if old_file.is_file() and old_file.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            old_file.unlink()

    wallpaper = _open_img(pack_dir / "wallpaper.webp")
    card_day = _open_img(pack_dir / "card.webp")
    card_night = _open_img(pack_dir / "card-night.webp") or card_day
    settings_bg_day = _open_img(pack_dir / "settings-bg.webp")
    settings_bg_night = _open_img(pack_dir / "settings-bg-night.webp") or settings_bg_day
    settings_hdr_day = _open_img(pack_dir / "settings-header.webp")
    settings_hdr_night = _open_img(pack_dir / "settings-header-night.webp") or settings_hdr_day
    kb_day = _open_img(pack_dir / "keyboard.webp")
    kb_night = _open_img(pack_dir / "keyboard-night.webp") or kb_day
    dial_day = _open_img(pack_dir / "dialpad.webp")
    dial_night = _open_img(pack_dir / "dialpad-night.webp") or dial_day
    bar_day = _open_img(pack_dir / "bar.webp")
    bar_night = _open_img(pack_dir / "bar-night.webp") or bar_day
    dialog_day = _open_img(pack_dir / "dialog-box.webp")
    dialog_night = _open_img(pack_dir / "dialog-box-night.webp") or dialog_day
    lock_clock = _open_img(pack_dir / "lock-clock.webp")
    lock_pin = _open_img(pack_dir / "lock-pin.webp")
    lock_pattern = _open_img(pack_dir / "lock-pattern.webp")
    parts_img = _open_img(pack_dir / "parts.webp")
    sb_img = _open_img(pack_dir / "status-bar.webp")
    flat_qs_img = _open_img(pack_dir / "flat-qs.webp")

    sb_icons = _slice_status_bar(sb_img, layout.get("statusBar"))
    sb_map = {lbl: im for lbl, im in sb_icons}
    flat_qs_icons = _slice_flat_qs(flat_qs_img, layout.get("flatQs"))

    # Load ONLY the 4 multicolor icon atlases (strictly skipping any accent/signature monochrome looks).
    parts_by_key = {p["k"]: p for p in layout.get("parts", [])}
    atlas_dims = layout.get("atlas")
    atlas_files = {
        "look-uniqueframeless.webp": _open_img(pack_dir / "look-uniqueframeless.webp"),
        "look-regularframeless.webp": _open_img(pack_dir / "look-regularframeless.webp"),
        "look-uniqueframed.webp": _open_img(pack_dir / "look-uniqueframed.webp"),
        "look-regularframed.webp": _open_img(pack_dir / "look-regularframed.webp"),
    }
    primary_atlas = (
        atlas_files["look-uniqueframeless.webp"]
        or atlas_files["look-uniqueframed.webp"]
        or atlas_files["look-regularframeless.webp"]
        or atlas_files["look-regularframed.webp"]
    )

    def extract_part(atlas: Image.Image | None, key: str) -> list[tuple[str, Image.Image]]:
        if atlas is None or key not in parts_by_key:
            return []
        return _slice_atlas_all(atlas, parts_by_key[key], atlas_dims, card_rgb)

    # Slide 9 uses the dark screen, so a paired pack must use its matching dark panel art.
    qs_icons = extract_part(primary_atlas, "qsglyph_night") or extract_part(primary_atlas, "qsglyph")
    qs_on = _hex_to_rgb(c.get("qs-dark-on", ""), card_rgb)
    qs_off = _hex_to_rgb(c.get("qs-dark-off", ""), card_rgb)
    navbar_icons = extract_part(primary_atlas, "navbar")
    lock_icons = extract_part(primary_atlas, "lockscreen")

    # Controls & dialer buttons from parts.webp
    modes = layout.get("modes", [])
    day_mode = next((m for m in modes if m.get("k") == "day"), modes[0] if modes else {})
    night_mode = next((m for m in modes if m.get("k") == "night"), day_mode)
    sheet_meta = layout.get("sheet")

    def get_parts_items(mode_dict: dict[str, Any], field: str, span: int = 1, is_day: bool = False) -> list[tuple[str, Image.Image]]:
        if parts_img is None:
            return []
        expected = page_rgb if is_day else card_rgb
        res: list[tuple[str, Image.Image]] = []
        for entry in mode_dict.get(field) or []:
            if len(entry) >= 3:
                im = _slice_parts(parts_img, sheet_meta, int(entry[1]), int(entry[2]), expected, span_cols=span)
                if im is not None:
                    res.append((str(entry[0]), im))
        return res

    def get_dial_items(mode_dict: dict[str, Any]) -> list[tuple[str, Image.Image, bool]]:
        if parts_img is None:
            return []
        res: list[tuple[str, Image.Image, bool]] = []
        for entry in mode_dict.get("dial") or []:
            if len(entry) >= 3:
                is_alt = len(entry) >= 4 and str(entry[3]) == "alt"
                im = _slice_parts(parts_img, sheet_meta, int(entry[1]), int(entry[2]), page_rgb if is_alt else card_rgb, span_cols=1)
                if im is not None:
                    res.append((str(entry[0]), im, is_alt))
        return res

    day_switches = get_parts_items(day_mode, "switches", span=2, is_day=True)
    night_switches = get_parts_items(night_mode, "switches", span=2, is_day=False) or day_switches
    day_oneui_sw = get_parts_items(day_mode, "oneuiSwitches", span=2, is_day=True)
    night_oneui_sw = get_parts_items(night_mode, "oneuiSwitches", span=2, is_day=False) or day_oneui_sw
    day_controls = get_parts_items(day_mode, "controls", span=1, is_day=True)
    night_controls = get_parts_items(night_mode, "controls", span=1, is_day=False) or day_controls
    day_dial_btns = get_dial_items(day_mode)
    night_dial_btns = get_dial_items(night_mode) or day_dial_btns

    app_icons_img = _open_img(pack_dir / "app-icons.webp")
    total_slides = 16 if app_icons_img is not None else 15
    slides_meta: list[dict[str, str]] = []

    def emit(canvas: Image.Image, stem: str, caption: str, *, force_png: bool = False) -> None:
        filename, content_hash = _save_highest_quality(canvas, out_dir, stem, force_png=force_png)
        slides_meta.append({"file": filename, "caption": caption, "hash": content_hash})

    # =========================================================================
    # SLIDE 1 (COVER): Pack Wallpaper — clean website-style showcase, NO phone frame
    # =========================================================================
    c1 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c1,
        pack_name,
        "Full-Bleed Custom Pack Wallpaper · Hex One Themer",
        "COVER · PACK WALLPAPER",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    wall_box = (40, 144, CANVAS_W - 40, 1296)
    d1 = ImageDraw.Draw(c1, "RGBA")
    d1.rounded_rectangle(wall_box, radius=28, fill=_rgba(card_rgb, 255), outline=_rgba(accent_rgb, 180), width=2)
    if wallpaper is not None:
        _paste_rounded(c1, wallpaper, (42, 146, CANVAS_W - 42, 1294), 26)
    _draw_caption_pill(c1, 60, 1244, f"{pack_name} · Wallpaper", bg_rgba=(10, 14, 22, 205), font_size=16)
    _draw_site_footer(c1, 1, total_slides, ink_rgb, accent_rgb)
    emit(c1, "01-wallpaper", f"{pack_name} — Pack Wallpaper (Cover)")

    # =========================================================================
    # SLIDES 2–5: All 4 Multicolor Icon Styles (All 31 Settings Dashboard + 24 Other App Icons)
    # =========================================================================
    for idx_offset, (stem, atlas_name, badge_lbl, display_lbl, sub_lbl) in enumerate(ICON_SLIDE_SPECS):
        atlas = atlas_files.get(atlas_name) or primary_atlas
        s_all = extract_part(atlas, "settingsicon")
        dash_icons, a11y_icons, ai_icons = _split_settings_icons(s_all)
        mf_icons = extract_part(atlas, "myfilesicon")
        pw_icons = extract_part(atlas, "powermenu")
        ai_btn_icons = extract_part(atlas, "appinfo")
        other_sample = _sample_other_app_icons(ai_icons, a11y_icons, mf_icons, pw_icons, ai_btn_icons, target=24)

        slide_num = 2 + idx_offset
        c_ic = _render_icon_look_slide(
            pack_name,
            badge_lbl,
            sub_lbl,
            dash_icons,
            other_sample,
            bg_rgb=bg_rgb,
            card_rgb=card_rgb,
            ink_rgb=ink_rgb,
            accent_rgb=accent_rgb,
            swatches=swatches,
            slide_idx=slide_num,
            total_slides=total_slides,
        )
        emit(
            c_ic,
            stem,
            f"{pack_name} — {display_lbl}: All {len(dash_icons)} Settings Dashboard Icons & App Icon Sample",
            force_png=True,
        )

    # =========================================================================
    # SLIDE 6: Dark Mode Stacked — Settings Header + Notification Art + Samsung Keyboard
    # =========================================================================
    c6 = _render_stacked_mode_slide(
        pack_name,
        light=False,
        header_art=settings_hdr_night,
        notif_art=card_night,
        kb_art=kb_night,
        bg_rgb=bg_rgb,
        card_rgb=card_rgb,
        ink_rgb=ink_rgb,
        accent_rgb=accent_rgb,
        swatches=swatches,
        slide_idx=6,
        total_slides=total_slides,
    )
    emit(
        c6,
        "06-dark-keyboard-notif-header",
        f"{pack_name} — Dark Mode: Settings Header, Notification Card & Samsung Keyboard",
    )

    # =========================================================================
    # SLIDE 7: Light Mode Stacked — Settings Header + Notification Art + Samsung Keyboard
    # =========================================================================
    c7 = _render_stacked_mode_slide(
        pack_name,
        light=True,
        header_art=settings_hdr_day,
        notif_art=card_day,
        kb_art=kb_day,
        bg_rgb=page_rgb,
        card_rgb=page_card_rgb,
        ink_rgb=page_ink_rgb,
        accent_rgb=page_accent_rgb,
        swatches=swatches,
        slide_idx=7,
        total_slides=total_slides,
    )
    emit(
        c7,
        "07-light-keyboard-notif-header",
        f"{pack_name} — Light Mode: Settings Header, Notification Card & Samsung Keyboard",
    )

    # =========================================================================
    # SLIDE 8: Settings Background Split — Dark Mode (Left) & Light Mode (Right) with Center Line
    # =========================================================================
    c8 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c8,
        pack_name,
        "Settings Background Artwork · Dark Mode (Left) | Light Mode (Right)",
        "SETTINGS BACKGROUND · SPLIT",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    split_x0, split_y0, split_x1, split_y1 = 40, 144, CANVAS_W - 40, 1296
    split_w, split_h = split_x1 - split_x0, split_y1 - split_y0
    half_w = split_w // 2
    split_img = Image.new("RGBA", (split_w, split_h), _rgba(card_rgb, 255))
    if settings_bg_night is not None:
        left_fit = ImageOps.fit(settings_bg_night, (half_w, split_h), method=Image.Resampling.LANCZOS)
        split_img.alpha_composite(left_fit, (0, 0))
    else:
        ImageDraw.Draw(split_img, "RGBA").rectangle([0, 0, half_w, split_h], fill=_rgba(bg_rgb, 255))
    if settings_bg_day is not None:
        right_fit = ImageOps.fit(settings_bg_day, (split_w - half_w, split_h), method=Image.Resampling.LANCZOS)
        split_img.alpha_composite(right_fit, (half_w, 0))
    else:
        ImageDraw.Draw(split_img, "RGBA").rectangle([half_w, 0, split_w, split_h], fill=_rgba(page_rgb, 255))

    # Crisp vertical dividing line straight down the exact center
    sd = ImageDraw.Draw(split_img, "RGBA")
    sd.rectangle([half_w - 4, 0, half_w + 4, split_h], fill=(0, 0, 0, 165))
    sd.rectangle([half_w - 2, 0, half_w + 2, split_h], fill=(255, 255, 255, 245))

    _alpha_paste_clipped(c8, split_img, (split_x0, split_y0), radius=26)
    ImageDraw.Draw(c8, "RGBA").rounded_rectangle(
        [split_x0, split_y0, split_x1, split_y1], radius=26, outline=_rgba(accent_rgb, 165), width=2
    )
    _draw_caption_pill(c8, split_x0 + 20, split_y0 + 20, "Dark Mode", bg_rgba=(10, 14, 22, 212), fg_rgba=(255, 255, 255, 250), font_size=17)
    _draw_caption_pill(c8, split_x0 + half_w + 20, split_y0 + 20, "Light Mode", bg_rgba=(255, 255, 255, 226), fg_rgba=(16, 20, 30, 255), font_size=17)
    _draw_site_footer(c8, 8, total_slides, ink_rgb, accent_rgb)
    emit(c8, "08-settings-background-split", f"{pack_name} — Settings Background: Dark Mode & Light Mode Side-by-Side")

    # =========================================================================
    # SLIDE 9: Quick Panel / QS Tile 3D Art — All QS glyphs on one website-style page
    # =========================================================================
    c9 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c9,
        pack_name,
        f"All {len(qs_icons)} Quick Panel 3D Tile Glyphs · Frameless Multicolor Art",
        "QUICK PANEL · 3D TILE ART",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    panel_bg = _blend(bg_rgb, card_rgb, 0.34)
    qs_top = _draw_art_card(
        c9,
        (36, 140, CANVAS_W - 36, 1296),
        f"Quick Panel 3D Tiles ({len(qs_icons)})",
        "Website circular tile view · every glyph in this pack",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    if qs_icons:
        d9 = ImageDraw.Draw(c9, "RGBA")
        qs_cols = 11
        qs_rows = max(1, math.ceil(len(qs_icons) / float(qs_cols)))
        avail_w = (CANVAS_W - 104)
        avail_h = (1282 - (qs_top + 10))
        pitch_x = avail_w / float(qs_cols)
        pitch_y = avail_h / float(qs_rows)
        circle_d = max(44, min(80, int(min(pitch_x, pitch_y) * 0.86)))
        glyph_sz = max(30, int(circle_d * 0.72))
        start_x = 52
        start_y = qs_top + 10 + max(0, int((avail_h - qs_rows * pitch_y) // 2))
        for qi, (_, qim) in enumerate(qs_icons):
            qc, qr = qi % qs_cols, qi // qs_cols
            cx = int(round(start_x + qc * pitch_x + (pitch_x - circle_d) / 2.0))
            cy = int(round(start_y + qr * pitch_y + (pitch_y - circle_d) / 2.0))
            d9.ellipse(
                [cx, cy, cx + circle_d, cy + circle_d],
                fill=_rgba(qs_off if qi % 3 == 2 else qs_on),
                outline=_rgba(accent_rgb, 68),
                width=1,
            )
            g = _crop_to_visible(qim, pad=1)
            g.thumbnail((glyph_sz, glyph_sz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c9, g, (cx + (circle_d - g.width) // 2, cy + (circle_d - g.height) // 2))
    _draw_site_footer(c9, 9, total_slides, ink_rgb, accent_rgb)
    emit(c9, "09-qs-tiles-3d", f"{pack_name} — All {len(qs_icons)} Quick Panel 3D Tile Icons", force_png=True)

    # =========================================================================
    # SLIDE 10: Flat Quick Panel Icons — All flat QS glyphs on active pack tiles
    # =========================================================================
    c10_flat = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c10_flat,
        pack_name,
        f"All {len(flat_qs_icons)} Flat Quick Panel Icons · Active Pack Tile Style",
        "QUICK PANEL · FLAT ICONS",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    fqs_top = _draw_art_card(
        c10_flat,
        (36, 140, CANVAS_W - 36, 1296),
        f"Flat Quick Panel Icons ({len(flat_qs_icons)})",
        "Website circular tile view · every flat icon in this pack",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    if flat_qs_icons:
        d10f = ImageDraw.Draw(c10_flat, "RGBA")
        fqs_cols = 11
        fqs_rows = max(1, math.ceil(len(flat_qs_icons) / float(fqs_cols)))
        avail_w = CANVAS_W - 104
        avail_h = 1282 - (fqs_top + 10)
        pitch_x = avail_w / float(fqs_cols)
        pitch_y = avail_h / float(fqs_rows)
        circle_d = max(48, min(82, int(min(pitch_x, pitch_y) * 0.86)))
        glyph_sz = max(32, int(circle_d * 0.66))
        start_x = 52
        start_y = fqs_top + 10 + max(0, int((avail_h - fqs_rows * pitch_y) // 2))
        tile_outline = (255, 255, 255, 64)
        for fi, (_, fim) in enumerate(flat_qs_icons):
            fc, fr = fi % fqs_cols, fi // fqs_cols
            cx = int(round(start_x + fc * pitch_x + (pitch_x - circle_d) / 2.0))
            cy = int(round(start_y + fr * pitch_y + (pitch_y - circle_d) / 2.0))
            d10f.ellipse(
                [cx, cy, cx + circle_d, cy + circle_d],
                fill=_rgba(qs_tile_rgb, 255),
                outline=tile_outline,
                width=1,
            )
            g = _crop_to_visible(fim, pad=1)
            g.thumbnail((glyph_sz, glyph_sz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c10_flat, g, (cx + (circle_d - g.width) // 2, cy + (circle_d - g.height) // 2))
    _draw_site_footer(c10_flat, 10, total_slides, ink_rgb, accent_rgb)
    emit(c10_flat, "10-qs-tiles-flat", f"{pack_name} — All {len(flat_qs_icons)} Flat Quick Panel Icons", force_png=True)

    # =========================================================================
    # SLIDE 11: Lock Screen Art All Together (Clock + Lock/Unlock/Fingerprint + FP Unlock Anim)
    # =========================================================================
    c10 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c10,
        pack_name,
        "Lock Screen Clock Art · Lock & Fingerprint Icons · Fingerprint Unlock Animation",
        "LOCK SCREEN ART",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    # Top Card: Lock Screen Clock Art (live clock banner left + raw clock artwork right)
    ls_top = _draw_art_card(
        c10,
        (36, 140, CANVAS_W - 36, 476),
        "Lock Screen Clock Art",
        "Custom pack clock accent & live lock screen header",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    d10 = ImageDraw.Draw(c10, "RGBA")
    # Left live clock banner (wallpaper-backed card, NO phone frame)
    banner_box = (56, ls_top + 12, 628, 456)
    if wallpaper is not None:
        wp_strip = ImageOps.fit(wallpaper, (banner_box[2] - banner_box[0], banner_box[3] - banner_box[1]), method=Image.Resampling.LANCZOS)
        wp_strip = wp_strip.filter(ImageFilter.GaussianBlur(radius=8))
        veil = Image.new("RGBA", wp_strip.size, _rgba(bg_rgb, 118))
        _alpha_paste_clipped(c10, Image.alpha_composite(wp_strip, veil), (banner_box[0], banner_box[1]), radius=20)
    else:
        d10.rounded_rectangle(banner_box, radius=20, fill=_rgba(card_rgb, 255))
    d10.rounded_rectangle(banner_box, radius=20, outline=_rgba(accent_rgb, 145), width=2)
    b_cx = (banner_box[0] + banner_box[2]) // 2
    clk_frame_w, clk_frame_h = 372, 148
    clk_frame_x = b_cx - clk_frame_w // 2
    clk_frame_y = banner_box[1] + 28
    clk_face = card_rgb
    if lock_clock is not None:
        lc_top = _crop_to_visible(lock_clock, pad=1).resize((clk_frame_w, clk_frame_h), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(c10, lc_top, (clk_frame_x, clk_frame_y))
        clk_face = _sample_center_rgb(lc_top, card_rgb)
    clk_txt_rgb = (255, 255, 255) if _rel_luminance(clk_face) < 0.48 else (16, 20, 30)
    f_clk = _load_font(82, bold=True)
    clk_bb = d10.textbbox((0, 0), "12:45", font=f_clk)
    clk_w, clk_h = clk_bb[2] - clk_bb[0], clk_bb[3] - clk_bb[1]
    clk_x = b_cx - clk_w // 2 - clk_bb[0]
    clk_y = clk_frame_y + (clk_frame_h - clk_h) // 2 - clk_bb[1]
    d10.text((clk_x + 2, clk_y + 3), "12:45", fill=(0, 0, 0, 145) if clk_txt_rgb == (255, 255, 255) else (255, 255, 255, 145), font=f_clk)
    d10.text((clk_x, clk_y), "12:45", fill=_rgba(clk_txt_rgb, 252), font=f_clk)
    f_date = _load_font(20, bold=True)
    date_txt = "Saturday, December 12"
    dbb = d10.textbbox((0, 0), date_txt, font=f_date)
    d10.text((b_cx - (dbb[2] - dbb[0]) // 2, clk_frame_y + clk_frame_h + 20), date_txt, fill=(235, 240, 252, 236), font=f_date)

    # Right close-up clock art tile
    raw_clk_box = (646, ls_top + 12, CANVAS_W - 56, 456)
    d10.rounded_rectangle(raw_clk_box, radius=20, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 36), width=1)
    d10.text((raw_clk_box[0] + 18, raw_clk_box[1] + 14), "CUSTOM CLOCK ART", fill=_rgba(accent_rgb, 235), font=_load_font(13, bold=True))
    if lock_clock is not None:
        lc_big = ImageOps.contain(_crop_to_visible(lock_clock, pad=2), (raw_clk_box[2] - raw_clk_box[0] - 40, 154), method=Image.Resampling.LANCZOS)
        _alpha_paste_clipped(
            c10,
            lc_big,
            (
                (raw_clk_box[0] + raw_clk_box[2] - lc_big.width) // 2,
                raw_clk_box[1] + 46 + (170 - lc_big.height) // 2,
            ),
        )

    # Middle Card: Lock, Unlock & Fingerprint Icons (3 huge `.cell` showcase tiles)
    mid_top = _draw_art_card(
        c10,
        (36, 492, CANVAS_W - 36, 822),
        "Lock, Unlock & Fingerprint Icons",
        "Custom multicolor lock screen & biometric icon set",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    fp_icon_img: Image.Image | None = None
    if lock_icons:
        tile_w = 296
        tile_h = 240
        gap_x = (CANVAS_W - 112 - tile_w * 3) // 2
        for li, (lbl, lim) in enumerate(lock_icons[:3]):
            low = lbl.lower()
            if "finger" in low:
                nice_lbl = "Fingerprint Sensor"
                fp_icon_img = lim
            elif "unlock" in low:
                nice_lbl = "Unlocked Icon"
            elif "lock" in low:
                nice_lbl = "Locked Icon"
            else:
                nice_lbl = lbl
            tx = 56 + li * (tile_w + gap_x)
            ty = mid_top + 12
            d10.rounded_rectangle([tx, ty, tx + tile_w, ty + tile_h], radius=20, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 34), width=1)
            ic = ImageOps.contain(_crop_to_visible(lim, pad=2), (128, 128), method=Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c10, ic, (tx + (tile_w - ic.width) // 2, ty + 24 + (148 - ic.height) // 2))
            f_ll = _load_font(17, bold=True)
            lbb = d10.textbbox((0, 0), nice_lbl, font=f_ll)
            d10.text((tx + (tile_w - (lbb[2] - lbb[0])) // 2, ty + 194), nice_lbl, fill=_rgba(ink_rgb, 240), font=f_ll)
        if fp_icon_img is None:
            fp_icon_img = lock_icons[0][1]

    # Bottom Card: Fingerprint Unlock Animation Preview (`fp_anim.json`)
    anim_name = str((fp_anim or {}).get("name") or f"{pack_name} Pulse")
    anim_style = str((fp_anim or {}).get("style") or "custom").replace("_", " ").title()
    anim_top = _draw_art_card(
        c10,
        (36, 838, CANVAS_W - 36, 1296),
        "Fingerprint Unlock Animation",
        f"{anim_name} · {anim_style}",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    anim_stage = (56, anim_top + 12, 560, 1276)
    d10.rounded_rectangle(anim_stage, radius=20, fill=_rgba(_blend(bg_rgb, (4, 6, 10), 0.38), 255), outline=_rgba(accent_rgb, 110), width=1)
    _draw_fp_anim_visual(
        c10,
        ((anim_stage[0] + anim_stage[2]) // 2, (anim_stage[1] + anim_stage[3]) // 2),
        148,
        fp_anim,
        fp_icon_img,
        accent_rgb,
        second_rgb,
    )

    # Right metadata card for Fingerprint Animation
    meta_box = (580, anim_top + 12, CANVAS_W - 56, 1276)
    d10.rounded_rectangle(meta_box, radius=20, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 32), width=1)
    mx, my = meta_box[0] + 20, meta_box[1] + 24
    d10.text((mx, my), "UNLOCK EFFECT SPEC", fill=_rgba(accent_rgb, 235), font=_load_font(13, bold=True))
    d10.text((mx, my + 24), anim_name, fill=_rgba(ink_rgb, 255), font=_load_font(26, bold=True))
    d10.text((mx, my + 60), f"Pattern: {anim_style}", fill=_rgba(ink_rgb, 205), font=_load_font(16, bold=False))
    rings_n = int((fp_anim or {}).get("ringCount", 3))
    parts_n = int((fp_anim or {}).get("particleCount", 16))
    shape_s = str((fp_anim or {}).get("shape", "star")).capitalize()
    d10.text((mx, my + 90), f"Rings: {rings_n}   ·   Particles: {parts_n}", fill=_rgba(ink_rgb, 205), font=_load_font(16, bold=False))
    d10.text((mx, my + 120), f"Particle Shape: {shape_s}", fill=_rgba(ink_rgb, 205), font=_load_font(16, bold=False))
    # Animation colors (3 evenly spaced chips inside meta_box)
    fp_cols = [
        ("Primary", _hex_to_rgb(str((fp_anim or {}).get("primaryColor", "")), accent_rgb)),
        ("Second", _hex_to_rgb(str((fp_anim or {}).get("secondaryColor", "")), second_rgb)),
        ("Glow", _hex_to_rgb(str((fp_anim or {}).get("glowColor", "")), accent_rgb)),
    ]
    cy_sw = my + 168
    chip_w = 128
    chip_gap = 10
    for ci, (cname, crgb) in enumerate(fp_cols):
        sx = mx + ci * (chip_w + chip_gap)
        d10.rounded_rectangle([sx, cy_sw, sx + chip_w, cy_sw + 60], radius=14, fill=_rgba(bg_rgb, 220), outline=(255, 255, 255, 32), width=1)
        d10.rounded_rectangle([sx + 10, cy_sw + 14, sx + 42, cy_sw + 46], radius=10, fill=_rgba(crgb, 255), outline=(255, 255, 255, 90), width=1)
        d10.text((sx + 50, cy_sw + 22), cname, fill=_rgba(ink_rgb, 232), font=_load_font(13, bold=True))
    d10.text((mx, meta_box[3] - 46), "Custom PIN & Pattern art shown next →", fill=_rgba(accent_rgb, 225), font=_load_font(15, bold=True))

    _draw_site_footer(c10, 11, total_slides, ink_rgb, accent_rgb)
    emit(c10, "11-lockscreen-art", f"{pack_name} — Lock Screen Clock, Lock/Fingerprint Icons & Unlock Animation", force_png=True)

    # =========================================================================
    # SLIDE 12: PIN Number & Pattern Custom Art Stacked
    # =========================================================================
    c11 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c11,
        pack_name,
        "Lock Screen Custom PIN Number Keypad & Custom Pattern Unlock Dots",
        "LOCK SCREEN · PIN & PATTERN",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    d11 = ImageDraw.Draw(c11, "RGBA")

    # Top Card: PIN Keypad (`lock-pin.webp`)
    pin_top = _draw_art_card(
        c11,
        (36, 140, CANVAS_W - 36, 714),
        "Lock Screen PIN Number Art",
        "Custom 3D themed PIN keypad buttons",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    pin_stage = (56, pin_top + 10, 668, 694)
    if wallpaper is not None:
        wp_p = ImageOps.fit(wallpaper, (pin_stage[2] - pin_stage[0], pin_stage[3] - pin_stage[1]), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=14))
        _alpha_paste_clipped(c11, Image.alpha_composite(wp_p, Image.new("RGBA", wp_p.size, _rgba(bg_rgb, 150))), (pin_stage[0], pin_stage[1]), radius=20)
    else:
        d11.rounded_rectangle(pin_stage, radius=20, fill=_rgba(card_rgb, 255))
    d11.rounded_rectangle(pin_stage, radius=20, outline=_rgba(accent_rgb, 115), width=1)

    # PIN indicator dots
    dot_cx = (pin_stage[0] + pin_stage[2]) // 2
    for di in range(4):
        dx = dot_cx - 63 + di * 42
        dy = pin_stage[1] + 28
        if di < 2:
            d11.ellipse([dx - 8, dy - 8, dx + 8, dy + 8], fill=_rgba(accent_rgb, 250))
        else:
            d11.ellipse([dx - 8, dy - 8, dx + 8, dy + 8], outline=(255, 255, 255, 200), width=2)

    pin_btn_sz = 96
    pin_art: Image.Image | None = None
    pin_face = card_rgb
    if lock_pin is not None:
        pin_art = _crop_to_visible(lock_pin, pad=1).resize((pin_btn_sz, pin_btn_sz), Image.Resampling.LANCZOS)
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
        cx = pin_stage[0] + 146 + col * 160
        cy = pin_stage[1] + 98 + row * 108
        if pin_art is not None:
            _alpha_paste_clipped(c11, pin_art, (cx - pin_btn_sz // 2, cy - pin_btn_sz // 2))
        else:
            d11.ellipse([cx - 44, cy - 44, cx + 44, cy + 44], fill=_rgba(card_rgb, 220), outline=_rgba(accent_rgb, 180), width=2)
        if dig == "OK":
            bb = d11.textbbox((0, 0), dig, font=f_pok)
            d11.text((cx - (bb[2] - bb[0]) // 2, cy - (bb[3] - bb[1]) // 2 - bb[1]), dig, fill=_rgba(pin_num_rgb, 250), font=f_pok)
        else:
            nb = d11.textbbox((0, 0), dig, font=f_pnum)
            nw, nh = nb[2] - nb[0], nb[3] - nb[1]
            if sub:
                sbb = d11.textbbox((0, 0), sub, font=f_psub)
                ny = cy - (nh + 13) // 2 - nb[1]
                d11.text((cx - nw // 2, ny), dig, fill=_rgba(pin_num_rgb, 252), font=f_pnum)
                d11.text((cx - (sbb[2] - sbb[0]) // 2, ny + nb[3] + 2 - sbb[1]), sub, fill=_rgba(pin_sub_rgb, 232), font=f_psub)
            else:
                d11.text((cx - nw // 2, cy - nh // 2 - nb[1]), dig, fill=_rgba(pin_num_rgb, 252), font=f_pnum)

    # Right close-up of PIN button art
    pin_detail = (686, pin_top + 10, CANVAS_W - 56, 694)
    d11.rounded_rectangle(pin_detail, radius=20, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 34), width=1)
    d11.text((pin_detail[0] + 22, pin_detail[1] + 20), "CLOSE-UP ART", fill=_rgba(accent_rgb, 235), font=_load_font(13, bold=True))
    d11.text((pin_detail[0] + 22, pin_detail[1] + 42), "PIN Button Tile", fill=_rgba(ink_rgb, 250), font=_load_font(22, bold=True))
    if lock_pin is not None:
        lp_big = _crop_to_visible(lock_pin, pad=2)
        lp_big.thumbnail((220, 220), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(
            c11,
            lp_big,
            ((pin_detail[0] + pin_detail[2] - lp_big.width) // 2, pin_detail[1] + 116 + (236 - lp_big.height) // 2),
        )
    d11.text((pin_detail[0] + 22, pin_detail[3] - 64), "Auto-contrast digits & letters", fill=_rgba(ink_rgb, 195), font=_load_font(14, bold=False))
    d11.text((pin_detail[0] + 22, pin_detail[3] - 40), "Applied to every PIN key", fill=_rgba(accent_rgb, 225), font=_load_font(14, bold=True))

    # Bottom Card: Pattern Dots (`lock-pattern.webp`)
    pat_top = _draw_art_card(
        c11,
        (36, 730, CANVAS_W - 36, 1296),
        "Lock Screen Pattern Dot Art",
        "Custom themed 3×3 unlock pattern nodes & accent trail",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    pat_stage = (56, pat_top + 10, 668, 1276)
    pat_w, pat_h = pat_stage[2] - pat_stage[0], pat_stage[3] - pat_stage[1]
    pat_bg = Image.new("RGBA", (pat_w, pat_h), _rgba(card_rgb, 255))
    if wallpaper is not None:
        wp_pt = ImageOps.fit(wallpaper, (pat_w, pat_h), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=14))
        pat_bg = Image.alpha_composite(wp_pt, Image.new("RGBA", (pat_w, pat_h), _rgba(bg_rgb, 152)))

    grid_pts: list[tuple[int, int]] = []
    for gr in range(3):
        for gc in range(3):
            grid_pts.append((pat_w // 2 - 140 + gc * 140, pat_h // 2 - 140 + gr * 140))
    path_indices = [0, 3, 4, 5, 8]
    glow_layer = Image.new("RGBA", (pat_w, pat_h), (0, 0, 0, 0))
    gld = ImageDraw.Draw(glow_layer, "RGBA")
    for a_i, b_i in zip(path_indices, path_indices[1:]):
        gld.line([grid_pts[a_i], grid_pts[b_i]], fill=_rgba(accent_rgb, 225), width=16)
    for gi in path_indices:
        gx, gy = grid_pts[gi]
        gld.ellipse([gx - 42, gy - 42, gx + 42, gy + 42], fill=_rgba(accent_rgb, 155))
    pat_bg = Image.alpha_composite(pat_bg, glow_layer.filter(ImageFilter.GaussianBlur(radius=12)))
    ptd = ImageDraw.Draw(pat_bg, "RGBA")
    for a_i, b_i in zip(path_indices, path_indices[1:]):
        ptd.line([grid_pts[a_i], grid_pts[b_i]], fill=_rgba(accent_rgb, 220), width=8)
        ptd.line([grid_pts[a_i], grid_pts[b_i]], fill=(255, 255, 255, 240), width=3)

    pat_dot_art = _crop_to_visible(lock_pattern, pad=1) if lock_pattern is not None else None
    for gi, (gx, gy) in enumerate(grid_pts):
        active = gi in path_indices
        dsz = 74 if active else 58
        if pat_dot_art is not None:
            dot_im = pat_dot_art.resize((dsz, dsz), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(pat_bg, dot_im, (gx - dsz // 2, gy - dsz // 2))
        else:
            ptd.ellipse([gx - 18, gy - 18, gx + 18, gy + 18], fill=_rgba(accent_rgb if active else (255, 255, 255), 240))
    _alpha_paste_clipped(c11, pat_bg, (pat_stage[0], pat_stage[1]), radius=20)
    d11.rounded_rectangle(pat_stage, radius=20, outline=_rgba(second_rgb, 130), width=1)

    # Right close-up of Pattern dot art
    pat_detail = (686, pat_top + 10, CANVAS_W - 56, 1276)
    d11.rounded_rectangle(pat_detail, radius=20, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 34), width=1)
    safe_second = _readable_accent(second_rgb, card_rgb, ink_rgb, min_ratio=3.6)
    d11.text((pat_detail[0] + 22, pat_detail[1] + 20), "CLOSE-UP ART", fill=_rgba(safe_second, 240), font=_load_font(13, bold=True))
    d11.text((pat_detail[0] + 22, pat_detail[1] + 42), "Pattern Node Art", fill=_rgba(ink_rgb, 250), font=_load_font(22, bold=True))
    if pat_dot_art is not None:
        pd_big = pat_dot_art.resize((180, 180), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(
            c11,
            pd_big,
            ((pat_detail[0] + pat_detail[2] - 180) // 2, pat_detail[1] + 124),
        )
    d11.text((pat_detail[0] + 22, pat_detail[3] - 64), "Scales smoothly as you trace", fill=_rgba(ink_rgb, 195), font=_load_font(14, bold=False))
    d11.text((pat_detail[0] + 22, pat_detail[3] - 40), "Matched to pack accent glow", fill=_rgba(safe_second, 235), font=_load_font(14, bold=True))

    _draw_site_footer(c11, 12, total_slides, ink_rgb, accent_rgb)
    emit(c11, "12-lockscreen-pin-pattern", f"{pack_name} — Lock Screen PIN Number & Pattern Custom Art", force_png=True)

    # =========================================================================
    # SLIDE 13: Controls — Switch Art (Dark & Light), Checkboxes & Radios, and Scrubbers (One Page)
    # =========================================================================
    c12 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c12,
        pack_name,
        "Switches (Custom & One UI) · Checkboxes & Radios · SeekBar Scrubbers (Dark & Light)",
        "SWITCHES · CHECKBOXES · SCRUBBERS",
        accent_rgb,
        ink_rgb,
        swatches,
    )

    def partition_controls(items: list[tuple[str, Image.Image]]) -> tuple[list[tuple[str, Image.Image]], list[tuple[str, Image.Image]], list[tuple[str, Image.Image]]]:
        cbs = [it for it in items if "checkbox" in it[0].lower()]
        rads = [it for it in items if "radio" in it[0].lower()]
        scrubs = [it for it in items if any(k in it[0].lower() for k in ("seekbar", "scrubber"))]
        # Pick 4 representative states for checkboxes & radios (unchecked + checked progression)
        def pick_states(seq: list[tuple[str, Image.Image]]) -> list[tuple[str, Image.Image]]:
            if len(seq) <= 4:
                return seq
            return [seq[0], seq[1], seq[-2], seq[-1]]
        return pick_states(cbs), pick_states(rads), scrubs

    def draw_controls_column(
        box: tuple[int, int, int, int],
        *,
        is_light: bool,
        switches: list[tuple[str, Image.Image]],
        oneui_sw: list[tuple[str, Image.Image]],
        controls: list[tuple[str, Image.Image]],
    ) -> None:
        x0, y0, x1, y1 = box
        col_bg = page_rgb if is_light else panel_bg
        tile_bg = page_card_rgb if is_light else card_rgb
        col_ink = page_ink_rgb if is_light else ink_rgb
        col_acc = page_accent_rgb if is_light else accent_rgb
        col_acc_txt = _readable_accent(col_acc, col_bg, col_ink, min_ratio=3.6)
        bdr = (0, 0, 0, 32) if is_light else (255, 255, 255, 36)
        top = _draw_art_card(
            c12,
            box,
            "Light Mode Controls" if is_light else "Dark Mode Controls",
            "Switches · Checkboxes · Scrubbers",
            fill_rgb=col_bg,
            border_rgba=bdr,
            title_rgb=col_ink,
            sub_rgb=col_acc,
        )
        dc = ImageDraw.Draw(c12, "RGBA")
        f_sec = _load_font(13, bold=True)
        f_row = _load_font(16, bold=True)
        inner_x0, inner_x1 = x0 + 18, x1 - 18
        inner_w = inner_x1 - inner_x0
        y = top + 10

        # Section 1: Custom Pack Switches (ON / OFF / Disabled)
        dc.text((inner_x0, y), "CUSTOM PACK SWITCHES", fill=_rgba(col_acc_txt, 240), font=f_sec)
        y += 22
        sw_box_h = 192
        dc.rounded_rectangle([inner_x0, y, inner_x1, y + sw_box_h], radius=18, fill=_rgba(tile_bg, 255), outline=bdr, width=1)
        for si, (slbl, sim) in enumerate(switches[:3]):
            ry = y + 10 + si * 60
            dc.text((inner_x0 + 18, ry + 18), slbl, fill=_rgba(col_ink, 235), font=f_row)
            sw_im = _crop_to_visible(sim, pad=1)
            sw_im.thumbnail((126, 52), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c12, sw_im, (inner_x1 - 18 - sw_im.width, ry + (56 - sw_im.height) // 2))
            if si < 2:
                dc.line([(inner_x0 + 16, ry + 58), (inner_x1 - 16, ry + 58)], fill=bdr, width=1)
        y += sw_box_h + 18

        # Section 2: One UI Pack-Art Switches (ON / OFF / Disabled)
        dc.text((inner_x0, y), "ONE UI PACK-ART SWITCHES", fill=_rgba(col_acc_txt, 240), font=f_sec)
        y += 22
        dc.rounded_rectangle([inner_x0, y, inner_x1, y + sw_box_h], radius=18, fill=_rgba(tile_bg, 255), outline=bdr, width=1)
        for si, (slbl, sim) in enumerate((oneui_sw or switches)[:3]):
            ry = y + 10 + si * 60
            dc.text((inner_x0 + 18, ry + 18), f"One UI · {slbl}", fill=_rgba(col_ink, 235), font=f_row)
            sw_im = _crop_to_visible(sim, pad=1)
            sw_im.thumbnail((126, 52), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c12, sw_im, (inner_x1 - 18 - sw_im.width, ry + (56 - sw_im.height) // 2))
            if si < 2:
                dc.line([(inner_x0 + 16, ry + 58), (inner_x1 - 16, ry + 58)], fill=bdr, width=1)
        y += sw_box_h + 18

        # Section 3: Checkboxes & Radio Buttons
        cbs, rads, scrubs = partition_controls(controls)
        dc.text((inner_x0, y), "CHECKBOXES & RADIO BUTTONS", fill=_rgba(col_acc_txt, 240), font=f_sec)
        y += 22
        cb_box_h = 190
        dc.rounded_rectangle([inner_x0, y, inner_x1, y + cb_box_h], radius=18, fill=_rgba(tile_bg, 255), outline=bdr, width=1)
        for row_idx, (row_lbl, items_row) in enumerate((("Checkboxes", cbs), ("Radios", rads))):
            ry = y + 14 + row_idx * 86
            dc.text((inner_x0 + 16, ry + 26), row_lbl, fill=_rgba(col_ink, 215), font=_load_font(14, bold=True))
            start_cx = inner_x0 + 126
            step_x = (inner_x1 - start_cx - 14) / 4.0
            for ci, (_, cim) in enumerate(items_row[:4]):
                cx = int(start_cx + ci * step_x + (step_x - 62) / 2.0)
                dc.rounded_rectangle([cx, ry + 4, cx + 62, ry + 66], radius=14, fill=_rgba(col_bg, 225), outline=bdr, width=1)
                ic = _crop_to_visible(cim, pad=1)
                ic.thumbnail((48, 48), Image.Resampling.LANCZOS)
                _alpha_paste_clipped(c12, ic, (cx + (62 - ic.width) // 2, ry + 4 + (62 - ic.height) // 2))
        y += cb_box_h + 18

        # Section 4: SeekBar Scrubbers (Live Tracks + Art Tiles)
        dc.text((inner_x0, y), "SEEKBAR SCRUBBERS", fill=_rgba(col_acc_txt, 240), font=f_sec)
        y += 22
        sc_box_h = max(180, y1 - 18 - y)
        dc.rounded_rectangle([inner_x0, y, inner_x1, y + sc_box_h], radius=18, fill=_rgba(tile_bg, 255), outline=bdr, width=1)
        # Deduplicate distinct scrubber thumbnails (unpressed, pressed, disabled)
        active_thumb = next((im for lbl, im in scrubs if "unpressed_to_pressed" in lbl.lower().replace(" ", "_")), scrubs[0][1] if scrubs else None)
        rest_thumb = next((im for lbl, im in scrubs if "pressed_to_unpressed" in lbl.lower().replace(" ", "_")), active_thumb)
        dis_key = "light" if is_light else "dark"
        dis_thumb = next((im for lbl, im in scrubs if "disabled" in lbl.lower() and dis_key in lbl.lower()), None)
        if dis_thumb is None:
            dis_thumb = next((im for lbl, im in scrubs if "disabled" in lbl.lower()), rest_thumb)

        track_rows = [
            ("Active", 0.72, active_thumb, True),
            ("Rest", 0.44, rest_thumb, True),
            ("Disabled", 0.30, dis_thumb, False),
        ]
        tr_y0 = y + 20
        tr_step = max(56, (sc_box_h - 32) // 3)
        for ti, (tlbl, ratio, thumb_im, enabled) in enumerate(track_rows):
            ty = tr_y0 + ti * tr_step + 22
            dc.text((inner_x0 + 16, ty - 10), tlbl, fill=_rgba(col_ink, 215 if enabled else 140), font=_load_font(14, bold=True))
            tx0, tx1 = inner_x0 + 106, inner_x1 - 22
            dc.rounded_rectangle([tx0, ty - 5, tx1, ty + 5], radius=5, fill=_rgba(col_ink, 45))
            kx = int(tx0 + (tx1 - tx0) * ratio)
            dc.rounded_rectangle([tx0, ty - 5, kx, ty + 5], radius=5, fill=_rgba(col_acc if enabled else col_ink, 235 if enabled else 95))
            if thumb_im is not None:
                th = _crop_to_visible(thumb_im, pad=1)
                th.thumbnail((52, 52), Image.Resampling.LANCZOS)
                _alpha_paste_clipped(c12, th, (kx - th.width // 2, ty - th.height // 2))
            else:
                dc.ellipse([kx - 16, ty - 16, kx + 16, ty + 16], fill=_rgba(col_acc, 245))

    draw_controls_column(
        (36, 140, 532, 1296),
        is_light=False,
        switches=night_switches,
        oneui_sw=night_oneui_sw,
        controls=night_controls,
    )
    draw_controls_column(
        (548, 140, CANVAS_W - 36, 1296),
        is_light=True,
        switches=day_switches,
        oneui_sw=day_oneui_sw,
        controls=day_controls,
    )
    _draw_site_footer(c12, 13, total_slides, ink_rgb, accent_rgb)
    emit(c12, "13-controls-switches-checkboxes-scrubbers", f"{pack_name} — Switches (Dark & Light), Checkboxes, Radios & Sliders", force_png=True)

    # =========================================================================
    # SLIDE 14: Multicolor Status Bar Art (One Page)
    # =========================================================================
    c13 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c13,
        pack_name,
        f"Multicolor Status Bar Art ({len(sb_icons)} Featured · 300+ Custom Icons per Pack)",
        "MULTICOLOR STATUS BAR ART",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    # Top Card: Live Dark & Light Status Bar Strips
    sb_strip_top = _draw_art_card(
        c13,
        (36, 140, CANVAS_W - 36, 326),
        "Live Status Bar Strips",
        "Dark Mode & Light Mode preview",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    d13 = ImageDraw.Draw(c13, "RGBA")
    strip_keys = ["Alarm", "DND", "Bluetooth", "Wi-Fi", "5G", "Signal", "Charging"]
    strip_ims = [sb_map[k] for k in strip_keys if k in sb_map]
    for si_m, (s_title, bar_bg, bar_ink, bar_acc, sy) in enumerate((
        ("DARK", bg_rgb, ink_rgb, accent_rgb, sb_strip_top + 10),
        ("LIGHT", page_rgb, page_ink_rgb, page_accent_rgb, sb_strip_top + 74),
    )):
        safe_bar_acc = _readable_accent(bar_acc, bar_bg, bar_ink, min_ratio=3.6)
        d13.rounded_rectangle([56, sy, CANVAS_W - 56, sy + 52], radius=16, fill=_rgba(bar_bg, 255), outline=_rgba(safe_bar_acc, 140), width=2)
        d13.text((78, sy + 13), "12:45", fill=_rgba(bar_ink, 245), font=_load_font(22, bold=True))
        d13.text((168, sy + 18), s_title, fill=_rgba(safe_bar_acc, 240), font=_load_font(14, bold=True))
        rx = CANVAS_W - 76
        for im in reversed(strip_ims):
            ic = _crop_to_visible(im, pad=1)
            ic.thumbnail((32, 30), Image.Resampling.LANCZOS)
            rx -= ic.width
            _alpha_paste_clipped(c13, ic, (rx, sy + (52 - ic.height) // 2))
            rx -= 14

    # Main Card: 5 cols x 4 rows large multicolor status bar icon grid
    sb_grid_top = _draw_art_card(
        c13,
        (36, 342, CANVAS_W - 36, 1296),
        f"Multicolor Status Bar Icons ({len(sb_icons)} Shown · 300+ in Pack)",
        "Wi-Fi · Signal · 5G · Battery · Connectivity & Alerts",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    if sb_icons:
        sb_cols = 5
        sb_rows = max(1, math.ceil(len(sb_icons) / float(sb_cols)))
        gw = CANVAS_W - 112
        gh = 1280 - (sb_grid_top + 12)
        cw = gw / float(sb_cols)
        ch = gh / float(sb_rows)
        f_sb = _load_font(15, bold=True)
        for idx_s, (slbl, sim) in enumerate(sb_icons[:20]):
            sc, sr = idx_s % sb_cols, idx_s // sb_cols
            bx0 = int(56 + sc * cw + 6)
            by0 = int(sb_grid_top + 12 + sr * ch + 6)
            bx1 = int(56 + (sc + 1) * cw - 6)
            by1 = int(sb_grid_top + 12 + (sr + 1) * ch - 6)
            d13.rounded_rectangle([bx0, by0, bx1, by1], radius=18, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 34), width=1)
            ic = ImageOps.contain(_crop_to_visible(sim, pad=1), (82, 82), method=Image.Resampling.LANCZOS)
            _alpha_paste_clipped(
                c13,
                ic,
                ((bx0 + bx1 - ic.width) // 2, by0 + 22 + (120 - ic.height) // 2),
            )
            bb = d13.textbbox((0, 0), slbl, font=f_sb)
            d13.text(((bx0 + bx1 - (bb[2] - bb[0])) // 2, by1 - 36), slbl, fill=_rgba(ink_rgb, 232), font=f_sb)

    _draw_site_footer(c13, 14, total_slides, ink_rgb, accent_rgb)
    emit(c13, "14-status-bar-multicolor", f"{pack_name} — Multicolor Status Bar Art (300+ Custom Icons per Pack)", force_png=True)

    # =========================================================================
    # SLIDE 15: More Custom Art — Phone Dialer (Dark & Light), Bars, Nav Bar & Popup Dialogs
    # =========================================================================
    c14 = _make_site_canvas(bg_rgb, accent_rgb)
    _draw_site_header(
        c14,
        pack_name,
        "Phone Dialer · Volume & Brightness Bars · Navigation Bar · Popup Dialog Boxes",
        "MORE CUSTOM ART",
        accent_rgb,
        ink_rgb,
        swatches,
    )
    d14 = ImageDraw.Draw(c14, "RGBA")

    # Top Section: Phone Dialer Dark (Left) & Light (Right) matching website `.dial` cards
    for is_light, x0_d, x1_d, d_img, d_btns in (
        (False, 36, 532, dial_night, night_dial_btns),
        (True, 548, CANVAS_W - 36, dial_day, day_dial_btns),
    ):
        col_bg = page_rgb if is_light else panel_bg
        tile_bg = page_card_rgb if is_light else card_rgb
        col_ink = page_ink_rgb if is_light else ink_rgb
        col_acc = page_accent_rgb if is_light else accent_rgb
        bdr = (0, 0, 0, 32) if is_light else (255, 255, 255, 36)
        dt = _draw_art_card(
            c14,
            (x0_d, 140, x1_d, 640),
            "Phone Dialer · Light" if is_light else "Phone Dialer · Dark",
            "Keypad & buttons",
            fill_rgb=col_bg,
            border_rgba=bdr,
            title_rgb=col_ink,
            sub_rgb=col_acc,
        )
        # Left inside card: keypad with digits (aspect ~480/604 -> 266 x 334)
        kp_box = (x0_d + 18, dt + 14, x0_d + 18 + 266, dt + 14 + 334)
        dial_mode = day_mode if is_light else night_mode
        _draw_keypad_with_digits(
            c14, d_img, kp_box, light=is_light, fallback_bg=tile_bg,
            key_art=_open_img(pack_dir / dial_mode["key"]) if dial_mode.get("key") else None,
            key_ink=_hex_to_rgb(dial_mode.get("keyInk", ""), col_ink),
        )
        # Right inside card: dialer action buttons in a 2-column `.grid` honoring `.cell.alt`
        btn_x0 = kp_box[2] + 14
        btn_w = (x1_d - 18 - btn_x0 - 10) // 2
        btn_sz = min(84, btn_w)
        for bi, (_, bim, is_alt) in enumerate(d_btns[:8]):
            bc, br = bi % 2, bi // 2
            bx = btn_x0 + bc * (btn_sz + 10)
            by = dt + 14 + br * (btn_sz + 8)
            btn_fill = page_rgb if is_alt else card_rgb
            d14.rounded_rectangle([bx, by, bx + btn_sz, by + btn_sz], radius=16, fill=_rgba(btn_fill, 255), outline=bdr, width=1)
            ic = _crop_to_visible(bim, pad=1)
            ic.thumbnail((btn_sz - 16, btn_sz - 16), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c14, ic, (bx + (btn_sz - ic.width) // 2, by + (btn_sz - ic.height) // 2))
        d14.text(
            (x0_d + 20, 606),
            "Themed dialpad backdrop + action icons",
            fill=_rgba(col_ink, 195),
            font=_load_font(13, bold=False),
        )

    # Middle Section: Volume & Brightness Pack-Art Bars (Dark & Light)
    bar_top = _draw_art_card(
        c14,
        (36, 656, CANVAS_W - 36, 896),
        "Volume & Brightness Pack-Art Bars",
        "Dark Mode (left) & Light Mode (right) slider tracks",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    # Left dark bars box
    d14.rounded_rectangle([54, bar_top + 10, 526, 878], radius=18, fill=_rgba(card_rgb, 255), outline=(255, 255, 255, 30), width=1)
    _draw_pack_slider_bar(c14, (70, bar_top + 28, 510, bar_top + 82), bar_art=bar_night, fill_ratio=0.78, label="Media Volume · Dark", card_rgb=card_rgb, accent_rgb=accent_rgb, dark=True)
    _draw_pack_slider_bar(c14, (70, bar_top + 96, 510, bar_top + 150), bar_art=bar_night, fill_ratio=0.62, label="Brightness · Dark", card_rgb=card_rgb, accent_rgb=accent_rgb, dark=True)
    # Right light bars box
    d14.rounded_rectangle([554, bar_top + 10, CANVAS_W - 54, 878], radius=18, fill=_rgba(page_rgb, 255), outline=(0, 0, 0, 32), width=1)
    _draw_pack_slider_bar(c14, (570, bar_top + 28, CANVAS_W - 70, bar_top + 82), bar_art=bar_day, fill_ratio=0.78, label="Media Volume · Light", card_rgb=page_card_rgb, accent_rgb=page_accent_rgb, dark=False)
    _draw_pack_slider_bar(c14, (570, bar_top + 96, CANVAS_W - 70, bar_top + 150), bar_art=bar_day, fill_ratio=0.62, label="Brightness · Light", card_rgb=page_card_rgb, accent_rgb=page_accent_rgb, dark=False)

    # Bottom Section: Navigation Bar & Gesture Hints (Left) + Popup Dialog / Alert Boxes (Right)
    nav_top = _draw_art_card(
        c14,
        (36, 912, 532, 1296),
        "Navigation Bar & Gestures",
        "Buttons & gesture hints",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    hints = _open_img(pack_dir / "gesture-hints.webp")
    alternate = parts_by_key.get("navbar", {}).get("alt", [])
    if hints is not None and len(navbar_icons) <= 6:
        # The website separates the five panoramic strips from the six square buttons.
        for ni, (_, nim) in enumerate(navbar_icons):
            tile_fill = page_rgb if ni in alternate else card_rgb
            bx, by = 58 + ni * 77, nav_top + 10
            d14.rounded_rectangle([bx, by, bx + 66, by + 66], radius=12, fill=_rgba(tile_fill), outline=(255, 255, 255, 34), width=1)
            button = ImageOps.contain(nim, (56, 56), method=Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c14, button, (bx + (66 - button.width) // 2, by + (66 - button.height) // 2))
        hints.thumbnail((460, 1296 - nav_top - 102), Image.Resampling.LANCZOS)
        _alpha_paste_clipped(c14, hints, ((568 - hints.width) // 2, nav_top + 88))
    elif navbar_icons:
        nav_cols = 4
        nav_w = (532 - 36 - 36) / float(nav_cols)
        for ni, (nlbl, nim) in enumerate(navbar_icons[:12]):
            nc, nr = ni % nav_cols, ni // nav_cols
            is_dark_variant = "dark" in nlbl.lower()
            tile_fill = page_rgb if is_dark_variant else card_rgb
            bx = int(54 + nc * nav_w + (nav_w - 94) / 2.0)
            by = nav_top + 16 + nr * 102
            d14.rounded_rectangle([bx, by, bx + 94, by + 88], radius=16, fill=_rgba(tile_fill, 255), outline=(255, 255, 255, 34), width=1)
            ic = _crop_to_visible(nim, pad=1)
            ic.thumbnail((66, 66), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c14, ic, (bx + (94 - ic.width) // 2, by + (88 - ic.height) // 2))

    dlg_top = _draw_art_card(
        c14,
        (548, 912, CANVAS_W - 36, 1296),
        "Popup Dialog Box Art",
        "Dark & Light alert frames",
        fill_rgb=panel_bg,
        border_rgba=(255, 255, 255, 36),
        title_rgb=ink_rgb,
        sub_rgb=accent_rgb,
    )
    for idx_dl, (dl_lbl, dl_img, dl_bg, dl_ink, dl_acc, dy0) in enumerate((
        ("Dark Mode Dialog", dialog_night, bg_rgb, ink_rgb, accent_rgb, dlg_top + 14),
        ("Light Mode Dialog", dialog_day, page_rgb, page_ink_rgb, page_accent_rgb, dlg_top + 168),
    )):
        d_box = (568, dy0, CANVAS_W - 56, dy0 + 140)
        d14.rounded_rectangle(d_box, radius=18, fill=_rgba(dl_bg, 255), outline=(255, 255, 255, 28), width=1)
        frame_box = (d_box[0] + 10, d_box[1] + 8, d_box[2] - 10, d_box[3] - 8)
        if dl_img is not None:
            fw, fh = frame_box[2] - frame_box[0], frame_box[3] - frame_box[1]
            stretched = _crop_to_visible(dl_img, pad=1).resize((fw, fh), Image.Resampling.LANCZOS)
            _alpha_paste_clipped(c14, stretched, (frame_box[0], frame_box[1]))
            sample = _sample_center_rgb(stretched, dl_bg)
            txt_ink = _ink_on(sample)
        else:
            sample = dl_bg
            txt_ink = dl_ink
        d14.text((frame_box[0] + 44, frame_box[1] + 28), dl_lbl, fill=_rgba(txt_ink, 248), font=_load_font(17, bold=True))
        d14.text((frame_box[0] + 44, frame_box[1] + 54), "Themed popup & alert dialog", fill=_rgba(txt_ink, 200), font=_load_font(13, bold=False))
        btn_col = _readable_accent(dl_acc, sample, txt_ink, min_ratio=3.6)
        d14.text((frame_box[2] - 156, frame_box[3] - 42), "Cancel    OK", fill=_rgba(btn_col, 245), font=_load_font(13, bold=True))

    _draw_site_footer(c14, 15, total_slides, ink_rgb, accent_rgb)
    emit(
        c14,
        "15-more-custom-art",
        f"{pack_name} — Phone Dialer, Volume/Brightness Bars, Nav Bar & Popup Dialog Box Art",
        force_png=True,
    )

    # =========================================================================
    # SLIDE 16 (LAST): All 103 Custom Application Icons (Samsung & Google)
    # =========================================================================
    if app_icons_img is not None:
        c16 = _make_site_canvas(bg_rgb, accent_rgb)
        if app_icons_img.size != (CANVAS_W, CANVAS_H):
            app_icons_img = app_icons_img.resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
        # The embedded poster can predate the latest catalogue title. Reuse the
        # complete icon grid and give it a fresh heading and slide footer.
        c16.paste(app_icons_img.crop((0, 90, CANVAS_W, 1306)).convert("RGBA"), (0, 90))
        heading = ImageDraw.Draw(c16)
        heading.text((24, 24), pack_name, font=_load_font(34, bold=True), fill=ink_rgb)
        heading.text((CANVAS_W - 24, 44), "103 application icons · Samsung & Google",
                     font=_load_font(18), fill=ink_rgb, anchor="rm")
        _draw_site_footer(c16, 16, total_slides, ink_rgb, accent_rgb)
        emit(
            c16,
            "16-app-icons",
            f"{pack_name} — All 103 Custom Application Icons (Samsung & Google)",
            force_png=True,
        )

    surfaces = ["Full-Bleed Wallpaper"]
    if flat_qs_icons:
        surfaces.append(f"{len(flat_qs_icons)} Flat Quick Panel Icons")
    if lock_clock or lock_pin or lock_pattern:
        surfaces.append("Lock Screen Clock, Fingerprint Animation, PIN & Pattern Art")
    if sb_icons:
        surfaces.append("300+ Multicolor Status Bar Icons")
    if card_night or card_day:
        surfaces.append("Dark & Light Notification Cards")
    if settings_bg_night or settings_hdr_night:
        surfaces.append("Dark & Light Settings Backgrounds & Headers")
    if bar_night or bar_day:
        surfaces.append("Volume & Brightness Pack-Art Bars + Custom & One UI Switches")
    if kb_night or kb_day:
        surfaces.append("Samsung Keyboard (Dark & Light)")
    if dial_night or dial_day:
        surfaces.append("Phone Dialer Custom Keys & Action Buttons")
    if dialog_night or dialog_day:
        surfaces.append("Popup Dialog Box Art (Dark & Light)")
    if app_icons_img is not None:
        surfaces.append("103 Custom Application Icons (Samsung & Google)")

    part_counts = [
        {"key": p["k"], "label": p["label"], "count": len(p.get("names") or [])}
        for p in layout.get("parts", [])
    ]
    if flat_qs_icons:
        part_counts.append({"key": "flatqs", "label": "Flat Quick panel icons", "count": len(flat_qs_icons)})
    if app_icons_img is not None:
        part_counts.append({"key": "appicons", "label": "Application icons", "count": 103})

    description = PACK_DESCRIPTIONS.get(
        pack_id,
        f"{pack_name} brings bold colors, crisp high-detail multicolor icons, and a cohesive dark and light look across your phone.",
    )

    return {
        "id": pack_id,
        "name": pack_name,
        "description": description,
        "artVersion": art_version,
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
            entry = {
                "id": pid,
                "name": meta["name"],
                "v": meta.get("v", ""),
                "colors": meta["c"],
                "l": meta.get("l", 0),
            }
            if "fpAnim" in meta:
                entry["fpAnim"] = meta["fpAnim"]
            packs.append(entry)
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
