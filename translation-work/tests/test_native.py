import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from odd_town import PACKAGE_MAGIC, rebuild, scan


from native_fixture import fixture


class NativeTests(unittest.TestCase):
    def test_lossless(self):
        source = fixture()
        self.assertEqual(rebuild(*source, {}), source)

    def test_unicode_resizes_exports(self):
        source = fixture()
        unit, = scan(*source)
        result = rebuild(*source, {unit.key: "Op\u00e7\u00f5es"})
        patched, = scan(*result)
        self.assertEqual(patched.source, "Op\u00e7\u00f5es")
        self.assertEqual(len(result[1]) - len(source[1]), 6)
        self.assertTrue(result[1].endswith(b"unrelated" + PACKAGE_MAGIC))

    def test_invalid_export_map(self):
        header, payload = fixture()
        with self.assertRaisesRegex(ValueError, "mapa de exports"):
            scan(header, payload[:-5] + PACKAGE_MAGIC)

    def test_unknown_key(self):
        with self.assertRaisesRegex(ValueError, "chaves ausentes"):
            rebuild(*fixture(), {"invalid": "test"})


if __name__ == "__main__":
    unittest.main()
