"""Tests for the vault intake (Core/recomposition/vault_intake.py) — R289.

Synthetic repo/vault only. Pins: deterministic inert-text evidence from notes, digest and
changed-note reporting against the librarian vault rows, status honesty (present / consumed /
current / fresh), and the godmode / trace-gap / engine wiring that makes the intake a real
cycle input rather than a decorative record.
"""
import datetime
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import vault_intake as vi

REPO = Path(__file__).resolve().parents[1]


def _lib_rows(vault: Path, notes: dict):
    rows = []
    for rel, text in sorted(notes.items()):
        rows.append({"path": str(vault / rel), "rel": rel, "kind": "vault", "role": "doc",
                     "size": len(text.encode("utf-8")), "mtime": "2026-01-01T00:00:00+00:00",
                     "sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest()})
    rows.append({"path": "C:/estate/Core/x.py", "rel": "Core/x.py", "kind": "estate", "role": "code",
                 "size": 1, "mtime": "", "sha256": "A" * 64})
    return rows


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vault = self.root / "vault"
        self.engine = self.root / "engine_state"
        (self.vault / "Projects").mkdir(parents=True)
        (self.engine).mkdir()
        self.notes = {
            "Alpha.md": "# Heading\n\n- bullet\n```code```\n" + "short\n" +
                        "The launchpad keeps every subsystem reachable from one root braid.\n",
            "Projects/Beta.md": "token=abc\n"
                               "Beta tracks the mesh heartbeat cadence across the estate weave.\n",
            "Empty.md": "# only a heading\n",
        }
        for rel, text in self.notes.items():
            (self.vault / rel).write_text(text, encoding="utf-8")
        self._write_lib()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_lib(self, notes=None):
        rows = _lib_rows(self.vault, notes if notes is not None else self.notes)
        (self.engine / "estate_librarian.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


class VaultEvidence(Fixture):
    def test_evidence_is_deterministic_inert_text_one_line_per_note(self):
        ev = vi.task_evidence_from_vault(str(self.vault), limit=5)
        self.assertEqual([e["note"] for e in ev], ["Alpha.md", "Projects/Beta.md"])
        for e in ev:
            self.assertEqual(e["source"], "vault_note")
            self.assertEqual(e["contract"], "text")
            self.assertTrue(e["task_id"].startswith("vault-note:"))
            self.assertNotIn("```", e["input"])
            self.assertFalse(e["input"].startswith("#"))
            self.assertLessEqual(len(e["input"]), 120)
            self.assertNotIn("token", e["input"].lower())
        again = vi.task_evidence_from_vault(str(self.vault), limit=5)
        self.assertEqual(ev, again)

    def test_limit_and_missing_vault(self):
        self.assertEqual(len(vi.task_evidence_from_vault(str(self.vault), limit=1)), 1)
        self.assertEqual(vi.task_evidence_from_vault(str(self.root / "nope"), limit=3), [])
        self.assertEqual(vi.task_evidence_from_vault(str(self.vault), limit=0), [])


class Intake(Fixture):
    def test_intake_records_digest_changed_and_selected_evidence(self):
        rep = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=7)
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["consumed"])
        self.assertEqual(rep["notes_markdown"], 3)
        self.assertEqual(rep["changed_count"], 3)
        self.assertEqual(rep["removed_count"], 0)
        self.assertEqual(rep["selected_count"], 2)
        self.assertEqual(rep["cycle"], 7)
        self.assertEqual(len(rep["digest"]), 64)
        on_disk = json.loads((self.engine / vi.INTAKE_NAME).read_text(encoding="utf-8"))
        self.assertEqual(on_disk["schema"], vi.SCHEMA)
        self.assertEqual(on_disk["digest"], rep["digest"])
        self.assertNotIn("measured_utc", json.dumps(on_disk["marks"]))  # digest input is hashes only

    def test_second_intake_is_quiet_then_one_edited_note_is_reported(self):
        a = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=1)
        b = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=2)
        self.assertEqual(b["changed_count"], 0)
        self.assertEqual(b["digest"], a["digest"])
        self.notes["Alpha.md"] = "Alpha now points to the revised authoritative launch sequence.\n"
        (self.vault / "Alpha.md").write_text(self.notes["Alpha.md"], encoding="utf-8")
        self._write_lib()
        c = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=3)
        self.assertEqual(c["changed"], ["Alpha.md"])
        self.assertEqual(c["changed_count"], 1)
        self.assertNotEqual(c["digest"], a["digest"])

    def test_intake_without_vault_rows_fails_loudly_and_writes_nothing(self):
        (self.engine / "estate_librarian.jsonl").write_text(
            json.dumps({"path": "C:/x.py", "kind": "estate"}) + "\n", encoding="utf-8")
        rep = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=1)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["stage"], "index")
        self.assertFalse((self.engine / vi.INTAKE_NAME).exists())

    def test_removed_note_is_counted(self):
        vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=1)
        del self.notes["Empty.md"]
        self._write_lib()
        rep = vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=2)
        self.assertEqual(rep["removed_count"], 1)
        self.assertEqual(rep["notes_markdown"], 2)


