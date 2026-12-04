import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
from catalog import MAIN_MENU, SOURCE_PAK
from odd_town import rebuild, scan
from sources import find_game, reconcile_sources
from toolkit import load
import transactions as txn
from workspace import canonical_json


class SourceTests(unittest.TestCase):
    def test_sync_overwritten_en_preserves_other_translations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "EN" / MAIN_MENU
            asset.parent.mkdir(parents=True)
            paths = [asset.with_suffix(ext) for ext in (".uasset", ".uexp")]
            source = tuple((WORK.parent / "EN" / MAIN_MENU).with_suffix(ext).read_bytes()
                           for ext in (".uasset", ".uexp"))
            for path, data in zip(paths, source):
                path.write_bytes(data)
            version = {"version": "1.0.2", "build": "fixture", "platform": "Windows"}
            with txn.lock(root):
                reconcile_sources(root, root / "EN", version, None, 5)
            _, original, original_batches, _ = load(root)
            for name, rows in original_batches.items():
                (root / name).write_bytes(b"".join(canonical_json({**row, "PTBR": row["EN"]})
                                                  for row in rows))
            current = load(root)
            key = next(row.key for row in scan(*source) if row.source == "Options")
            changed = rebuild(*source, {key: "Settings"})
            for path, data in zip(paths, changed):
                path.write_bytes(data)
            before = {name: (root / name).stat().st_mtime_ns for name in original_batches}
            dry = reconcile_sources(root, root / "EN", None, current, 5, dry_run=True)
            self.assertEqual([entry["change"] for entry in dry["entries"]], ["modified"])
            self.assertEqual({name: (root / name).stat().st_mtime_ns for name in before}, before)
            with txn.lock(root):
                result = reconcile_sources(root, root / "EN", None, current, 5)
                self.assertEqual(result["entries"][0]["old"]["PTBR"], "Options")
                updated = load(root)
                self.assertEqual(len(updated[1]), len(original))
                for row in updated[1]:
                    self.assertEqual(row["PTBR"], "" if row["key"] == key else row["EN"])
                unchanged = reconcile_sources(root, root / "EN", None, updated, 5)
                self.assertEqual(unchanged["written"], [])
            self.assertFalse((root / "PTBR").exists())

    def test_find_explicit_with_spaces_and_wrong_appid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            game = root / "Game With Spaces"
            original = game / SOURCE_PAK
            original.parent.mkdir(parents=True)
            original.write_bytes(b"fixture")
            self.assertEqual(find_game(game), game.resolve())
            with self.assertRaisesRegex(ValueError, "ausente"):
                find_game(root)
            appid = game / "PixelCity/Binaries/Win64/steam_appid.txt"
            appid.parent.mkdir(parents=True)
            appid.write_text("42\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "App ID"):
                find_game(game)

    def test_automatic_discovery_refuses_ambiguity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            steam_game = root / ".local/share/Steam/steamapps/common/Odd Town"
            custom_game = root / "custom"
            with patch("sources.Path.home", return_value=root), patch("sources.Path.cwd", return_value=root):
                with patch.dict(os.environ, {"ODD_TOWN_GAME_ROOT": str(custom_game),
                                             "ProgramFiles(x86)": str(root)}, clear=True):
                    with self.assertRaisesRegex(ValueError, "--game-root"):
                        find_game(None)
                    for game in (steam_game, custom_game):
                        file = game / SOURCE_PAK
                        file.parent.mkdir(parents=True)
                        file.write_bytes(b"fixture")
                    with self.assertRaisesRegex(ValueError, "ambígua"):
                        find_game(None)
                    (steam_game / SOURCE_PAK).unlink()
                    self.assertEqual(find_game(None), custom_game.resolve())
