"""Provider tests for caesium-clt adapter."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
IMG = os.path.join(ROOT, "conformance", "fixtures", "image", "landscape.png")
GIF = os.path.join(ROOT, "conformance", "fixtures", "image", "anim.gif")
ROTATED_JPEG = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/4QAiRXhpZgAATU0AKgAAAAgAAQESAAMAAAABAAYAAAAAAAD/2wBDAAgGBgcGBQgHBwcJCQgK"
    "DBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEB"
    "AQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAk"
    "M2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKj"
    "pKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAA"
    "AAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl"
    "8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmq"
    "srO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5/ooooA//2Q=="
)

sys.path.insert(0, os.path.dirname(ADAPTER))
import adapter  # noqa: E402


class CaesiumTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        bin_dir = os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "bin")
        env = {**os.environ, "CW_BIN_DIR": bin_dir, "PYTHONUTF8": "1"}
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True,
                             text=True, encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def test_lossy_lossless_and_gif(self):
        lossy = self.call({"method": "invoke", "params": {
            "capability": "image.compress.lossy@1", "settings": {"quality": 70, "max_size": 0, "keep_metadata": False},
            "inputs": {"image": {"path": IMG, "format": "png"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["image"]
        self.assertTrue(os.path.isfile(lossy["path"]))
        self.assertGreater(lossy["props"]["bytes_after"], 0)

        opt = self.call({"method": "invoke", "params": {
            "capability": "image.compress.optimize@1", "settings": {"keep_metadata": False},
            "inputs": {"image": {"path": IMG, "format": "png"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["image"]
        self.assertTrue(os.path.isfile(opt["path"]))

        gif = self.call({"method": "invoke", "params": {
            "capability": "image.animated.optimize@1", "settings": {"quality": 80, "lossless": False},
            "inputs": {"image": {"path": GIF, "format": "gif"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
        }})[0]["result"]["outputs"]["image"]
        self.assertEqual(gif["format"], "gif")
        self.assertTrue(os.path.isfile(gif["path"]))

    def test_unreadable_input_is_named(self):
        with open(IMG, "rb") as f:
            truncated_png = f.read(100)
        for name, data, expected in (("empty.png", b"", "input file is empty"),
                                     ("photo.bmp", b"BM" + bytes(56), "could not read the input image"),
                                     ("truncated.png", truncated_png, "Error compressing file")):
            with self.subTest(name=name):
                src = os.path.join(self.tmp, name)
                with open(src, "wb") as f:
                    f.write(data)
                response = self.call({"method": "invoke", "params": {
                    "capability": "image.compress.lossy@1", "inputs": {"image": {"path": src}},
                    "output_dir": tempfile.mkdtemp(dir=self.tmp),
                }})[0]
                self.assertIn(expected, response["error"]["message"])

    def test_skipped_compression_keeps_the_original_image(self):
        # Require more savings than the input size so the CLI explicitly skips this image.
        out = adapter._run_compress(IMG, ["-q", "78", "--min-savings", "1MB"], self.tmp)["image"]
        with open(IMG, "rb") as src, open(out["path"], "rb") as saved:
            self.assertEqual(src.read(), saved.read())

    def test_bad_quality_is_not_reported_as_an_input_error(self):
        src = os.path.join(self.tmp, "empty.png")
        with open(src, "wb"):
            pass
        response = self.call({"method": "invoke", "params": {
            "capability": "image.compress.lossy@1", "settings": {"quality": 101},
            "inputs": {"image": {"path": src}}, "output_dir": self.tmp,
        }})[0]
        self.assertIn("--quality", response["error"]["message"])

    def test_stripped_output_keeps_exif_orientation(self):
        # 1x1 JPEG tagged "rotate 90" (EXIF orientation 6), the way phones save portraits.
        src = os.path.join(self.tmp, "portrait.jpg")
        with open(src, "wb") as f:
            f.write(base64.b64decode(ROTATED_JPEG))
        for cap in ("image.compress.lossy@1", "image.compress.optimize@1"):
            out = self.call({"method": "invoke", "params": {
                "capability": cap, "inputs": {"image": {"path": src, "format": "jpeg"}},
                "output_dir": tempfile.mkdtemp(dir=self.tmp),
            }})[0]["result"]["outputs"]["image"]
            with open(out["path"], "rb") as f:
                data = f.read()
            # Orientation entry (tag 0x0112, SHORT, count 1, value 6) in either byte order.
            self.assertTrue(b"\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06" in data
                            or b"\x12\x01\x03\x00\x01\x00\x00\x00\x06\x00" in data, cap)


if __name__ == "__main__":
    unittest.main()
