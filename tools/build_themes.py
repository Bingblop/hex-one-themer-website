#!/usr/bin/env python3
"""Builds the theme gallery of the website from Hex Next pack files.

For every pack listed in tools/themes.json it reads the pack's pictures and writes a few small
WebP files to assets/themes/<id>/:

    wallpaper.webp                     the pack wallpaper
    card.webp, card-night.webp         the notification card art
    qs-bg.webp, qs-bg-night.webp       optional Quick panel backgrounds
    look-<key>.webp                    one RGBA sprite sheet per multicolor icon look in order
                                       (Frameless Icons (Generic), Frameless Icons (Unique),
                                       Framed Icons (Generic), Framed Icons (Unique)): Settings,
                                       My Files, Quick panel, power menu, navigation bar,
                                       App info, and lock screen art
    parts.webp                         switches (composed from track and thumb), checkboxes,
                                       radios and the dialer buttons, light and dark mode
    dialpad.webp, dialpad-night.webp   the picture behind the Phone keypad
    dial-key.webp, dial-key-night.webp key face behind each digit without nine-patch guides
    gesture-hints.webp                 navigation handles and swipe strips on dark and light screens

It then rewrites the block between "<!-- themes:begin -->" and "<!-- themes:end -->" in
index.html: the tab strip and the JSON manifest that assets/themes.js draws the panels from.

    python3 tools/build_themes.py --packs <folder with <id>.zip> --work <scratch folder>

Only pictures and display names leave a pack: no pack file, code or key is copied to the site.
The pack files are read as data. Needs Pillow (with WebP) and numpy.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import math
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

SITE = Path(__file__).resolve().parents[1]
CONFIG = SITE / "tools" / "themes.json"
OUT = SITE / "assets" / "themes"
INDEX = SITE / "index.html"
BEGIN, END = "<!-- themes:begin -->", "<!-- themes:end -->"

TILE = 96            # tile of the controls sheet, px
ATLAS_W = 720        # width of a look's sprite sheet, px
ICON_SHARE = 0.9     # how much of its tile an icon fills; the rest is transparent padding around it
PARTS_COLS = 8
BUILD_SCHEMA_VERSION = 9  # Refresh previously cached layouts with Generic icon tabs ordered before Unique.
OWNED = re.compile(r"(wallpaper|card|card-night|qs-bg|qs-bg-night|settings-bg|settings-bg-night|settings-header|settings-header-night|keyboard|keyboard-night|dialpad|dialpad-night|dial-key|dial-key-night|gesture-hints|bar|bar-night|dialog-box|dialog-box-night|lock-clock|lock-pin|lock-pattern|status-bar|flat-qs|parts|look-[a-z0-9-]+)\.webp")
APP_ICONS_FILE = "app-icons.webp"
FLAT_QS_TILE = 60
FLAT_QS_COLS = ATLAS_W // FLAT_QS_TILE
ICON_LOOKS: list[tuple[str, str, tuple[str, ...]]] = [
    ("regular-frameless", "Frameless Icons (Generic)", ("-frameless", "")),
    ("unique-frameless", "Frameless Icons (Unique)", ("-unique-frameless", "-frameless", "-unique", "")),
    ("regular-framed", "Framed Icons (Generic)", ("",)),
    ("unique-framed", "Framed Icons (Unique)", ("-unique", "")),
]
ICON_LOOK_SUFFIXES: dict[str, tuple[str, ...]] = {k: suffixes for k, _, suffixes in ICON_LOOKS}
SWITCH_SPAN = 2      # a switch takes two tiles
STATUS_BAR_TILE = 72
STATUS_BAR_COLS = 5
STATUS_BAR_ICONS = [
    ("Wi-Fi", "status-bar/stat_sys_wifi_signal_4"),
    ("Wi-Fi 6", "status-bar/stat_sys_wifi6_signal_4"),
    ("Wi-Fi 7", "status-bar/stat_sys_wifi7_signal_4"),
    ("Signal", "status-bar/stat_sys_signal_4"),
    ("5G", "status-bar/stat_sys_data_connected_5g"),
    ("LTE", "status-bar/stat_sys_data_connected_lte"),
    ("Charging", "status-bar/stat_sys_battery_charging"),
    ("Power Save", "status-bar/stat_sys_power_saving_mode"),
    ("Protect", "status-bar/stat_sys_battery_protection"),
    ("Bluetooth", "status-bar/stat_sys_data_bluetooth_connected"),
    ("Alarm", "status-bar/stat_sys_alarm"),
    ("Airplane", "status-bar/stat_sys_airplane_mode"),
    ("DND", "status-bar/stat_sys_do_not_disturb_mode"),
    ("Vibrate", "status-bar/stat_sys_ringer_vibrate"),
    ("Silent", "status-bar/stat_sys_ringer_silent"),
    ("VPN", "status-bar/stat_sys_vpn_ic"),
    ("Location", "status-bar/stat_sys_location"),
    ("Data Saver", "status-bar/stat_sys_data_saver"),
    ("Wi-Fi Call", "status-bar/stat_sys_wifi_signal_wifi_calling_4"),
    ("In Call", "status-bar/ic_stat_sys_phone_call"),
]
MAX_ENTRY = 16 * 1024 * 1024
IMAGE = re.compile(r".*\.(png|jpg|jpeg|webp)$", re.I)
STAGES = {"base": 0, "first": 1, "second": 2, "third": 3}

# The parts of One UI the gallery shows as icon grids, in page order: category, label, layout.
# "list" shows the first rows with their names the way Settings and My Files do, "round" draws
# Quick panel tiles. A category a pack has beyond these is shown as a plain grid.
ICON_PARTS = [
    ("settingsicon", "Settings icons", "list", 72),
    ("myfilesicon", "My Files icons", "list", 72),
    ("qsglyph", "Quick panel glyphs", "round", 60),
    ("qsglyph_night", "Quick panel glyphs · Dark mode", "round", 60),
    ("powermenu", "Power menu", "grid", 90),
    ("navbar", "Navigation bar", "grid", 60),
    ("appinfo", "App info buttons", "grid", 72),
    ("lockscreen", "Lock screen & fingerprint", "grid", 72),
    ("misc_night", "Miscellaneous · Dark mode", "grid", 72),
    ("misc", "Miscellaneous", "grid", 72),
]
OTHER_TILE = 72
CONTROL, DIALPAD = "control", "dialpad"
PANEL_PIECES = {"keypad_background"}
SKIP_BASES = {"icons", "mms", "msgbubble", "wabuble"}

# One UI 9 builds a switch from these drawables: (label, track, thumb) by day and by night.
SWITCHES = {
    False: [("On", "switch_track_on", "switch_thumb_on"),
            ("Off", "switch_track_off", "switch_thumb_off"),
            ("Disabled", "switch_track_disabled_on", "switch_thumb_disabled_on")],
    True: [("On", "switch_track_on", "switch_thumb_on"),
           ("Off", "switch_track_dark_off", "switch_thumb_off"),
           ("Disabled", "switch_track_disabled_on", "switch_thumb_dark_disabled_on")],
}
TRACK_W, TRACK_H, THUMB = 96, 60, 60   # One UI's own switch at 3 px per dp
WIDE_THUMB = 0.625

# Plain words for the picture names shown as captions and tooltips.
WORDS = {
    "adobe": "PDF", "excel": "spreadsheet", "word": "document", "ppt": "presentation", "etc": "other",
    "apk": "APK", "html": "HTML", "txt": "text", "zip": "ZIP", "usb": "USB", "sd": "SD", "nfc": "NFC",
    "qr": "QR", "sos": "SOS", "wifi": "Wi-Fi", "ai": "AI", "devicecare": "device care",
    "digitalwellbeing": "digital wellbeing", "homescreen": "home screen", "lockscreen": "lock screen",
    "donotdisturb": "do not disturb", "donot": "do not", "autorotate": "auto rotate", "land": "landscape",
    "port": "portrait", "colorcorrection": "color correction", "extradim": "extra dim",
    "eyecomfortshield": "eye comfort shield", "mobilehotspot": "mobile hotspot",
    "privacydisplay": "privacy display", "soundmode": "sound mode", "cameraaccess": "camera access",
    "microphoneaccess": "microphone access", "nearbydevices": "nearby devices", "sharesos": "share SOS",
    "multicontrol": "multi control", "emergencymode": "emergency mode", "emergencysos": "emergency SOS",
    "medicalinfo": "medical info", "mobiledata": "mobile data", "poweroff": "power off",
    "safemode": "safe mode", "sysbar": "", "samsung": "", "videocall": "video call", "wificall": "Wi-Fi call",
    "bluetoothcasttile": "Bluetooth cast", "fab": "call button", "btn": "button", "nav": "navigation", "bg": "", "image": "",
}
NAMES = {
    "google": "services", "galaxy_ai": "AI features", "home_google_drive": "cloud drive",
    "home_one_drive": "cloud storage", "quick_panel_icon_ms_windows_link": "link to PC",
    "ic_quick_panel_icon_dex_mode": "desktop mode", "sec_ic_auracast_tile": "audio broadcast",
    "ic_quick_panel_icon_quick_share": "share nearby", "ic_quick_panel_icon_smart_view": "screen cast",
    "ic_qp_oho": "one-handed mode", "wfc_qp_icon": "Wi-Fi calling", "wfc_qp_icon_zvv": "Wi-Fi calling 2",
    "ic_quick_panel_icon_cmc": "calls on other devices", "quick_panel_icon_s_finder": "search",
    "dialpad_fab_bg_image": "call button", "file_type_image": "image", "home_category_image": "images",
    "quick_panel_icon": "tile", "ic_quick_panel": "quick panel",
    "lock_fingerprint_": "fingerprint sensor", "lock_icon_locked_": "lock icon (locked)",
    "lock_icon_unlocked_": "lock icon (unlocked)",
    "clock_digit_0": "clock digit 0",
    "clock_digit_1": "clock digit 1",
    "clock_digit_2": "clock digit 2",
    "clock_digit_3": "clock digit 3",
    "clock_digit_4": "clock digit 4",
    "clock_digit_5": "clock digit 5",
    "clock_digit_6": "clock digit 6",
    "clock_digit_7": "clock digit 7",
    "clock_digit_8": "clock digit 8",
    "clock_digit_9": "clock digit 9",
}
PREFIXES = ("sec_ic_settings_", "sec_st_ic_", "sec_ic_", "ic_samsung_", "ic_quick_panel_icon_", "ic_quick_panel_",
            "quick_panel_icon_", "tile_icon_", "tw_ic_do_", "phone_keypad_ic_", "phone_keypad_", "file_type_",
            "home_category_", "home_", "misc_", "ic_", "sec_")


def caption(resource: str) -> str:
    """A readable name for a pack picture: "sec_ic_settings_devicecare" is "Device care"."""
    name = NAMES.get(resource)
    if name is None:
        stem = resource
        for prefix in PREFIXES:
            if stem.startswith(prefix) and len(stem) > len(prefix):
                stem = stem[len(prefix):]
                break
        name = NAMES.get(stem)
    if name is None:
        words = [w for w in stem.split("_") if not w.isdigit()]
        name = " ".join(filter(None, (WORDS.get(w, w) for w in words)))
    name = name.strip() or "picture"
    return name[0].upper() + name[1:]


# --- reading a pack ---------------------------------------------------------------------------

def extract(zip_path: Path, work: Path) -> Path:
    """Copies pack.json and the pictures of [zip_path] into work/<id>/ and returns that folder."""
    target = work / zip_path.stem
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename
            if info.is_dir() or info.file_size > MAX_ENTRY:
                continue
            if name not in ("pack.json", "lockscreen/fp_anim.json") and not IMAGE.match(name):
                continue
            dest = (target / name).resolve()
            if root not in dest.parents:
                continue  # a name that points outside the folder
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(info))
    return target


class Category:
    """A layer category name split into its part, its look options and day or night."""

    def __init__(self, raw: str):
        self.raw = raw
        head, *tokens = raw.split("-")
        self.night = False
        if head.endswith("_night"):
            head, self.night = head[:-6], True
        self.options = []
        for token in tokens:
            if token.endswith("_night"):
                token, self.night = token[:-6], True
            if token == "night":
                self.night = True
            elif token:
                self.options.append(token)
        self.base = head


class Pack:
    def __init__(self, folder: Path):
        self.folder = folder
        self.json = json.loads((folder / "pack.json").read_text("utf-8"))
        self.id = str(self.json["id"])
        self.name = str(self.json.get("name") or self.id)
        self.palette = {k: v for k, v in (self.json.get("palette") or {}).items() if isinstance(v, str)}
        self.files = {}
        for path in sorted(folder.rglob("*")):
            if path.is_file() and IMAGE.match(path.name):
                rel = path.relative_to(folder).as_posix()
                self.files.setdefault(rel.rsplit(".", 1)[0], path)   # "dir/resource" (a nine-patch keeps ".9")
        self.by_category: dict[str, list[dict]] = {}
        for layer in self.json.get("layers", []):
            self.by_category.setdefault(layer["category"], []).append(layer)

    def colour(self, slot: str | None, fallback: str) -> str:
        value = self.palette.get(slot or "", "")
        m = re.fullmatch(r"#(?:[0-9a-fA-F]{2})?([0-9a-fA-F]{6})", value)
        return "#" + m.group(1).upper() if m else fallback

    def looks(self) -> list[tuple[str, str]]:
        """The 4 multicolor icon preview tabs in exact gallery order."""
        has_unique_or_frameless = any(
            c.endswith("-unique") or c.endswith("-unique-frameless") or c.endswith("-frameless")
            for c in self.by_category
        )
        if has_unique_or_frameless:
            return [(key, label) for key, label, _ in ICON_LOOKS]
        return [("regular-framed", "Framed Icons (Generic)")]

    def stack(self, category: str, resource: str) -> list[tuple[Path, str | None]]:
        """The picture files of one drawable, bottom first, each with the slot that tints it."""
        out = []
        for layer in sorted(self.by_category.get(category, []), key=lambda l: STAGES.get(l.get("stage"), 4)):
            if resource not in layer.get("resources", []):
                continue
            base = layer["path"].strip("/") + "/" + resource
            path = self.files.get(base) or self.files.get(base + ".9")
            if path is None:
                continue
            tint = layer.get("tint") or {}
            out.append((path, tint.get("slot") if tint.get("kind") == "slot" else None))
        return out

    def resources(self, category: str) -> list[str]:
        seen = []
        for layer in self.by_category.get(category, []):
            for resource in layer.get("resources", []):
                if resource not in seen:
                    seen.append(resource)
        return sorted(seen)


# --- drawing ----------------------------------------------------------------------------------

def rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _normalize_hex(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"#?(?:[0-9a-fA-F]{2})?([0-9a-fA-F]{6})", value.strip())
    return "#" + m.group(1).upper() if m else None


def _qs_tile_bg(pack: Pack) -> str:
    """Resolves the pack's active Quick panel tile background matching Android PackArtSheet.kt."""
    cols = pack.json.get("colours") if isinstance(pack.json.get("colours"), dict) else {}
    groups = cols.get("groups") if isinstance(cols.get("groups"), dict) else {}
    qs_active = groups.get("qs_tile_active") if isinstance(groups.get("qs_tile_active"), dict) else {}
    primary = cols.get("primary") if isinstance(cols.get("primary"), dict) else {}
    for candidate in (
        qs_active.get("dark"),
        qs_active.get("light"),
        primary.get("dark"),
        primary.get("light"),
        cols.get("seed"),
        pack.palette.get("xx1"),
        pack.palette.get("lxx1"),
    ):
        norm = _normalize_hex(candidate)
        if norm is not None:
            return norm
    return "#3DE0F5"