class Status(Fixture):
    def test_absent_intake_is_not_present(self):
        st = vi.status(base=self.root)
        self.assertFalse(st["present"])
        self.assertFalse(st["ok"])
        self.assertIn("no vault intake yet", st["note"])

    def test_status_ok_requires_current_consumed_fresh(self):
        vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=4)
        # status() reads base/engine_state; the fixture engine dir is root/engine_state
        st = vi.status(base=self.root)
        self.assertTrue(st["present"] and st["ok"])
        self.assertTrue(st["consumed"] and st["current"] and st["fresh"])
        self.assertEqual(st["notes_markdown"], 3)
        self.assertEqual(st["selected_count"], 2)
        self.assertEqual(st["cycle"], 4)

    def test_status_turns_not_current_when_the_index_moves(self):
        vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=1)
        self.notes["Alpha.md"] = "Alpha changed after the last intake and the index knows it.\n"
        self._write_lib()
        st = vi.status(base=self.root)
        self.assertTrue(st["present"])
        self.assertFalse(st["current"])
        self.assertFalse(st["ok"])

    def test_status_turns_stale_when_the_measurement_ages(self):
        vi.intake(engine_dir=str(self.engine), vault_dir=str(self.vault), cycle=1)
        p = self.engine / vi.INTAKE_NAME
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["measured_epoch"] = datetime.datetime.now(datetime.timezone.utc).timestamp() - vi.FRESH_MAX_AGE_S - 60
        p.write_text(json.dumps(doc), encoding="utf-8")
        st = vi.status(base=self.root)
        self.assertTrue(st["present"])
        self.assertFalse(st["fresh"])
        self.assertFalse(st["ok"])


class Wiring(unittest.TestCase):
    def test_module_contract(self):
        self.assertEqual(vi.ENGINE, "VAULT_INTAKE_R001")
        self.assertEqual(vi.SCHEMA, "fu_vault_intake_v1")
        self.assertEqual(vi.INTAKE_NAME, "knowledge_intake.json")

    def test_godmode_carries_the_vault_content_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("vault_content_consumed", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("vault_content_consumed", godmode.GROUP)

    def test_trace_gap_carries_g12(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G12", rules)
        self.assertEqual(rules["G12"][4], "vault_content_consumed")
        self.assertEqual(rules["G12"][1], "engine_state/knowledge_intake.json")
        self.assertEqual(rules["G12"][2], "engine_state/estate_operating_hud.json")

    def test_engine_cycle_reads_the_vault(self):
        src = (REPO / "Core" / "autonomous_integration.py").read_text(encoding="utf-8")
        self.assertIn("vault_intake.intake(cycle=cycle)", src)
        self.assertIn("vault_intake.task_evidence_from_vault(limit=2)", src)
        hud = (REPO / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def vault_intake_finding", hud)
        self.assertIn("vault_intake_finding(ref_counts)", hud)


if __name__ == "__main__":
    unittest.main()
