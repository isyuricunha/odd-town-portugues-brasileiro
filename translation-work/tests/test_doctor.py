from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
from doctor import SHAPES, SUPPORT, TOOLCHAIN, check_receipts, doctor
from toolkit import load, source_checks


class DoctorTests(unittest.TestCase):
    def test_git_normalization_preserves_receipt_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(WORK.parent / ".gitattributes", root / ".gitattributes")
            _, tooling = check_receipts(WORK.parent)
            self.assertEqual(tooling["pak_version"], 11)
            for source in WORK.glob("*.py"):
                dest = root / "translation-work" / source.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
            for name in (SHAPES, SUPPORT, TOOLCHAIN):
                (root / name).write_bytes((WORK.parent / name).read_bytes().replace(b"\n", b"\r\n"))
            check_receipts(root)
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args],
                                               stderr=subprocess.DEVNULL)
            git("init", "-q")
            git("add", ".gitattributes", "translation-work")
            for name in (SHAPES, SUPPORT, TOOLCHAIN):
                blob = git("show", f":{name}")
                self.assertNotIn(b"\r", blob)
                (root / name).write_bytes(blob)
            check_receipts(root)
            (root / SHAPES).write_bytes((root / SHAPES).read_bytes().replace(b'"pak_version":11', b'"pak_version":12'))
            with self.assertRaisesRegex(ValueError, "CHECKSUM_MISMATCH"):
                check_receipts(root)

    def test_arm64_preflight_with_mocked_platform_is_read_only(self):
        root = WORK.parent
        targets = [WORK / "translations" / "manifest.json", WORK / "runtime-support.json"]
        before = [(path.read_bytes(), path.stat().st_mtime_ns) for path in targets]
        with patch("platform.machine", return_value="aarch64"), \
             patch("platform.system", return_value="Linux"), \
             patch("platform.freedesktop_os_release",
                   return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}):
            result = doctor(root, load, source_checks)
        self.assertEqual(result["native_roundtrip"], "ok")
        self.assertEqual(before, [(path.read_bytes(), path.stat().st_mtime_ns) for path in targets])
        with patch("platform.machine", return_value="x86_64"):
            with self.assertRaisesRegex(ValueError, "UNSUPPORTED_ARCH"):
                doctor(root, load, source_checks)

    def test_native_binary_tamper(self):
        root = WORK.parent
        manifest, *_ = load(root)
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            native = next(iter(manifest["sources"]))
            target = temp / "EN" / native
            target.parent.mkdir(parents=True)
            target.write_bytes((root / "EN" / native).read_bytes() + b"\xff")
            with self.assertRaisesRegex(ValueError, "checksum"):
                source_checks(temp, {"sources": {native: manifest["sources"][native]}})
