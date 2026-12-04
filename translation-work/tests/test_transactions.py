import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import transactions as txn

WORK = "translation-work/translations/"


class TransactionTests(unittest.TestCase):
    def test_interruption_and_read_only_gc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = WORK + "batch-0001.jsonl"
            second = WORK + "batch-0002.jsonl"
            txn.write(root / first, b"first")
            txn.write(root / second, b"second")
            real_write = txn.write

            def failure(path, data):
                if path == root / second:
                    raise OSError("simulated interruption")
                real_write(path, data)

            with txn.lock(root), patch.object(txn, "write", failure):
                with self.assertRaisesRegex(OSError, "simulated interruption"):
                    txn.commit(root, {first: b"new", second: b"new"})
            self.assertEqual((root / first).read_bytes(), b"new")
            with self.assertRaisesRegex(ValueError, "interrompida"):
                txn.prune(root, True)
            with txn.lock(root):
                self.assertEqual(len(txn.recover(root)), 1)
                self.assertEqual((root / first).read_bytes(), b"first")
                self.assertEqual((root / second).read_bytes(), b"second")
                for value in (b"one", b"two", b"three"):
                    txn.commit(root, {first: value})
                history_before = txn.snapshots(root)
                self.assertEqual(len(txn.prune(root, True, max_count=2)), 1)
                self.assertEqual(txn.snapshots(root), history_before)
                self.assertEqual(len(txn.prune(root, False, max_count=2)), 1)
                self.assertEqual(len(txn.snapshots(root)), 2)

    def test_pruning_refuses_corruption_and_insufficient_headroom(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = WORK + "batch-0001.jsonl"
            with txn.lock(root):
                txn.commit(root, {name: b"old"})
                txn.commit(root, {name: b"new"})
                history = txn.snapshots(root)
                with patch.object(txn.shutil, "disk_usage") as disk:
                    disk.return_value.free = 0
                    with self.assertRaisesRegex(ValueError, "espaço insuficiente"):
                        txn.commit(root, {name: b"never"})
                self.assertEqual((root / name).read_bytes(), b"new")
                last, _ = history[-1]
                (last / "0.old").write_bytes(b"corrupted")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    txn.prune(root, False, max_count=1)
                self.assertTrue(history[0][0].exists())
                self.assertTrue(last.exists())

    def test_interruption_before_publishing_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = WORK + "batch-0001.jsonl"
            with txn.lock(root):
                txn.write(root / name, b"original")
                real_write = txn.write

                def failure(path, data):
                    if path.name == "receipt.json":
                        raise OSError("staging interrupted")
                    real_write(path, data)

                with patch.object(txn, "write", failure):
                    with self.assertRaisesRegex(OSError, "staging interrupted"):
                        txn.commit(root, {name: b"new"})
                self.assertEqual((root / name).read_bytes(), b"original")
                self.assertEqual(txn.recover(root), [])

    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "caminho"):
                txn.managed(Path(directory), "EN/../anything")


if __name__ == "__main__":
    unittest.main()
