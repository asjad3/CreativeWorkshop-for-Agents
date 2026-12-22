"""Provider tests for python-barcode adapter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")


class BarcodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.txt = os.path.join(self.tmp, "sku.txt")
        with open(self.txt, "w", encoding="utf-8") as f:
            f.write("CW-2026-001\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True,
                             text=True, encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def test_generates_code128_svg(self):
        vec = self.call({"method": "invoke", "params": {
            "capability": "design.code.barcode@1",
            "settings": {"symbology": "code128", "write_text": True, "foreground": "#000000", "background": "#ffffff"},
            "inputs": {"text": {"path": self.txt, "format": "txt"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["vector"]
        with open(vec["path"], encoding="utf-8") as f:
            self.assertIn("<svg", f.read())
        self.assertEqual(vec["props"]["symbology"], "code128")

    def invoke(self, text, symbology="code128"):
        path = os.path.join(self.tmp, "input.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return self.call({"method": "invoke", "params": {
            "capability": "design.code.barcode@1", "settings": {"symbology": symbology},
            "inputs": {"text": {"path": path, "format": "txt"}}, "output_dir": self.tmp,
        }})[0]

    def assert_empty_input_error(self, text):
        error = self.invoke(text)["error"]
        self.assertIn("barcode text input is empty", error["message"])
        self.assertNotIn("index", error["message"])        # not the raw IndexError
        self.assertNotEqual(error["data"]["code"], "provider.unsupported")

    def test_empty_file_gives_a_clear_error(self):
        self.assert_empty_input_error("")

    def test_blank_file_gives_a_clear_error(self):
        self.assert_empty_input_error("  \n")

    def test_wrong_check_digit_or_extra_digits_are_rejected(self):
        for symbology, good in (("ean13", "4006381333931"), ("ean8", "96385074"), ("upca", "036000291452")):
            wrong = good[:-1] + str((int(good[-1]) + 1) % 10)
            for text in (wrong, good + "5"):
                res = self.invoke(text, symbology)
                self.assertIn(good, res.get("error", {}).get("message", ""), (text, res))
            for text in (good, good[:-1]):
                self.assertEqual(self.invoke(text, symbology)["result"]["outputs"]["vector"]["props"]["code"], good)

    def test_normal_code_still_produces_svg(self):
        vec = self.invoke("SKU-12345\n")["result"]["outputs"]["vector"]
        with open(vec["path"], encoding="utf-8") as f:
            self.assertIn("<svg", f.read())

    def test_code39_encodes_only_the_input(self):
        path = os.path.join(self.tmp, "code39.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("ABC123")
        vec = self.call({"method": "invoke", "params": {
            "capability": "design.code.barcode@1", "settings": {"symbology": "code39"},
            "inputs": {"text": {"path": path, "format": "txt"}}, "output_dir": self.tmp,
        }})[0]["result"]["outputs"]["vector"]
        self.assertEqual(vec["props"]["code"], "ABC123")

    def test_byte_order_mark_is_ignored(self):
        vec = self.invoke("\ufeffSKU-12345\n")["result"]["outputs"]["vector"]
        self.assertEqual(vec["props"]["code"], "SKU-12345")


if __name__ == "__main__":
    unittest.main()
