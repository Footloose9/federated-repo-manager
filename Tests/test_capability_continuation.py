from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from Core.content_store import ContentStore
from Core.events import EventBus
from Faculties.anima import create_anima
from Faculties.librarian import create_librarian
from Faculties.ppd import create_ppd
from Faculties.treasury import create_treasury
from system import FabricaUltima


def runtime(store):
    r = FabricaUltima.__new__(FabricaUltima)
    r.bus = EventBus()
    r.content_store = ContentStore(store)
    r.librarian = create_librarian(r.content_store, r.bus)
    r.ppd = create_ppd(r.bus)
    r.treasury = create_treasury(r.bus)
    r.anima = create_anima(r.bus)
    return r


class CapabilityContinuationTests(unittest.TestCase):
    def test_verified_selection_expands_one_dependency_per_cycle(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "src"
            root.mkdir()
            for name, text in {
                "a.py": "import b, c\nraise RuntimeError('must not execute')\n",
                "b.py": "import a, d\n",
                "c.py": "def c(): pass\n",
                "d.py": "def d(): pass\n",
                "unused.py": "not valid Python !\n",
            }.items():
                (root / name).write_text(text, encoding="utf-8")
            store = base / "store"
            r = runtime(store)
            first = r.distill_capability_cohort(
                ["a.py"], source_root=root,
                expansion_candidates=["unused.py", "d.py", "c.py", "b.py"],
                defer_expansion=True,
            )

            def origins(result):
                return [name for group in result["observation"].material["distillation"]["groups"]
                        for name in group["origins"]]

            self.assertEqual(origins(first), ["a.py"])
            with self.assertRaises(ValueError):
                runtime(store).continue_capability_distillation(first["content"])
            # The follow-up must work from the retained importer, not its live path.
            (root / "a.py").unlink()
            r = runtime(store)
            r.resume_session(first["checkpoint"])
            parent = first
            seen = set()
            for _ in range(3):
                child = r.continue_capability_distillation(parent["content"])
                self.assertEqual(len(origins(child)), 1)
                selected, = origins(child)
                self.assertNotIn(selected, seen)
                seen.add(selected)
                self.assertEqual(child["observation"].material["authority_effect"], "NONE")
                r = runtime(store)
                r.resume_session(child["checkpoint"])
                replay = r.continue_capability_distillation(parent["content"])
                self.assertTrue(replay["reused"])
                self.assertEqual(replay["content"], child["content"])
                parent = child
            self.assertEqual(seen, {"b.py", "c.py", "d.py"})
            self.assertIsNone(r.continue_capability_distillation(parent["content"]))
