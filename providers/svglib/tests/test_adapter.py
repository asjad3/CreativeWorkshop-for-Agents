"""Provider tests for svglib adapter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
SVG = os.path.join(ROOT, "conformance", "fixtures", "vector", "mark.svg")


class SvglibTests(unittest.TestCase):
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

    def test_converts_svg_to_pdf(self):
        doc = self.call({"method": "invoke", "params": {
            "capability": "vector.convert.pdf@1", "settings": {},
            "inputs": {"vector": {"path": SVG, "format": "svg"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["document"]
        with open(doc["path"], "rb") as f:
            self.assertTrue(f.read(5).startswith(b"%PDF-"))
        self.assertGreater(doc["props"]["bytes"], 100)

    def convert_text(self, svg):
        path = os.path.join(self.tmp, "in.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        return self.call({"method": "invoke", "params": {
            "capability": "vector.convert.pdf@1", "settings": {},
            "inputs": {"vector": {"path": path, "format": "svg"}}, "output_dir": self.tmp,
        }})[0]

    def test_sizes_unsized_svg_to_its_content(self):
        rect = '<rect x="10" y="10" width="200" height="100"/>'
        for attrs, size in (("", (210, 110)), ('width="200"', (150, 82.5)), ('height="100"', (157.5, 75))):
            doc = self.convert_text(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{rect}</svg>')
            props = doc["result"]["outputs"]["document"]["props"]
            self.assertEqual((props["width"], props["height"]), size, attrs)

    def test_rejects_unsized_svg_with_nothing_to_size_from(self):
        response = self.convert_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.assertIn("no size", response["error"]["message"])


if __name__ == "__main__":
    unittest.main()
