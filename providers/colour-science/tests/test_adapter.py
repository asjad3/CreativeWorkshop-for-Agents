"""Provider tests for colour-science LUT adapter."""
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
SPEC = os.path.join(ROOT, "conformance", "fixtures", "data", "sample.json")


class ColourScienceTests(unittest.TestCase):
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

    def test_create_convert_and_apply_lut(self):
        lut = self.call({"method": "invoke", "params": {
            "capability": "color.lut.create@1", "settings": {"preset": "warm", "size": 9, "strength": 1.0},
            "inputs": {"spec": {"path": SPEC, "format": "json"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["lut"]
        self.assertEqual(lut["format"], "cube")
        self.assertEqual(lut["props"]["size"], 9)

        conv = self.call({"method": "invoke", "params": {
            "capability": "color.lut.convert@1", "settings": {"format": "spi3d", "size": 5},
            "inputs": {"lut": {"path": lut["path"], "format": "cube"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["lut"]
        self.assertEqual(conv["format"], "spi3d")
        self.assertEqual(conv["props"]["size"], 5)

        img = self.call({"method": "invoke", "params": {
            "capability": "image.adjust.apply-lut@1",
            "settings": {"lut_path": lut["path"], "preset": "warm", "strength": 0.8},
            "inputs": {"image": {"path": IMG, "format": "png"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["image"]
        self.assertEqual((img["props"]["width"], img["props"]["height"]), (480, 320))

    def test_apply_lut_scales_16_bit_grays(self):
        photo = os.path.join(self.tmp, "deep.png")
        Image.new("I;16", (8, 8), 20000).save(photo)  # 78 in 8-bit
        out = self.call({"method": "invoke", "params": {
            "capability": "image.adjust.apply-lut@1", "settings": {"preset": "identity"},
            "inputs": {"image": {"path": photo, "format": "png"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["image"]
        with Image.open(out["path"]) as result:
            self.assertEqual(result.getpixel((4, 4)), (78, 78, 78))

    def test_invalid_spec_cannot_silently_produce_a_lut(self):
        requests = []
        for i, sample in enumerate(("{", "[]", '{"preset":"wram"}', '{"size":66}', '{"strength":-1}')):
            spec = os.path.join(self.tmp, f"look-{i}.json")
            with open(spec, "w", encoding="utf-8") as f:
                f.write(sample)
            requests.append({"method": "invoke", "params": {
                "capability": "color.lut.create@1", "inputs": {"spec": {"path": spec, "format": "json"}},
                "output_dir": self.tmp,
            }})
        responses = self.call(*requests)
        self.assertEqual(len(responses), len(requests))
        for response in responses:
            self.assertIn("error", response)
        self.assertFalse(any(name.endswith(".cube") for name in os.listdir(self.tmp)))

    def test_apply_lut_keeps_exif_orientation(self):
        photo = os.path.join(self.tmp, "sideways.jpg")
        source = Image.new("RGB", (40, 20), (200, 100, 50))
        exif = source.getexif()
        exif[274] = 6  # rotate 90 degrees to display
        source.save(photo, exif=exif)
        out = self.call({"method": "invoke", "params": {
            "capability": "image.adjust.apply-lut@1", "settings": {"preset": "identity"},
            "inputs": {"image": {"path": photo, "format": "jpeg"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["image"]
        self.assertEqual((out["props"]["width"], out["props"]["height"]), (20, 40))

    def test_resampling_keeps_the_input_domain(self):
        source = os.path.join(self.tmp, "wide.cube")
        rows = "".join(f"{r} {g} {b}\n" for b in (0, 1) for g in (0, 1) for r in (0, 1))
        with open(source, "w", encoding="utf-8") as f:
            f.write("LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 4 4 4\n" + rows)
        out = self.call({"method": "invoke", "params": {
            "capability": "color.lut.convert@1", "settings": {"format": "cube", "size": 3},
            "inputs": {"lut": {"path": source, "format": "cube"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["lut"]
        with open(out["path"], encoding="utf-8") as f:
            lines = [line.split() for line in f if line.strip()]
        domain_max = next(line for line in lines if line[0] == "DOMAIN_MAX")
        self.assertEqual([float(v) for v in domain_max[1:]], [4.0, 4.0, 4.0])
        middle = [line for line in lines if line[0][0].isdigit()][13]
        self.assertEqual([float(v) for v in middle], [0.5, 0.5, 0.5])

    def test_names_formats_that_can_hold_the_lut(self):
        for size_line, fmt in (("LUT_1D_SIZE 2\n0 0 0\n1 1 1\n", "spi3d"),
                               ("LUT_3D_SIZE 2\n" + "0 0 0\n" * 8, "spi1d")):
            path = os.path.join(self.tmp, "in.cube")
            with open(path, "w", encoding="utf-8") as f:
                f.write(size_line)
            response = self.call({"method": "invoke", "params": {
                "capability": "color.lut.convert@1", "settings": {"format": fmt},
                "inputs": {"lut": {"path": path, "format": "cube"}}, "output_dir": self.tmp,
            }})[0]
            self.assertIn("choose cube or csp", response["error"]["message"])


if __name__ == "__main__":
    unittest.main()
