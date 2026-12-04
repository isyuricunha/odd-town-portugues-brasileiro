import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
from build import build, verify
from catalog import PATCH
from sources import reconcile_sources
from toolkit import apply, load, source_checks
import transactions as txn


@unittest.skipUnless(os.getenv("ODD_TEST_REPAK"), "informe ODD_TEST_REPAK para o round-trip real")
class BuildTests(unittest.TestCase):
    def test_real_menu_roundtrip_and_tamper(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            source = Path(directory) / "fixture"
            for ext in (".uasset", ".uexp"):
                name = "PixelCity/Content/Main_Menu/Main_Menu" + ext
                target = source / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(WORK.parent / "EN" / name, target)
            with txn.lock(root):
                reconcile_sources(root, source, {"version": "1.0.2", "build": "fixture",
                                                 "platform": "Windows"}, None, 500)
            executable = Path(os.environ["ODD_TEST_REPAK"])
            with self.assertRaisesRegex(ValueError, "pendentes"):
                build(root, executable, load, source_checks)
            self.assertFalse((root / "PTBR").exists())
            manifest, records, *_ = load(root)
            payload = Path(directory) / "changes.json"
            payload.write_text(json.dumps({
                "catalog_sha256": manifest["catalog_sha256"],
                "entries": [{"id": row["id"], "PTBR": "FIXTURE" if row["EN"] == "Options" else row["EN"]}
                            for row in records],
            }), encoding="utf-8")
            self.assertFalse(apply(root, payload)["rejected"])
            receipt = build(root, executable, load, source_checks)
            self.assertEqual(verify(root, load, source_checks), receipt)
            (root / "PTBR" / PATCH).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "checksum"):
                verify(root, load, source_checks)