def _qs_panels(pack: Pack) -> dict[str, str]:
    """Same fallback as quickPanelTiles in PackArtSheet: keep the card unless both colors exist."""
    cols = pack.json.get("colours")
    groups = cols.get("groups") if isinstance(cols, dict) else None
    if not isinstance(groups, dict):
        return {}
    active, inactive = groups.get("qs_tile_active"), groups.get("qs_tile_inactive")
    if not isinstance(active, dict) or not isinstance(inactive, dict):
        return {}
    panels = {}
    for mode in ("light", "dark"):
        on, off = _normalize_hex(active.get(mode)), _normalize_hex(inactive.get(mode))
        if on and off:
            panels[f"qs-{mode}-on"] = on
            panels[f"qs-{mode}-off"] = off
    return panels


def _readable_on(hex_colour: str) -> tuple[int, int, int]:
    """Black or white ink with highest WCAG contrast on [hex_colour], matching StudioComponents.readableOn."""
    r, g, b = (v / 255.0 for v in rgb(hex_colour))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b) + 0.05
    return (16, 20, 28) if (lum / 0.05 >= 1.05 / lum) else (255, 255, 255)


def _tint_mask(picture: Image.Image, ink: tuple[int, int, int]) -> Image.Image:
    """Applies BlendMode.SrcIn tint [ink] to an RGBA alpha mask, preserving exact anti-aliased alpha."""
    arr = np.asarray(picture.convert("RGBA"), dtype=np.uint8).copy()
    arr[..., 0] = ink[0]
    arr[..., 1] = ink[1]
    arr[..., 2] = ink[2]
    return Image.fromarray(arr)


