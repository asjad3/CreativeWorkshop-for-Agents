"""Provider tests for trimesh adapter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
CUBE = os.path.join(ROOT, "conformance", "fixtures", "mesh", "cube.obj")


class TrimeshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True, text=True,
                             encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def invoke(self, cap, settings=None, mesh_path=CUBE):
        out_dir = tempfile.mkdtemp(dir=self.tmp)
        fmt = os.path.splitext(mesh_path)[1].lstrip(".")
        return self.call({"method": "invoke", "params": {
            "capability": cap, "settings": settings or {},
            "inputs": {"mesh": {"path": mesh_path, "format": fmt}}, "output_dir": out_dir,
        }})[0]

    def test_repair_fills_a_missing_triangle(self):
        broken = os.path.join(self.tmp, "broken.obj")
        with open(CUBE, encoding="utf-8") as src, open(broken, "w", encoding="utf-8") as dest:
            dest.writelines(src.readlines()[:-1])
        result = self.invoke("3d.mesh.repair@1", mesh_path=broken)
        self.assertTrue(result["result"]["outputs"]["mesh"]["props"]["watertight"])

    def test_repair_turns_an_inside_out_body_outward(self):
        with open(CUBE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        verts = [line.split()[1:] for line in lines if line.startswith("v ")]
        faces = [[int(i.split("/")[0]) for i in line.split()[1:]] for line in lines if line.startswith("f ")]
        path = os.path.join(self.tmp, "two.obj")
        with open(path, "w", encoding="utf-8") as f:
            for dx in (0, 3):
                f.writelines(f"v {float(x) + dx} {y} {z}\n" for x, y, z in verts)
            f.writelines("f " + " ".join(map(str, face)) + "\n" for face in faces)
            # Second cube: same faces wound backwards.
            f.writelines("f " + " ".join(str(i + len(verts)) for i in reversed(face)) + "\n" for face in faces)
        mesh = self.invoke("3d.mesh.repair@1", mesh_path=path)["result"]["outputs"]["mesh"]
        measured = self.invoke("3d.analyze.measure@1", mesh_path=mesh["path"])["result"]["outputs"]["measurements"]
        self.assertAlmostEqual(measured["props"]["volume"], 2.0, places=3)

    def test_gltf_and_3mf_reopen_without_sidecar_files(self):
        for fmt in ("gltf", "3mf"):
            with self.subTest(fmt=fmt):
                converted = self.invoke("3d.format.convert@1", {"format": fmt})
                self.assertNotIn("error", converted)
                mesh = converted["result"]["outputs"]["mesh"]
                path = os.path.join(tempfile.mkdtemp(dir=self.tmp), f"cube.{fmt}")
                shutil.copyfile(mesh["path"], path)
                reopened = self.invoke("3d.analyze.inspect@1", mesh_path=path)
                self.assertNotIn("error", reopened)
                props = reopened["result"]["outputs"]["report"]["props"]
                self.assertEqual(props["faces"], 12)
                self.assertTrue(props["is_watertight"])

    def test_inspect_measure_repair_transform(self):
        ins = self.invoke("3d.analyze.inspect@1")["result"]["outputs"]["report"]
        self.assertEqual(ins["props"]["vertices"], 8)
        self.assertEqual(ins["props"]["faces"], 12)
        self.assertTrue(ins["props"]["is_watertight"])
        with open(ins["path"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["vertices"] - report["edges"] + report["faces"], report["euler_number"])

        meas = self.invoke("3d.analyze.measure@1")["result"]["outputs"]["measurements"]
        self.assertAlmostEqual(meas["props"]["volume"], 1.0, places=3)
        self.assertAlmostEqual(meas["props"]["surface_area"], 6.0, places=3)

        rep = self.invoke("3d.mesh.repair@1", {"format": "glb"})["result"]["outputs"]["mesh"]
        self.assertEqual(rep["format"], "glb")

        tx = self.invoke("3d.mesh.transform@1", {
            "center": True, "scale": 2.0, "rotate_x": 0, "rotate_y": 90, "rotate_z": 0, "floor": True, "format": "stl"
        })["result"]["outputs"]["mesh"]
        self.assertEqual(tx["format"], "stl")
        meas2 = self.invoke("3d.analyze.measure@1", mesh_path=tx["path"])["result"]["outputs"]["measurements"]
        self.assertAlmostEqual(meas2["props"]["volume"], 8.0, places=2)

    def test_rejects_a_file_with_no_faces(self):
        path = os.path.join(self.tmp, "points.obj")
        with open(path, "w", encoding="utf-8") as f:
            f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\n")
        for cap in ("3d.format.convert@1", "3d.analyze.inspect@1"):
            self.assertIn("no faces", self.invoke(cap, mesh_path=path)["error"]["message"])


if __name__ == "__main__":
    unittest.main()
