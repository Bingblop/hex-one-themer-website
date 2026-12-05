"""Fact-based Reddit post titles, technical descriptions, changelog formatting, and footers."""
from __future__ import annotations

import hashlib
from typing import Any

# Every highlight below reflects real, verified architecture in #Hex Next.
TECHNICAL_HIGHLIGHTS: list[tuple[str, str]] = [
    (
        "32-Bit RGBA Alpha-Composited Custom Art Pipeline",
        "Full 24-bit RGB + 8-bit alpha anti-aliased custom icons, wallpapers, notification banners, "
        "Settings backgrounds, and collapsing headers rendered cleanly across Light and Dark surfaces.",
    ),
    (
        "Tri-Look Chromatic Icon Synthesis",
        "Switch any pack instantly between Multicolor full-art glyphs, Signature Color unified styling, "
        "and Accent Tint harmonic rendering without rebuilding your layout.",
    ),
    (
        "65-Shade Material You / Monet Tonal Palette Engine",
        "Over 200 individually addressable One UI color tokens with automatic Day/Night luminance-aware "
        "surface pairing and recent Color History reuse.",
    ),
    (
        "Native AAPT2 Runtime Resource Overlay (RRO) Compilation",
        "Compiles clean, zero-system-partition-write overlays with Test Mode reboot rollback, one-tap "
        "removal, and a recovery watchdog for complete peace of mind.",
    ),
    (
        "Tapered 12 dp Rounded-Corner Multi-Color Outline Shaders",
        "Smooth corner-hugging gradient outlines around Notification Cards, Quick Panel pills, Settings "
        "cards, and native One UI dialogs — without altering Reduce transparency and blur.",
    ),
    (
        "15-App Opt-In Companion Module Architecture",
        "Optional Vector/LSPosed hook coverage extending cleanly beyond System UI to Settings, One UI Home, "
        "Always On Display, Samsung Weather, Camera, Gboard, Samsung Keyboard, Device Care, and more.",
    ),
    (
        "7 Hardware-Accelerated App Icon Finishes & Universal Fonts",
        "Pair this pack with Liquid Glass, Aurora Mesh, 3D Sculpted, Dark Glass, 3D Depth, Frosted Satin, "
        "or Chrome launcher icons plus universal in-memory .ttf / .otf / .ttc font injection.",
    ),
]


def _pick_highlights(pack_id: str, count: int = 3) -> list[tuple[str, str]]:
    """Deterministically selects distinct real technical highlights tailored to each pack."""
    digest = int(hashlib.sha256(pack_id.encode("utf-8")).hexdigest()[:8], 16)
    n = len(TECHNICAL_HIGHLIGHTS)
    start = digest % n
    picked: list[tuple[str, str]] = []
    for i in range(min(count, n)):
        picked.append(TECHNICAL_HIGHLIGHTS[(start + i * 2) % n])
    return picked


def build_footer(settings: dict[str, Any]) -> str:
    """Builds the standard footer required at the end of every post description."""
    website_url = str(settings.get("website_url") or "https://bingblop.github.io/hexnext-site/").strip()
    play_url = str(settings.get("play_store_url") or "").strip()
    badge_img = str(
        settings.get("play_badge_image_url")
        or "https://bingblop.github.io/hexnext-site/reddit-bot/assets/google-play-badge.png"
    ).strip()

    lines = [
        "---",
        f"#HexNext | [Hex Next Website]({website_url})",
    ]
    if play_url:
        lines.append("")
        lines.append(f"[![Get it on Google Play]({badge_img})]({play_url})")
        lines.append(f"[Get #Hex Next on Google Play]({play_url})")
    return "\n".join(lines)


