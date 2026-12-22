"""Live reference index: the token index must answer exactly like the regex scan.

``LiveReferenceIndex.referrers`` is used per piece by the recomposition loop;
the index is an optimisation only. For every probed name the indexed answer
must equal the brute-force boundary-pattern scan, in file order.
"""
import tempfile
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core.archaeology.resolver import LiveReferenceIndex

NAMES = [
    "legacy_database.bin",
    "LEGACY_DATABASE.BIN",
    "legacy_database",
    "database.bin",
    "alpha-beta_1.txt",
    "prefixlegacy_database.bin",
    "legacy_database.bin.bak",
    "my report.txt",
    "caf\u00e9_notes.md",
    "existing_artifact.bin",
    "legacy2.bin",
    "missing_thing.cfg",
    "x" * 300,
]


class TestReferrerIndexEquivalence(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_ref_")
        self.root = Path(self._td.name)
        live = self.root / "live"
        (live / "sub").mkdir(parents=True)
        (live / "use_a.py").write_text(
            "import os\n"
            "P = 'data/legacy_database.bin'\n"
            "Q = 'alpha-beta_1.txt'\n"
            "R = 'prefixlegacy_database.bin'\n"
            "S = 'legacy_database.bin.bak'\n"
            "T = '(my report.txt)'\n"
            "U = 'caf\u00e9_notes.md'\n"
            "V = 'x' + 'legacy2.bin'\n"
            "W = os.path.join('docs', 'x' * 300)\n",
            encoding="utf-8",
        )
        (live / "conf.yaml").write_text(
            "key: settings_legacy.json\npath: legacy_database.bin\n",
            encoding="utf-8",
        )
        (live / "sub" / "notes.md").write_text(
            "mentioned here: legacy2.bin and legacy_database.bin\n", encoding="utf-8"
        )
        (live / "existing_artifact.bin").write_bytes(b"live basename")
        self.idx = LiveReferenceIndex([str(live)])

    def tearDown(self):
        self._td.cleanup()

    def _brute(self, name):
        pat = self.idx._pattern(name.lower())
        return [p for p, t in self.idx.files if pat.search(t)]

    def test_indexed_answer_equals_brute_force_scan(self):
        checked = 0
        for name in NAMES:
            with self.subTest(name=name[:40]):
                expected = self._brute(name) if self.idx.is_discriminating(name) else []
                got = self.idx.referrers(name, limit=1000)
                self.assertEqual(got, expected)
                self.assertEqual(self.idx.refers(name), bool(expected))
                checked += 1
        self.assertEqual(checked, len(NAMES))

    def test_known_referrers_are_found_through_the_index(self):
        got = self.idx.referrers("legacy_database.bin", limit=5)
        self.assertEqual(len(got), 2)
        self.assertEqual(sorted(g.rsplit("/", 1)[-1] for g in got), ["conf.yaml", "use_a.py"])
        self.assertIsNotNone(self.idx._token_index)
        conf = self.idx.referrers("settings_legacy.json", limit=5)
        self.assertTrue(conf[0].endswith("live/conf.yaml"))

    def test_results_are_cached_per_name(self):
        first = self.idx.referrers("legacy2.bin", limit=5)
        index_obj = self.idx._token_index
        second = self.idx.referrers("legacy2.bin", limit=5)
        self.assertEqual(first, second)
        self.assertIs(self.idx._token_index, index_obj)
        self.assertEqual(len(first), 1)
        self.assertTrue(first[0].endswith("live/use_a.py"))


if __name__ == "__main__":
    unittest.main()
