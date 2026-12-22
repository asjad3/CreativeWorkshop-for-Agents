"""Provider tests for img2texture adapter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
IMG = os.path.join(ROOT, "conformance", "fixtures", "image", "landscape.png")


class Img2TextureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True,
                             text=True, encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def test_makes_seamless_tileable_png(self):
        img = self.call({"method": "invoke", "params": {
            "capability": "material.texture.make-tileable@1", "settings": {"overlap": 0.2},
            "inputs": {"image": {"path": IMG, "format": "png"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["image"]
        self.assertEqual(img["format"], "png")
        self.assertGreater(img["props"]["width"], 100)
        self.assertGreater(img["props"]["height"], 100)

    def test_keeps_orientation_depth_and_transparency(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # stored landscape, displayed portrait
        cases = (("phone.jpg", Image.new("RGB", (100, 60), (0, 0, 255)), {"exif": exif}),
                 ("gray16.png", Image.new("I;16", (100, 60), 20000), {}),
                 ("clear.png", Image.new("RGBA", (100, 60), (255, 0, 0, 0)), {}))
        for name, image, options in cases:
            with self.subTest(name=name):
                path = os.path.join(self.tmp, name)
                image.save(path, **options)
                out = self.call({"method": "invoke", "params": {
                    "capability": "material.texture.make-tileable@1", "inputs": {"image": {"path": path}},
                    "output_dir": self.tmp,
                }})[0]["result"]["outputs"]["image"]
                with Image.open(out["path"]) as result:
                    if name == "phone.jpg":
                        self.assertGreater(result.height, result.width)
                    elif name == "gray16.png":
                        self.assertEqual(result.getpixel((5, 5)), (78, 78, 78))
                    else:
                        self.assertEqual(result.getpixel((5, 5))[3], 0)


if __name__ == "__main__":
    unittest.main()