def build_theme_post_copy(
    pack: dict[str, Any],
    layout: dict[str, Any] | None,
    settings: dict[str, Any],
    *,
    available_pics: list[str] | None = None,
) -> tuple[str, str]:
    """Creates an appealing, fact-based title and markdown description for a single theme pack."""
    name = pack["name"]
    pack_id = pack["id"]
    colors = pack.get("colors", {})

    dark_bg = colors.get("bg", "#0A0E18").upper()
    dark_accent = colors.get("accent", "#4FD1FF").upper()
    dark_second = colors.get("second", "#A998FF").upper()
    light_page = colors.get("page", "#F4F7FC").upper()
    light_accent = colors.get("pageAccent", "#006A8A").upper()

    # Count actual artwork elements from the pack's real manifest layout
    parts_summary: list[str] = []
    if layout and isinstance(layout.get("parts"), list):
        for part in layout["parts"]:
            label = part.get("label")
            names = part.get("names") or []
            if label and names:
                parts_summary.append(f"**{len(names)}** {label}")

    pics = available_pics or []
    surfaces: list[str] = ["Full-Bleed Wallpaper"]
    if any("card" in p for p in pics):
        surfaces.append("Light & Dark Notification Card Art")
    if any("settings-bg" in p or "settings-header" in p for p in pics):
        surfaces.append("Settings Backgrounds & Collapsing Headers")
    if any("keyboard" in p for p in pics):
        surfaces.append("Samsung Keyboard Light & Dark Skins")
    if any("dialpad" in p for p in pics):
        surfaces.append("Phone Dialer Keypad & Action Art")

    title = f"[Theme Showcase] {name} — Full One UI Custom Art Pack for #Hex Next"

    highlights = _pick_highlights(pack_id, count=3)
    highlight_lines = "\n".join(f"- **{h_title}:** {h_body}" for h_title, h_body in highlights)

    inventory_line = (
        f"Includes {', '.join(parts_summary)} plus **Light & Dark switches, checkboxes, radio buttons, and dialer controls**."
        if parts_summary
        else "Includes custom **Settings icons, My Files icons, Quick Panel glyphs, Power Menu, Navigation Bar, App Info buttons, Dialer, and Samsung Keyboard** artwork."
    )

    body_lines = [
        f"### Introducing the **{name}** Theme Pack for #Hex Next",
        "",
        f"Swipe through high-resolution, lossless previews of **{name}** rendered across One UI's "
        f"Lock Screen, Quick Panel, Notification Shade, Settings Dashboard, Samsung Keyboard, and Phone Dialer.",
        "",
        "#### Engineering & Visual Specs",
        highlight_lines,
        "",
        "#### Custom Artwork Inside This Pack",
        f"- **Surfaces:** {' · '.join(surfaces)}",
        f"- **Icon & Control Inventory:** {inventory_line}",
        f"- **Dual-Mode Palette Tokens:** Dark (`{dark_bg}` surface · `{dark_accent}` primary · `{dark_second}` secondary) | Light (`{light_page}` surface · `{light_accent}` accent)",
        "- **Mix-and-Match Ready:** Apply the entire pack in one tap or mix individual artwork slots with any of the other 50 New packs, 14 free Legacy packs, or your own imported PNGs.",
        "",
        build_footer(settings),
    ]
    return title, "\n".join(body_lines)


def build_changelog_post_copy(
    entry: dict[str, Any],
    settings: dict[str, Any],
) -> tuple[str, str]:
    """Creates a clean Announcement-flaired Reddit changelog post for a Play Store AAB release."""
    version = str(entry["version"]).strip()
    version_code = entry.get("version_code")
    changes = entry.get("changes", [])

    title = f"#Hex Next v{version} Update — What's New"
    code_note = f" (Build {version_code})" if version_code else ""

    bullet_lines = []
    for line in changes:
        cleaned = line.strip()
        if cleaned.startswith(("- ", "• ", "* ")):
            cleaned = cleaned[2:].strip()
        bullet_lines.append(f"- {cleaned}")

    body_lines = [
        f"## #Hex Next v{version}{code_note} is rolling out!",
        "",
        "A new **#Hex Next** release has completed its Android Universal / Google Play `.aab` build pipeline. "
        "Here is everything included in this version:",
        "",
        "### What's New",
        *bullet_lines,
        "",
        "If you use the optional **HexNext-QS-Notifications-Module** companion module (v3.8+), remember to check "
        "your Vector / LSPosed scope for any newly added companion apps and perform a soft reboot after module updates.",
        "",
        build_footer(settings),
    ]
    return title, "\n".join(body_lines)
