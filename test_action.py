"""Run with the released CLI on PATH. No image fixtures are downloaded."""

import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


def png(tagged=False):
    def chunk(name, data):
        return (
            struct.pack(">I", len(data))
            + name
            + data
            + struct.pack(">I", zlib.crc32(name + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0))
        + (chunk(b"tEXt", b"Software\0Midjourney") if tagged else b"")
        + chunk(b"IDAT", zlib.compress(bytes(32 * 97)))
        + chunk(b"IEND", b"")
    )


class TestAction(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "checkout"
        self.root.mkdir()
        self.tagged = self.root / "site assets" / "a|<img>\n::error::.PNG"
        self.tagged.parent.mkdir()
        self.tagged.write_bytes(png(True))
        (self.root / "plain.png").write_bytes(png())
        (self.root / "link.png").symlink_to(self.tagged)

    def scan(self, path=".", policy="false"):
        output = self.base / "output"
        summary = self.base / "summary"
        output.write_text("")
        summary.write_text("")
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).with_name("inspect_images.py").absolute()),
            ],
            check=False,
            env=dict(
                os.environ,
                GITHUB_WORKSPACE=str(self.root),
                GITHUB_OUTPUT=str(output),
                GITHUB_STEP_SUMMARY=str(summary),
                IMAGE_PATH=path,
                FAIL_ON_SIGNAL=policy,
            ),
            cwd=self.base,
            capture_output=True,
            text=True,
        )
        return (
            result.returncode,
            output.read_text(),
            summary.read_text(),
            result.stdout + result.stderr,
        )

    def test_summary(self):
        def snapshot():
            return {
                p: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*")
                if p.is_file()
            }

        before = snapshot()
        code, output, summary, logs = self.scan()
        self.assertEqual(
            (code, output, logs), (0, "scanned=2\nfindings=1\nerrors=0\n", "")
        )
        self.assertIn("exif_generator", summary)
        self.assertIn("unknown", summary)
        self.assertIn(r"a&#124;&lt;img&gt;\n::error::", summary)
        self.assertEqual(before, snapshot())

    def test_policy(self):
        self.assertEqual(self.scan("site assets", "true")[0], 1)
        self.assertEqual(self.scan("plain.png", "true")[0], 0)

    def test_incomplete(self):
        (self.root / "bad.png").write_bytes(b"bad")
        self.assertEqual(
            self.scan("bad.png")[:2], (1, "scanned=0\nfindings=0\nerrors=1\n")
        )

    def test_invalid(self):
        (self.root / "empty").mkdir()
        for path, policy in [
            ("../checkout", "false"),
            (str(self.root), "false"),
            ("link.png", "false"),
            ("empty", "false"),
            (".", "yes"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.scan(path, policy)[:2], (1, ""))


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixtures"]:
        Path("fixtures").mkdir()
        Path("fixtures/tagged.png").write_bytes(png(True))
        Path("fixtures/plain.png").write_bytes(png())
    else:
        unittest.main()