def compose(pack: Pack, stack: list[tuple[Path, str | None]], night_slots: bool = False) -> Image.Image | None:
    """The layers of [stack] over each other at the size of the first, each multiplied by its tint."""
    out = None
    for path, slot in stack:
        layer = Image.open(path).convert("RGBA")
        if out is not None and layer.size != out.size:
            layer = layer.resize(out.size, Image.LANCZOS)
        if slot:
            if night_slots and slot.startswith("l"):
                slot = slot[1:]
            tint = np.array(rgb(pack.colour(slot, "#FFFFFF")) + (255,), dtype=np.float32) / 255.0
            layer = Image.fromarray((np.asarray(layer, dtype=np.float32) * tint).round().astype(np.uint8))
        out = layer if out is None else Image.alpha_composite(out, layer)
    return out


def fit(picture: Image.Image, width: int, height: int) -> Image.Image:
    """[picture] scaled to fit a transparent width x height tile, centred, never enlarged."""
    scale = min(width / picture.width, height / picture.height, 1.0)
    size = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
    if size != picture.size:
        picture = picture.resize(size, Image.LANCZOS)
    tile = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    tile.alpha_composite(picture, ((width - size[0]) // 2, (height - size[1]) // 2))
    return tile


def on(colour: str | None, picture: Image.Image, width: int, height: int, share: float = 1.0) -> Image.Image:
    """[picture] centred on a width x height tile (transparent when [colour] is None), filling [share] at most."""
    bg = (0, 0, 0, 0) if colour is None else rgb(colour) + (255,)
    tile = Image.new("RGBA", (width, height), bg)
    inner = fit(picture, max(1, round(width * share)), max(1, round(height * share)))
    tile.alpha_composite(inner, ((width - inner.width) // 2, (height - inner.height) // 2))
    return tile


def _luminance(rgb_values):
    values = np.asarray(rgb_values, dtype=np.float32) / 255
    linear = np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055) ** 2.4)
    return linear @ np.array([.2126, .7152, .0722], dtype=np.float32)


def _contrast(first, second):
    return (np.maximum(first, second) + .05) / (np.minimum(first, second) + .05)


def backdrop(picture: Image.Image, dark: str, light: str) -> str:
    """Keep the card unless the face needs a lighter surface. Leave room for WebP rounding."""
    pixels = np.asarray(picture.convert("RGBA"))
    solid = pixels[pixels[..., 3] >= 196, :3]
    if not solid.size:
        return dark
    face = _luminance(solid)
    on_card = _contrast(face, _luminance(rgb(dark))).mean()
    if on_card < 3.25 and _contrast(face, _luminance(rgb(light))).mean() > on_card:
        return light
    return dark


def dial_ink(picture: Image.Image, preferred: str) -> str:
    """Measure the label area, excluding the frame and the transparent corners."""
    w, h = picture.size
    center = np.asarray(picture.convert("RGBA"))[int(h * .27):round(h * .73), int(w * .32):round(w * .68)]
    solid = center[center[..., 3] >= 196, :3]
    if not solid.size:
        return preferred
    face = _luminance(solid)

    def score(ink):
        return np.percentile(_contrast(face, _luminance(rgb(ink))), 5)

    if score(preferred) >= 4.5:
        return preferred
    return max(("#FFFFFF", "#000000"), key=score)


class Patch:
    """A composed nine-patch: the picture inside its marker border, where it stretches, its padding."""

    def __init__(self, picture: Image.Image, guide: Image.Image | None):
        if guide is None or picture.width < 3 or picture.height < 3:
            self.image, self.xs, self.ys, self.pad = picture, [(0, picture.width)], [(0, picture.height)], (0, 0)
            return
        g = np.asarray(guide.convert("RGBA"))
        marked = lambda px: (px[:, 3] > 127) & (px[:, :3].sum(axis=1) < 96)
        self.image = picture.crop((1, 1, picture.width - 1, picture.height - 1))
        w, h = self.image.size
        self.xs = self._runs(marked(g[0, 1:-1])) or [(0, w)]
        self.ys = self._runs(marked(g[1:-1, 0])) or [(0, h)]
        bottom = self._runs(marked(g[-1, 1:-1]))
        self.pad = (bottom[0][0], w - bottom[-1][1]) if bottom else (0, 0)

    @staticmethod
    def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
        runs, start = [], None
        for i, on in enumerate(list(flags) + [False]):
            if on and start is None:
                start = i
            elif not on and start is not None:
                runs.append((start, i))
                start = None
        return runs

    @staticmethod
    def _segments(size: int, runs: list[tuple[int, int]], target: int) -> list[tuple[int, int, int]]:
        """(source start, source length, drawn length) along one axis for a picture drawn [target] long."""
        cuts, at = [], 0
        for a, b in runs:
            if a > at:
                cuts.append((at, a - at, False))
            cuts.append((a, b - a, True))
            at = b
        if at < size:
            cuts.append((at, size - at, False))
        fixed = sum(n for _, n, s in cuts if not s)
        stretch = sum(n for _, n, s in cuts if s)
        if stretch == 0 or target <= fixed:
            return [(a, n, n * target / size) for a, n, _ in cuts]
        return [(a, n, n * (target - fixed) / stretch if s else n) for a, n, s in cuts]

    def draw(self, width: int, height: int) -> Image.Image:
        out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        y = 0.0
        for sy, sh, dh in self._segments(self.image.height, self.ys, height):
            x = 0.0
            for sx, sw, dw in self._segments(self.image.width, self.xs, width):
                box = (round(x), round(y), round(x + dw), round(y + dh))
                if box[2] > box[0] and box[3] > box[1]:
                    piece = self.image.crop((sx, sy, sx + sw, sy + sh)).resize((box[2] - box[0], box[3] - box[1]), Image.BILINEAR)
                    out.paste(piece, box[:2])
                x += dw
            y += dh
        return out


def patch(pack: Pack, categories: list[str], names: list[str]) -> Patch | None:
    """The art of a switch part from the first of [categories] that draws one of [names]."""
    for category in categories:
        for name in names:
            stack = pack.stack(category, name)
            if not stack:
                continue
            picture = compose(pack, stack, night_slots=False)
            guide = next((Image.open(p) for p, _ in stack if p.name.lower().endswith(".9.png")), None)
            if guide is not None and guide.size != picture.size:
                guide = None
            return Patch(picture, guide)
    return None


def switch(track: Patch | None, thumb: Patch | None, on: bool, ink: tuple[int, int, int]) -> Image.Image:
    """A switch the way One UI 9 lays it out: the track 32 dp wide, the thumb at its own width at one end."""
    from PIL import ImageDraw

    track_h = track.image.height if track else TRACK_H
    thumb_w = thumb.image.width if thumb else THUMB
    thumb_h = thumb.image.height if thumb else THUMB
    t_pad = track.pad if track else (0, 0)
    k_pad = thumb.pad if thumb else (0, 0)
    body = max(thumb_w - k_pad[0] - k_pad[1], 0)
    extra = math.ceil(body - TRACK_W * WIDE_THUMB) if body / TRACK_W > WIDE_THUMB else 0
    width, height = TRACK_W + extra, max(track_h, thumb_h)
    slide = max(width - body - t_pad[0] - t_pad[1], 0)
    off = t_pad[0] - k_pad[0]
    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    left = extra // 2
    if track:
        out.alpha_composite(track.draw(width - 2 * left, height), (left, 0))
    else:
        ImageDraw.Draw(out).rounded_rectangle((left, 0, width - left - 1, height - 1), 30, fill=ink + (115 if on else 64,))
    x = off + (slide if on else 0)
    if thumb:
        layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
        layer.paste(thumb.draw(thumb_w, height), (x, 0))
        out = Image.alpha_composite(out, layer)
    else:
        inset = thumb_w * 0.1
        ImageDraw.Draw(out).ellipse((x + inset, height * 0.1, x + thumb_w - inset, height * 0.9), fill=(255, 255, 255, 255))
    return out



KEYBOARD_ROWS = ["qwertyuiop", "asdfghjkl", "^zxcvbnm<", "!,_.>"]   # ^ shift, < delete, _ space, ! symbols, > enter
KEYBOARD_SIZE = (720, 504)   # the keys and, above them, room for the toolbar row


def keyboard(pack: Pack, category: str) -> Image.Image | None:
    """The Samsung Keyboard as a pack draws it: its backdrop and its key art, four rows of keys.

    Letter keys use textinput_qwerty_btn, the shift, delete, symbols and enter keys the lighter
    textinput_qwerty_btn_light, as the keyboard does; each is a nine-patch stretched to the key.
    The letters take white or near black, whichever reads on the key's centre."""
    from PIL import ImageDraw, ImageFont
    back = patch(pack, [category], ["0bg", "keyboard_background_image"])
    key = patch(pack, [category], ["textinput_qwerty_btn"])
    if back is None and key is None:
        return None
    width, height = KEYBOARD_SIZE
    out = Image.new("RGBA", (width, height), rgb(pack.colour("xx0", "#101418")) + (255,))
    if back is not None:
        out.alpha_composite(back.draw(width, height))
    light = patch(pack, [category], ["textinput_qwerty_btn_light"]) or key
    gap, top = 8, 62
    row_h = (height - top - gap * (len(KEYBOARD_ROWS) + 1)) // len(KEYBOARD_ROWS)
    unit = (width - gap * 11) / 10
    size = int(row_h * 0.36)
    prefix = os.environ.get("PREFIX", "").strip()
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        f"{prefix}/share/fonts/TTF/DejaVuSans.ttf" if prefix else "",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/system/fonts/Roboto-Regular.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "DejaVuSans.ttf",
    ]
    font = None
    for candidate in font_candidates:
        if not candidate:
            continue
        try:
            font = ImageFont.truetype(candidate, size)
            break
        except OSError:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:   # Pillow before 10.1
            font = ImageFont.load_default()
    is_freetype = isinstance(font, ImageFont.FreeTypeFont)
    labels = {"^": "\u21e7", "<": "\u232b", "!": "!#1", ">": "\u21b5", "_": "", ",": ","}
    for r, row in enumerate(KEYBOARD_ROWS):
        spans = [4.6 if c == "_" else 1.5 if c in "^<!>" else 1.0 for c in row]
        total = sum(spans) * unit + gap * (len(row) - 1)
        x = (width - total) / 2
        y = top + gap + r * (row_h + gap)
        for c, span in zip(row, spans):
            w = int(span * unit)
            art = light if c in "^<!>" else key
            if art is not None:
                piece = art.draw(w, row_h)
                out.alpha_composite(piece, (int(x), y))
                centre = np.asarray(piece.convert("RGBA"))[row_h // 2, w // 2]
                level = centre[:3].mean() if centre[3] > 96 else np.asarray(out)[y + row_h // 2, int(x) + w // 2][:3].mean()
            else:
                level = 0
            text = labels.get(c, c)
            if text:
                ink = (20, 20, 24, 255) if level > 150 else (255, 255, 255, 255)
                draw = ImageDraw.Draw(out)
                if is_freetype:
                    draw.text((x + w / 2, y + row_h / 2), text, fill=ink, font=font, anchor="mm")
                else:
                    bb = draw.textbbox((0, 0), text, font=font)
                    draw.text(
                        (x + (w - (bb[2] - bb[0])) / 2 - bb[0], y + (row_h - (bb[3] - bb[1])) / 2 - bb[1]),
                        text,
                        fill=ink,
                        font=font,
                    )
            x += w + gap
    return out


def save(picture: Image.Image, path: Path, quality: int = 80) -> None:
    """[picture] as WebP: lossy, or lossless when that is smaller on compact sprite sheets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lossy = io.BytesIO()
    picture.save(lossy, "WEBP", quality=quality, method=4, alpha_quality=90, exact=False)
    best = lossy.getvalue()
    if picture.mode == "RGBA" and picture.width * picture.height <= 320_000 and len(best) < 160_000:
        exact = io.BytesIO()
        picture.save(exact, "WEBP", lossless=True, quality=80, method=4, exact=False)
        if exact.tell() < len(best):
            best = exact.getvalue()
    path.write_bytes(best)


def photo(source: Path, path: Path, width: int, quality: int) -> None:
    picture = Image.open(source)
    picture = picture.convert("RGBA" if "A" in picture.getbands() or picture.mode == "P" else "RGB")
    if picture.mode == "RGBA" and picture.getextrema()[3][0] == 255:
        picture = picture.convert("RGB")
    if picture.width > width:
        picture = picture.resize((width, round(picture.height * width / picture.width)), Image.LANCZOS)
    save(picture, path, quality)


def gesture_hints(pack: Pack, names: list[str], out: Path) -> tuple[list[str], list]:
    """Lay out the five long navigation strips as in GestureHintCard, outside the square grid."""
    handle, line = "ic_samsung_sysbar_gesture_handle_hint", "ic_samsung_sysbar_gesture_hint"
    strips = {}
    for name in (handle, line, handle + "_dark", line + "_dark", line + "_vi"):
        if name in names:
            picture = compose(pack, pack.stack("navbar", name))
            if picture is not None:
                strips[name] = picture
    if not strips:
        return names, []
    width = ATLAS_W
    rows = []
    for suffix, page in (("", "#000000"), ("_dark", "#FFFFFF")):
        if handle + suffix not in strips and line + suffix not in strips:
            continue
        row = Image.new("RGBA", (width, 108), page)
        if handle + suffix in strips:
            row.alpha_composite(fit(strips[handle + suffix], 404, 32), ((width - 404) // 2, 14))
        if line + suffix in strips:
            strip = fit(strips[line + suffix], 208, 32)
            for x in (24, 256, 488):
                row.alpha_composite(strip, (x, 62))
        rows.append(row)
    if line + "_vi" in strips:
        row = Image.new("RGBA", (width, 66), "#000000")
        row.paste("#F2F2F2", (width // 2, 0, width, row.height))
        for x in (0, width // 2):
            row.alpha_composite(fit(strips[line + "_vi"], width // 2, row.height), (x, 0))
        rows.append(row)
    sheet = Image.new("RGBA", (width, sum(row.height for row in rows)))
    top = 0
    for row in rows:
        sheet.alpha_composite(row, (0, top))
        top += row.height
    name = "gesture-hints.webp"
    save(sheet, out / name, 92)
    return [n for n in names if n not in strips], [name, width, sheet.height]


# --- one theme --------------------------------------------------------------------------------

def build(pack: Pack, out: Path) -> tuple[dict, dict]:
    """Writes the pictures of [pack] to [out]; returns its manifest entry and its layout."""
    for old in out.glob("*.webp") if out.is_dir() else []:
        if OWNED.fullmatch(old.name):
            old.unlink()
    layout: dict = {"pics": [], "looks": [], "parts": [], "modes": []}
    card_colour = pack.colour("xx5", "#1B2230")
    page_colour = pack.colour("lxx0", "#F2F4F8")

    # Wallpaper, notification cards, Settings backgrounds/headers, and Samsung Keyboard.
    wallpaper = pack.json.get("wallpaper")
    wall = pack.folder / wallpaper if isinstance(wallpaper, str) and (pack.folder / wallpaper).is_file() else None
    if wall is None:
        wall = next((p for stem, p in pack.files.items() if stem == "wallpaper"), None)
    if wall is not None:
        photo(wall, out / "wallpaper.webp", 640, 84)
        layout["pics"].append(["wallpaper.webp", "Wallpaper", "wall"])
    cards = sorted((p for stem, p in pack.files.items() if stem.startswith("notification/")), key=lambda p: ("night" in p.name, p.name))
    for i, card in enumerate(cards[:2]):
        name = "card-night.webp" if "night" in card.name else "card.webp"
        photo(card, out / name, 840, 84)
        layout["pics"].append([name, "Notification card, dark mode" if "night" in card.name else "Notification card", "card"])
    for stem, out_name, label, kind, max_w in (
        ("settings/bg_day", "settings-bg.webp", "Settings background", "sbg", 540),
        ("settings/bg_night", "settings-bg-night.webp", "Settings background, dark mode", "sbg", 540),
        ("settings/header_day", "settings-header.webp", "Settings header", "shdr", 720),
        ("settings/header_night", "settings-header-night.webp", "Settings header, dark mode", "shdr", 720),
    ):
        src_img = pack.files.get(stem)
        if src_img is not None:
            photo(src_img, out / out_name, max_w, 84)
            layout["pics"].append([out_name, label, kind])
    # Only stand-alone backgrounds are photos. Quick panel glyph layers stay
    # in their own icon grids, even when a resource name includes "background".
    for night, output in ((False, "qs-bg.webp"), (True, "qs-bg-night.webp")):
        suffix = r"[_-](?:night|dark)" if night else r"(?:[_-](?:day|light))?"
        match = re.compile(r"(?:quick[_-]?panel|qs)/(?:bg|background)" + suffix, re.I)
        background = next((p for stem, p in pack.files.items() if match.fullmatch(stem)), None)
        if background is not None:
            photo(background, out / output, 540, 88)
            label = "Quick panel background" + (", dark mode" if night else "")
            layout["pics"].append([output, label, "qsbg"])

    bars_out: list[list[str]] = []
    for stem, out_name, label, mode_k in (
        ("bar/track", "bar.webp", "Light mode", "day"),
        ("bar/track_night", "bar-night.webp", "Dark mode", "night"),
    ):
        src_img = pack.files.get(stem)
        if src_img is not None:
            photo(src_img, out / out_name, 640, 88)
            bars_out.append([out_name, label, mode_k])
    if bars_out:
        layout["bars"] = bars_out

    lock_art_out: list[list[str]] = []
    for stem, out_name, label, kind_k, max_w in (
        ("lockscreen/clock_art", "lock-clock.webp", "Clock art", "clock", 360),
        ("lockscreen/pin_btn", "lock-pin.webp", "PIN button art", "pin", 192),
        ("lockscreen/pattern_dot", "lock-pattern.webp", "Pattern dot art", "pattern", 96),
    ):
        src_img = pack.files.get(stem)
        if src_img is not None:
            photo(src_img, out / out_name, max_w, 88)
            lock_art_out.append([out_name, label, kind_k])
    if lock_art_out:
        layout["lockArt"] = lock_art_out

    # Popup dialog / alert box nine-patch art (Light & Dark).
    dialog_out: list[list[str]] = []
    for cat, out_name, label, mode_k in (
        ("box", "dialog-box.webp", "Light mode", "day"),
        ("box_night", "dialog-box-night.webp", "Dark mode", "night"),
    ):
        if cat in pack.by_category:
            box_patch = patch(pack, [cat], ["dialog_"])
            if box_patch is not None:
                save(box_patch.draw(460, 170), out / out_name, 88)
                dialog_out.append([out_name, label, mode_k])
    if dialog_out:
        layout["dialogBox"] = dialog_out

    # Curated 20-icon RGBA Status Bar sprite sheet (5 x 4, 72x72 tiles).
    sb_entries: list[tuple[str, Path]] = []
    for sb_label, sb_stem in STATUS_BAR_ICONS:
        src_img = pack.files.get(sb_stem)
        if src_img is not None:
            sb_entries.append((sb_label, src_img))
    if sb_entries:
        sb_rows = math.ceil(len(sb_entries) / STATUS_BAR_COLS)
        sb_sheet = Image.new("RGBA", (STATUS_BAR_COLS * STATUS_BAR_TILE, sb_rows * STATUS_BAR_TILE), (0, 0, 0, 0))
        sb_labels: list[str] = []
        for idx_sb, (sb_label, sb_path) in enumerate(sb_entries):
            with Image.open(sb_path) as raw_sb:
                im_sb = raw_sb.convert("RGBA")
            inner_sb = round(STATUS_BAR_TILE * 0.82)
            im_sb.thumbnail((inner_sb, inner_sb), Image.LANCZOS)
            cx = (idx_sb % STATUS_BAR_COLS) * STATUS_BAR_TILE + (STATUS_BAR_TILE - im_sb.width) // 2
            cy = (idx_sb // STATUS_BAR_COLS) * STATUS_BAR_TILE + (STATUS_BAR_TILE - im_sb.height) // 2
            sb_sheet.alpha_composite(im_sb, (cx, cy))
            sb_labels.append(sb_label)
        # Tiny colored edges lose contrast under chroma subsampling, even at quality 90.
        out.mkdir(parents=True, exist_ok=True)
        sb_sheet.save(out / "status-bar.webp", "WEBP", lossless=True, quality=80, method=4)
        layout["statusBar"] = ["status-bar.webp", STATUS_BAR_COLS, sb_rows, sb_labels]

    # Flat Quick panel icons (qsglyph-qsflat): pure alpha masks tinted with readable ink on active tile color.
    qs_tile_bg = _qs_tile_bg(pack)
    flat_names = [
        r for r in pack.resources("qsglyph-qsflat")
        if pack.stack("qsglyph-qsflat", r) and not pack.stack("qsglyph-qsflat", r)[0][0].name.endswith(".9.png")
    ]
    if flat_names:
        flat_ink = _readable_on(qs_tile_bg)
        flat_rows = math.ceil(len(flat_names) / FLAT_QS_COLS)
        flat_sheet = Image.new("RGBA", (FLAT_QS_COLS * FLAT_QS_TILE, flat_rows * FLAT_QS_TILE), (0, 0, 0, 0))
        for idx_fq, resource in enumerate(flat_names):
            stack = pack.stack("qsglyph-qsflat", resource)
            raw_fq = compose(pack, stack, night_slots=False)
            if raw_fq is None:
                continue
            tinted_fq = _tint_mask(raw_fq, flat_ink)
            flat_sheet.alpha_composite(
                on(None, tinted_fq, FLAT_QS_TILE, FLAT_QS_TILE, ICON_SHARE),
                ((idx_fq % FLAT_QS_COLS) * FLAT_QS_TILE, (idx_fq // FLAT_QS_COLS) * FLAT_QS_TILE),
            )
        save(flat_sheet, out / "flat-qs.webp", 90)
        layout["flatQs"] = ["flat-qs.webp", FLAT_QS_COLS, flat_rows, [caption(n) for n in flat_names]]

    for category, name, label in (("keyboard", "keyboard.webp", "Samsung Keyboard"), ("keyboard_night", "keyboard-night.webp", "Samsung Keyboard, dark mode")):
        picture = keyboard(pack, category) if category in pack.by_category else None
        if picture is not None:
            save(picture.convert("RGB"), out / name, 84)
            layout["pics"].append([name, label, "keys"])

    # Icon looks: one sprite sheet per look, every part in the same tile order.
    categories = {raw: Category(raw) for raw in pack.by_category}
    bases = [c.base for c in categories.values() if not c.night and not c.options]
    # Dual-mode packs use distinct, contrast-matched multicolor glyphs in the two panels.
    night_qs = any(pack.stack("qsglyph_night", n) for n in pack.resources("qsglyph_night"))
    if night_qs:
        bases.append("qsglyph_night")
    night_misc = any(pack.stack("misc_night", n) for n in pack.resources("misc_night"))
    if night_misc:
        bases.append("misc_night")
    known = [p for p in ICON_PARTS if p[0] in bases]
    labels = pack.json.get("categories") or {}
    for base in bases:
        if base in SKIP_BASES or base in (CONTROL, DIALPAD) or any(base == p[0] for p in known):
            continue
        label = re.sub(r"\s*\([^)]*\)\s*$", "", str(labels.get(base, ""))).strip() or base.replace("_", " ").capitalize()
        known.append((base, label, "grid", OTHER_TILE))
    y = 0
    for base, label, kind, tile in known:
        allow_nine_patch = base in ("misc", "misc_night")
        names = [
            r for r in pack.resources(base)
            if pack.stack(base, r) and (allow_nine_patch or not pack.stack(base, r)[0][0].name.endswith(".9.png"))
        ]
        hints = []
        if base == "navbar":
            names, hints = gesture_hints(pack, names, out)
        if not names and not hints:
            continue
        if base == "qsglyph" and night_qs:
            label += " · Light mode"
        if base == "misc" and night_misc:
            label += " · Light mode"
        part = {"k": base, "label": label, "kind": kind, "t": tile, "y": y, "names": [caption(n) for n in names], "_res": names}
        if kind == "round":
            part["panel"] = "light" if base == "qsglyph" and night_qs else "dark"
        elif base == "misc_night":
            part["panel"] = "dark"
        elif base == "misc":
            part["panel"] = "light"
        if hints:
            part["hints"] = hints
        if any(base + suffix in pack.by_category for suffix in ("-unique", "-frameless", "-unique-frameless")):
            part["hasLooks"] = True
        layout["parts"].append(part)
        y += math.ceil(len(names) / (ATLAS_W // tile)) * tile
    looks = pack.looks()
    for index, (key, label) in enumerate(looks):
        if not y:
            break
        suffixes = ICON_LOOK_SUFFIXES.get(key, (f"-{key}", ""))
        sheet = Image.new("RGBA", (ATLAS_W, y), (0, 0, 0, 0))
        for part in layout["parts"]:
            base = part["k"]
            tile, cols = part["t"], ATLAS_W // part["t"]
            for i, resource in enumerate(part["_res"]):
                stack = []
                for suffix in suffixes:
                    candidate = base + suffix
                    stack = pack.stack(candidate, resource)
                    if stack:
                        break
                if not stack:
                    stack = pack.stack(base, resource)
                picture = compose(pack, stack, night_slots=part.get("panel") != "light")
                if picture is None:
                    continue
                guide_path = next((p for p, _ in stack if p.name.lower().endswith(".9.png")), None)
                if guide_path is not None:
                    with Image.open(guide_path) as guide:
                        if guide.size == picture.size:
                            picture = Patch(picture, guide).image
                if base == "navbar" and index == 0 and backdrop(picture, card_colour, page_colour) == page_colour:
                    part.setdefault("alt", []).append(i)
                sheet.alpha_composite(on(None, picture, tile, tile, ICON_SHARE), ((i % cols) * tile, part["y"] + (i // cols) * tile))
        name = f"look-{re.sub(r'[^a-z0-9]+', '', key.lower()) or index}.webp"
        save(sheet, out / name, 82)
        layout["looks"].append({"k": key, "label": label, "file": name})
    layout["atlas"] = [ATLAS_W, y]
    for part in layout["parts"]:
        del part["_res"]

    # Switches, One UI pack-art switches, checkboxes, radios and the dialer buttons, by day and by night, on one RGBA sheet.
    cells: list[tuple[Image.Image, int]] = []   # picture, tiles wide
    modes = []
    for night in (False, True):
        suffix = "_night" if night else ""
        control = [c for c in (CONTROL + suffix, CONTROL) if c in pack.by_category]
        oneui_cat = f"{CONTROL}{suffix}-oneuiswitch"
        oneui_control = [c for c in (oneui_cat, f"{CONTROL}-oneuiswitch") if c in pack.by_category]
        dial = DIALPAD + suffix if DIALPAD + suffix in pack.by_category else (DIALPAD if DIALPAD in pack.by_category else None)
        if night and CONTROL + suffix not in pack.by_category and (dial is None or dial == DIALPAD):
            continue
        mode = {
            "k": "night" if night else "day",
            "label": "Dark mode" if night else "Light mode",
            "switches": [],
            "oneuiSwitches": [],
            "controls": [],
            "dial": [],
        }
        ink = rgb(pack.colour("xx3" if night else "lxx3", "#FFFFFF" if night else "#101010"))
        if control and (not night or control[0].endswith("_night")):
            drawn = []
            for label, track_name, thumb_name in SWITCHES[night]:
                track = patch(pack, control, ["sesl_" + track_name, track_name])
                thumb = patch(pack, control, ["sesl_" + thumb_name, thumb_name])
                if track is not None or thumb is not None:
                    drawn.append((label, switch(track, thumb, label != "Off", ink)))
            # One scale for the three states, at most twice the size on the phone, cut to what is drawn.
            boxes = [p.getbbox() for _, p in drawn if p.getbbox()]
            if boxes:
                box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
                zoom = min(2.0, SWITCH_SPAN * TILE * 0.92 / (box[2] - box[0]), TILE * 0.88 / (box[3] - box[1]))
                for label, picture in drawn:
                    picture = picture.crop(box)
                    picture = picture.resize((round(picture.width * zoom), round(picture.height * zoom)), Image.LANCZOS)
                    mode["switches"].append([label, len(cells)])
                    cells.append((on(None, picture, SWITCH_SPAN * TILE, TILE), SWITCH_SPAN))
            if oneui_control:
                drawn_oneui = []
                for label, track_name, thumb_name in SWITCHES[night]:
                    track = patch(pack, oneui_control, ["sesl_" + track_name, track_name])
                    thumb = patch(pack, oneui_control, ["sesl_" + thumb_name, thumb_name])
                    if track is not None or thumb is not None:
                        drawn_oneui.append((label, switch(track, thumb, label != "Off", ink)))
                oboxes = [p.getbbox() for _, p in drawn_oneui if p.getbbox()]
                if oboxes:
                    obox = (min(b[0] for b in oboxes), min(b[1] for b in oboxes), max(b[2] for b in oboxes), max(b[3] for b in oboxes))
                    ozoom = min(2.0, SWITCH_SPAN * TILE * 0.92 / (obox[2] - obox[0]), TILE * 0.88 / (obox[3] - obox[1]))
                    for label, picture in drawn_oneui:
                        picture = picture.crop(obox)
                        picture = picture.resize((round(picture.width * ozoom), round(picture.height * ozoom)), Image.LANCZOS)
                        mode["oneuiSwitches"].append([label, len(cells)])
                        cells.append((on(None, picture, SWITCH_SPAN * TILE, TILE), SWITCH_SPAN))
            for resource in pack.resources(control[0]):
                stack = pack.stack(control[0], resource)
                if not stack or stack[0][0].name.endswith(".9.png"):
                    continue
                mode["controls"].append([caption(resource), len(cells)])
                cells.append((on(None, compose(pack, stack), TILE, TILE, 0.8), 1))
        if dial and (not night or dial.endswith("_night")):
            key = patch(pack, [dial], ["keypad_button_bg"])
            if key is not None:
                name = "dial-key-night.webp" if night else "dial-key.webp"
                save(key.image, out / name, 90)
                mode["key"] = name
                preferred = pack.colour("xx3", "#FFFFFF") if night else pack.colour("lxx3", "#10141C")
                mode["keyInk"] = dial_ink(key.image, preferred)
            for resource in pack.resources(dial):
                if resource == "keypad_button_bg" and key is not None:
                    continue
                stack = pack.stack(dial, resource)
                if not stack:
                    continue
                if resource in PANEL_PIECES:
                    name = f"dialpad{'-night' if night else ''}.webp"
                    photo(stack[0][0], out / name, 560, 84)
                    mode["panel"] = name
                    continue
                picture = compose(pack, stack)
                use_alt = backdrop(picture, card_colour, page_colour) == page_colour
                mode["dial"].append([caption(resource), len(cells), "alt" if use_alt else ""])
                cells.append((on(None, picture, TILE, TILE, ICON_SHARE), 1))
        if mode["switches"] or mode["oneuiSwitches"] or mode["controls"] or mode["dial"] or "panel" in mode or "key" in mode:
            modes.append(mode)
    if cells:
        # Lay the tiles out row by row; a switch never wraps.
        places, col, row = [], 0, 0
        for _, span in cells:
            if col + span > PARTS_COLS:
                col, row = 0, row + 1
            places.append((col, row))
            col += span
        sheet = Image.new("RGBA", (PARTS_COLS * TILE, (row + 1) * TILE), (0, 0, 0, 0))
        for (picture, _), (c, r) in zip(cells, places):
            sheet.alpha_composite(picture, (c * TILE, r * TILE))
        save(sheet, out / "parts.webp", 86)
        for mode in modes:
            for key in ("switches", "oneuiSwitches", "controls"):
                mode[key] = [[label, *places[i]] for label, i in mode[key]]
            mode["dial"] = [
                [label, *places[i], flag] if flag else [label, *places[i]]
                for label, i, flag in mode["dial"]
            ]
        layout["sheet"] = ["parts.webp", PARTS_COLS, row + 1]
    layout["modes"] = modes

    fp_anim = None
    fp_anim_path = pack.folder / "lockscreen" / "fp_anim.json"
    if fp_anim_path.is_file():
        try:
            raw_fp = json.loads(fp_anim_path.read_text("utf-8"))
            if isinstance(raw_fp, dict):
                fp_anim = {
                    k: raw_fp[k]
                    for k in (
                        "style", "name", "primaryColor", "secondaryColor",
                        "glowColor", "particleCount", "ringCount", "rotationDeg", "shape",
                    )
                    if k in raw_fp
                }
        except Exception:
            fp_anim = None

    app_icons_path = out / APP_ICONS_FILE
    if app_icons_path.is_file():
        with Image.open(app_icons_path) as ai_img:
            layout["appIcons"] = [APP_ICONS_FILE, ai_img.width, ai_img.height]

    palette_c = {
        "bg": pack.colour("xx0", "#10141C"), "card": pack.colour("xx5", "#1B2230"), "ink": pack.colour("xx3", "#FFFFFF"),
        "accent": pack.colour("xx1", "#3DE0F5"), "second": pack.colour("xx2", "#FF6B5B"),
        "qsTile": qs_tile_bg,
        **_qs_panels(pack),
        "page": pack.colour("lxx0", "#F2F4F8"), "pageCard": pack.colour("lxx5", "#E3E7EE"),
        "pageInk": pack.colour("lxx3", "#10141C"), "pageAccent": pack.colour("lxx1", "#1E6FD9"),
    }
    digest = hashlib.sha256()
    for path in sorted(out.glob("*.webp")):
        if OWNED.fullmatch(path.name) or path.name == APP_ICONS_FILE:
            digest.update(path.name.encode() + path.read_bytes())
    # Display labels change independently of the WebP data.
    digest.update(json.dumps(palette_c, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    if fp_anim:
        digest.update(json.dumps(fp_anim, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    entry = {
        "id": pack.id,
        "name": pack.name,
        "v": digest.hexdigest()[:8],
        "c": palette_c,
    }
    if fp_anim:
        entry["fpAnim"] = fp_anim
    return entry, layout


# --- the page ---------------------------------------------------------------------------------

def page_block(manifest: dict) -> str:
    tabs = []
    for i, theme in enumerate(manifest["themes"]):
        free_badge = '<span class="tab-free">Free</span>' if theme.get("free") else ""
        tabs.append(
            f'<button class="tab" role="tab" type="button" id="b-{theme["id"]}" data-theme="{theme["id"]}" '
            f'aria-selected="{"true" if i == 0 else "false"}" aria-controls="theme-panel" tabindex="{0 if i == 0 else -1}" '
            f'style="--accent:{theme["c"]["accent"]}"><i></i>{html.escape(theme["name"])}{free_badge}</button>'
        )
    data = json.dumps(manifest, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    return (
        f"{BEGIN}\n"
        "    <!-- Written by tools/build_themes.py: do not edit by hand. -->\n"
        '    <div class="rail" id="theme-rail">\n'
        '      <button class="rail-btn prev" type="button" aria-label="Scroll the themes back" tabindex="-1" hidden>'
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button>\n'
        f'      <div class="tabs" role="tablist" aria-label="Theme packs" aria-orientation="horizontal">\n        '
        + "\n        ".join(tabs) + "\n      </div>\n"
        '      <button class="rail-btn next" type="button" aria-label="Scroll the themes forward" tabindex="-1" hidden>'
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></button>\n'
        "    </div>\n"
        f'    <div class="pack" id="theme-panel" role="tabpanel" aria-labelledby="b-{manifest["themes"][0]["id"]}" tabindex="-1">\n'
        f'      <noscript><p class="pack-note">Turn on JavaScript to browse the art of all {len(manifest["themes"])} packs.</p></noscript>\n'
        "    </div>\n"
        f'    <script type="application/json" id="themes-data">{data}</script>\n'
        f"    {END}"
    )


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _pack_outputs_exist(pack_id: str, layout: dict) -> bool:
    pack_dir = OUT / pack_id
    if not pack_dir.is_dir():
        return False
    needed: list[str] = []
    for pic in layout.get("pics") or []:
        needed.append(pic[0])
    for look in layout.get("looks") or []:
        needed.append(look["file"])
    for part in layout.get("parts") or []:
        if part.get("hints"):
            needed.append(part["hints"][0])
    for key in ("bars", "lockArt", "dialogBox"):
        for item in layout.get(key) or []:
            needed.append(item[0])
    sb = layout.get("statusBar")
    if sb:
        needed.append(sb[0])
    fq = layout.get("flatQs")
    if fq:
        needed.append(fq[0])
    ai = layout.get("appIcons")
    if ai:
        needed.append(ai[0])
    sheet_meta = layout.get("sheet")
    if sheet_meta:
        needed.append(sheet_meta[0])
    for mode in layout.get("modes") or []:
        if isinstance(mode, dict):
            for key in ("panel", "key"):
                if mode.get(key):
                    needed.append(mode[key])
    return all((pack_dir / name).is_file() for name in needed)


def _build_one(task: tuple[str, str, str, str]) -> tuple[str, dict, dict, int, str]:
    pack_id, source_str, work_str, zip_sha = task
    import shutil
    pack_work = Path(work_str) / pack_id
    try:
        pack = Pack(extract(Path(source_str), pack_work))
        entry, layout = build(pack, OUT / pack_id)
        entry["id"] = pack_id
        size = sum(
            p.stat().st_size
            for p in (OUT / pack_id).glob("*.webp")
            if OWNED.fullmatch(p.name) or p.name == APP_ICONS_FILE
        )
        return pack_id, entry, layout, size, zip_sha
    finally:
        shutil.rmtree(pack_work, ignore_errors=True)


def main() -> int:
    import concurrent.futures
    import os
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--packs", required=True, type=Path, help="folder with the pack files, <id>.zip")
    parser.add_argument("--work", required=True, type=Path, help="scratch folder the pictures are unpacked into")
    parser.add_argument("--only", default="", help="comma-separated ids to redraw; the others keep their pictures")
    parser.add_argument("--changed-only", action="store_true", help="skip packs whose zip SHA-256 and schema match tools/themes.lock.json")
    parser.add_argument("--no-page", action="store_true", help="leave index.html alone")
    parser.add_argument("--workers", type=int, default=max(1, min(8, os.cpu_count() or 2)), help="parallel pack workers")
    args = parser.parse_args()

    config = json.loads(CONFIG.read_text("utf-8"))
    order = config["order"]
    names = config.get("displayNames", {})
    external_names = os.environ.get("HEX_PACK_DISPLAY_NAMES")
    if external_names:
        supplied = json.loads(Path(external_names).read_text("utf-8"))
        if not isinstance(supplied, dict) or any(
            not isinstance(supplied.get(key), str) or not supplied[key].strip()
            for key in order
        ):
            raise SystemExit("HEX_PACK_DISPLAY_NAMES must include a title for each website pack")
        names = {key: supplied[key] for key in sorted(order)}
    only = {x for x in args.only.split(",") if x}
    cache_path = SITE / "tools" / "themes.lock.json"
    cache = json.loads(cache_path.read_text("utf-8")) if cache_path.is_file() else {}
    missing, skipped, themes, layouts = [], 0, [], []

    to_build: list[tuple[str, str, str, str]] = []
    for pack_id in order:
        if not re.fullmatch(r"[a-z0-9_-]+", pack_id):
            raise SystemExit(f"bad pack id {pack_id!r}")
        if only and pack_id not in only:
            continue
        source = args.packs / f"{pack_id}.zip"
        if not source.is_file():
            missing.append(pack_id)
            continue
        zip_sha = _file_sha256(source)
        app_icons_path = OUT / pack_id / APP_ICONS_FILE
        app_icons_sha = _file_sha256(app_icons_path) if app_icons_path.is_file() else None
        cached = cache.get(pack_id)
        if (
            args.changed_only
            and not only
            and isinstance(cached, dict)
            and cached.get("schemaVersion") == BUILD_SCHEMA_VERSION
            and cached.get("zipSha256") == zip_sha
            and cached.get("appIconsSha256") == app_icons_sha
            and isinstance(cached.get("layout"), dict)
            and _pack_outputs_exist(pack_id, cached["layout"])
        ):
            skipped += 1
            continue
        to_build.append((pack_id, str(source), str(args.work), zip_sha))

    if to_build:
        if args.workers <= 1 or len(to_build) <= 1:
            built_results = [_build_one(t) for t in to_build]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
                built_results = list(pool.map(_build_one, to_build))
        for pack_id, entry, layout, size, zip_sha in built_results:
            app_icons_path = OUT / pack_id / APP_ICONS_FILE
            app_icons_sha = _file_sha256(app_icons_path) if app_icons_path.is_file() else None
            cache[pack_id] = {
                "schemaVersion": BUILD_SCHEMA_VERSION,
                "zipSha256": zip_sha,
                "appIconsSha256": app_icons_sha,
                "entry": entry,
                "layout": layout,
            }
            print(f"{pack_id:16} {names.get(pack_id, entry['name']):18} {size / 1024:7.0f} KB", flush=True)

    free_ids = set(config.get("free") or ())
    for pack_id in order:
        if pack_id not in cache:
            continue
        entry, layout = cache[pack_id]["entry"], cache[pack_id]["layout"]
        # The public name may change while installed archives still use the previous
        # title. Apply it to cache hits, partial runs and rebuilt entries alike.
        if pack_id in names:
            entry["name"] = names[pack_id]
        if layout not in layouts:
            layouts.append(layout)
        item = {**entry, "l": layouts.index(layout)}
        if pack_id in free_ids:
            item["free"] = True
        themes.append(item)
    cache_path.write_text("{\n" + ",\n".join(json.dumps(k) + ": " + json.dumps(cache[k], separators=(",", ":"), ensure_ascii=False) for k in order if k in cache) + "\n}" + "\n", "utf-8")
    manifest = {"base": "assets/themes/", "layouts": layouts, "themes": themes}
    if not args.no_page and themes:
        text = INDEX.read_text("utf-8")
        a, b = text.find(BEGIN), text.find(END)
        if a < 0 or b < a:
            raise SystemExit("index.html has no themes:begin / themes:end block")
        INDEX.write_text(text[:a] + page_block(manifest) + text[b + len(END):], "utf-8")
    if external_names and config.get("displayNames") != names:
        # Keep manual rebuilds in sync after the upstream catalogue job exits.
        config["displayNames"] = names
        CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=1) + "\n", "utf-8")
    total = sum(
        p.stat().st_size
        for t in themes
        for p in (OUT / t["id"]).glob("*.webp")
        if OWNED.fullmatch(p.name) or p.name == APP_ICONS_FILE
    )
    print(f"{len(themes)} themes ({len(to_build)} rebuilt, {skipped} unchanged), {total / 1e6:.1f} MB of pictures, {len(layouts)} layout(s)")
    if missing:
        print("no pack file for: " + ", ".join(missing), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
