import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from toolkit import WORK, apply, load
import transactions as txn
from workspace import batches, canonical_json, manifest

BATCH_COUNT = 100
BATCH_SIZE = 20


class ApplyTests(unittest.TestCase):
    def fixture(self, root, size=BATCH_SIZE, count=BATCH_COUNT):
        records = [{"id": f"package/{index:06}#key", "row": index,
                    "source_file": "Fixture.uexp", "key": f"{index:032X}", "EN": "Text {name}",
                    "PTBR": "", "context": {"speaker": {"certainty": "unknown"}}}
                   for index in range(size * count)]
        info = manifest(records, {}, [], size, {"version": "fixture"}, {})
        work = root / WORK
        work.mkdir(parents=True)
        for name, data in batches(records, size).items():
            (work / name).write_bytes(data)
        (work / "manifest.json").write_bytes(canonical_json(info))
        return records, info

    def test_500_cli_apply_operations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records, info = self.fixture(root)
            files = sorted((root / WORK).glob("batch-*.jsonl"))
            manifest_path = root / WORK / "manifest.json"
            expected_time = [file.stat().st_mtime_ns for file in files]
            expected_content = [file.read_bytes() for file in files]
            before_manifest = (manifest_path.stat().st_mtime_ns, manifest_path.read_bytes())
            payload = root / "payload.json"
            real = txn.commit

            def budgeted(root, changes, **kwargs):
                self.assertEqual(len(changes), 1)
                return real(root, changes, max_bytes=30_000, **kwargs)

            with patch.object(txn, "commit", budgeted):
                for step in range(500):
                    index = step % BATCH_COUNT
                    ordinal = index * BATCH_SIZE + step // BATCH_COUNT
                    item = records[ordinal]
                    value = f"Fixture {step} {{name}}"
                    payload.write_bytes(canonical_json({
                        "catalog_sha256": info["catalog_sha256"],
                        "entries": [{"id": item["id"], "PTBR": value}],
                    }))
                    result = apply(root, payload)
                    self.assertEqual(result["accepted"], [item["id"]])
                    self.assertEqual(result["written"], [files[index].relative_to(root).as_posix()])
                    rows = expected_content[index].splitlines(keepends=True)
                    rows[ordinal % BATCH_SIZE] = canonical_json({**item, "PTBR": value})
                    expected_content[index] = b"".join(rows)
                    expected_time[index] = files[index].stat().st_mtime_ns
                    self.assertEqual([file.stat().st_mtime_ns for file in files], expected_time)
                    history = txn.snapshots(root)
                    self.assertLessEqual(len(history), 10)
                    self.assertLessEqual(sum(size for _, size in history), 30_000)
                    self.assertEqual({file.name for file in history[-1][0].iterdir()},
                                     {"0.old", "receipt.json"})
            self.assertEqual([file.read_bytes() for file in files], expected_content)
            self.assertEqual((manifest_path.stat().st_mtime_ns, manifest_path.read_bytes()), before_manifest)

    def test_partial_rejection_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records, info = self.fixture(root, size=2, count=1)
            payload = root / "payload.json"
            first, second = (row["id"] for row in records)
            def update(entries, revision=info["catalog_sha256"], replace=False):
                payload.write_bytes(canonical_json({"catalog_sha256": revision, "entries": entries}))
                return apply(root, payload, replace)

            result = update([{"id": first, "PTBR": "Fixture {name}"},
                             {"id": second, "PTBR": "Fixture"}])
            self.assertEqual(result["accepted"], [first])
            self.assertIn(second, result["rejected"])
            self.assertIn(first, update([{"id": first, "PTBR": "Outra {name}"}])["rejected"])
            with self.assertRaisesRegex(ValueError, "outro catálogo"):
                update([], revision="wrong")
            with self.assertRaisesRegex(ValueError, "IDs ausentes"):
                update([{"id": "missing", "PTBR": "x"}])
            with self.assertRaisesRegex(ValueError, "duplicado"):
                update([{"id": first, "PTBR": "x"}] * 2)
            with txn.lock(root):
                txn.rollback(root)
            self.assertEqual(load(root)[1], records)
