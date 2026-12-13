"""Gallery regression tests using known layer colors and geometry, without pack archives."""
import json
import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools import build_themes as gallery


class GalleryRenderingTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.folder = self.root / "pack"
        self.out = self.root / "site" / "demo"
        self.manifest = {
            "id": "demo",
            "layers": [],
            "colours": {"groups": {
                "qs_tile_active": {"light": "#FF112233", "dark": "#DDEEFF"},
                "qs_tile_inactive": {"light": "#445566", "dark": "#AABBCC"},
            }},
        }

    def add(self, category, resource, color, size=(96, 96), nine_patch=False):
        folder = self.folder / category
        folder.mkdir(parents=True, exist_ok=True)
        picture = Image.new("RGBA", size, color)
        if nine_patch:
            marked = Image.new("RGBA", (size[0] + 2, size[1] + 2), "black")
            marked.paste(picture, (1, 1))
            picture = marked
        picture.save(folder / (resource + (".9.png" if nine_patch else ".png")))
        self.manifest["layers"].append({"category": category, "resources": [resource], "path": category})

    def render(self):
        (self.folder / "pack.json").write_text(json.dumps(self.manifest))
        return gallery.build(gallery.Pack(self.folder), self.out)

    def test_status_sheet_preserves_visible_pixels(self):
        name = "stat_sys_wifi_signal_4"
        self.add("status-bar", name, "white", (57, 42))
        # High-frequency color and fractional coverage at the real Wi-Fi dimensions.
        image = Image.frombytes("RGBA", (57, 42), random.Random(123).randbytes(57 * 42 * 4))
        image.save(self.folder / "status-bar" / (name + ".png"))
        _, layout = self.render()
        with Image.open(self.out / layout["statusBar"][0]) as sheet:
            tile = sheet.convert("RGBA").crop((7, 15, 64, 57))
            for color in ("#141414", "white"):
                base = Image.new("RGBA", image.size, color)
                self.assertEqual(Image.alpha_composite(base, tile).tobytes(),
                                 Image.alpha_composite(base, image).tobytes())


if __name__ == "__main__":
    unittest.main()
