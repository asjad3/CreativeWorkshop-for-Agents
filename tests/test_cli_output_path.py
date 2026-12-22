import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "interface_cli_machine", ROOT / "interfaces/interface-cli/src/machine.py"
)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


class CliOutputPathTest(unittest.TestCase):
    def test_symlinked_directory_followed_by_dotdot(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_sub = base / "real" / "sub"
            real_sub.mkdir(parents=True)
            work = base / "work"
            work.mkdir()
            try:
                os.symlink(real_sub, work / "link", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            source = base / "source.png"
            source.write_bytes(b"png")
            output = str(work / "link" / ".." / "new" / "out.png")
            written = object.__new__(CLI.CLI)._write({"path": str(source), "format": "png"}, str(source), "target", output, 1)
            self.assertEqual(written, output)
            # Windows collapses link/.. before following the link. POSIX follows it first.
            expected, other = (work, real_sub.parent) if os.name == "nt" else (real_sub.parent, work)
            self.assertEqual((expected / "new" / "out.png").read_bytes(), b"png")
            self.assertFalse((other / "new").exists())

    def test_a_reader_that_leaves_early_gets_no_traceback(self):
        proc = subprocess.Popen([sys.executable, str(ROOT / "assembly/compose.py"), "search"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc.stdout.close()
        errors = proc.stderr.read()
        proc.stderr.close()
        proc.wait()
        self.assertEqual(errors, b"")


if __name__ == "__main__":
    unittest.main()
