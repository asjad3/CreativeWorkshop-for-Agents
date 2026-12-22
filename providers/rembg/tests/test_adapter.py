import os
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import adapter  # noqa: E402


class TestRembgAdapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.img = os.path.join(self.tmp.name, "subject.png")
        im = Image.new("RGB", (160, 160), (240, 240, 240))
        d = ImageDraw.Draw(im)
        d.ellipse([45, 35, 115, 125], fill=(20, 40, 140))
        im.save(self.img)

    def tearDown(self):
        self.tmp.cleanup()

    def test_remove_mask_and_crop(self):
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)

        r1 = adapter.invoke({
            "capability": "image.background.remove@1",
            "inputs": {"image": {"path": self.img, "format": "png"}},
            "settings": {"feather": 0.5},
            "output_dir": out_dir,
        })
        p1 = r1["outputs"]["image"]["path"]
        self.assertTrue(os.path.isfile(p1))
        with Image.open(p1) as cut:
            self.assertEqual(cut.mode, "RGBA")
            self.assertEqual(cut.size, (160, 160))

        r2 = adapter.invoke({
            "capability": "image.segment.subject@1",
            "inputs": {"image": {"path": self.img, "format": "png"}},
            "settings": {"invert": True},
            "output_dir": out_dir,
        })
        with Image.open(r2["outputs"]["mask"]["path"]) as mask:
            self.assertEqual(mask.mode, "L")

        r3 = adapter.invoke({
            "capability": "image.geometry.crop-to-subject@1",
            "inputs": {"image": {"path": self.img, "format": "png"}},
            "settings": {"padding": 0.1, "aspect_ratio": "1:1"},
            "output_dir": out_dir,
        })
        with Image.open(r3["outputs"]["image"]["path"]) as crop:
            self.assertGreater(crop.width, 0)
            self.assertAlmostEqual(crop.width / crop.height, 1.0, delta=0.05)

    def test_input_transparency_is_kept(self):
        path = os.path.join(self.tmp.name, "logo.png")
        with Image.open(self.img) as im:
            rgba = im.convert("RGBA")
        rgba.paste((20, 40, 140, 0), (65, 65, 95, 95))  # hole inside the subject
        rgba.save(path)
        res = adapter.invoke({"capability": "image.background.remove@1", "inputs": {"image": {"path": path, "format": "png"}},
                              "output_dir": self.tmp.name})
        with Image.open(res["outputs"]["image"]["path"]) as out:
            self.assertEqual(out.getpixel((80, 80))[3], 0)

    def test_exif_rotation_is_applied(self):
        path = os.path.join(self.tmp.name, "phone.jpg")
        exif = Image.Exif()
        exif[0x0112] = 6  # stored landscape, displayed portrait
        Image.new("RGB", (80, 40), (200, 200, 200)).save(path, exif=exif)
        for cap, key in (("image.background.remove@1", "image"), ("image.segment.subject@1", "mask"),
                         ("image.geometry.crop-to-subject@1", "image")):
            with self.subTest(cap=cap):
                res = adapter.invoke({"capability": cap, "inputs": {"image": {"path": path, "format": "jpeg"}},
                                      "settings": {"padding": 0.5}, "output_dir": self.tmp.name})
                with Image.open(res["outputs"][key]["path"]) as out:
                    self.assertGreater(out.height, out.width)

    def test_cmyk_and_16_bit_inputs(self):
        cmyk, gray = os.path.join(self.tmp.name, "print.jpg"), os.path.join(self.tmp.name, "gray16.png")
        Image.new("CMYK", (64, 64), (0, 200, 200, 0)).save(cmyk)
        Image.new("I;16", (64, 64), 20000).save(gray)
        for cap, path in (("image.geometry.crop-to-subject@1", cmyk), ("image.background.remove@1", gray)):
            with self.subTest(cap=cap):
                res = adapter.invoke({"capability": cap, "inputs": {"image": {"path": path}},
                                      "output_dir": self.tmp.name})
                with Image.open(res["outputs"]["image"]["path"]) as out:
                    if path == gray:
                        self.assertEqual(out.getpixel((32, 32))[:3], (78, 78, 78))
                    else:
                        self.assertEqual(out.mode, "RGB")


if __name__ == "__main__":
    unittest.main()
