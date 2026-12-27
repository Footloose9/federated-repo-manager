"""Custodian tests: policy validation, purge ageing, relocate/archive with
junction verification, idempotency, and refusal to claim a partial move."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import _test_state  # noqa: F401  (isolates engine state base)

from Core import custodian as C


def _write(p: Path, text: str, age_hours: float = 0) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    if age_hours:
        t = time.time() - age_hours * 3600
        os.utime(p, (t, t))


class TestPolicyValidation(unittest.TestCase):
    def _policy(self, **rule):
        base = {"id": "r1", "action": "purge", "path": "X:/x",
                "max_age_hours": 1, "why": "because"}
        base.update(rule)
        return {"rules": [base]}

    def test_valid_policy_passes(self):
        C.validate_policy(self._policy())

    def test_missing_why_is_rejected(self):
        with self.assertRaises(C.PolicyError):
            C.validate_policy(self._policy(why="  "))

    def test_unknown_action_is_rejected(self):
        with self.assertRaises(C.PolicyError):
            C.validate_policy(self._policy(action="delete-forever"))

    def test_relocate_requires_destination(self):
        p = self._policy(action="relocate")
        p["rules"][0].pop("max_age_hours", None)
        with self.assertRaises(C.PolicyError):
            C.validate_policy(p)

    def test_purge_requires_age(self):
        p = self._policy()
        p["rules"][0].pop("max_age_hours")
        with self.assertRaises(C.PolicyError):
            C.validate_policy(p)

    def test_duplicate_ids_rejected(self):
        p = self._policy()
        p["rules"].append(dict(p["rules"][0]))
        with self.assertRaises(C.PolicyError):
            C.validate_policy(p)


class _TmpCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="custodian_test_")
        root = Path(self._td.name)
        self.state = root / "state"
        self.state.mkdir()
        self._patches = [
            mock.patch.object(C, "STATE_DIR", self.state),
            mock.patch.object(C, "RECEIPTS", self.state / "receipts.jsonl"),
            mock.patch.object(C, "STATUS", self.state / "status.json"),
            mock.patch.dict(os.environ, {"CUSTODIAN_ALLOW_DESTRUCTIVE": "1",
                                        "GOD_MODE_STATE_DB": str(root / "god_mode_state.db")}),
            mock.patch("Core.effect_guard.require_witness", return_value={"ok": True}),
        ]
        for p in self._patches:
            p.start()
        self.root = root

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._td.cleanup()


class TestPurge(_TmpCase):
    def test_purge_is_blocked_and_preserves_files(self):
        d = self.root / "cache"
        _write(d / "old.txt", "old", age_hours=48)
        _write(d / "new.txt", "new", age_hours=0)
        policy = {"reserve_gb": 0, "rules": [{
            "id": "p", "action": "purge", "path": str(d),
            "max_age_hours": 24, "why": "cache"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "blocked_purge_disabled")
        self.assertFalse(rec["verified"])
        self.assertTrue((d / "old.txt").exists())
        self.assertTrue((d / "new.txt").exists())
        lines = C.RECEIPTS.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(C.STATUS.exists())


class TestRelocate(_TmpCase):
    def _setup(self):
        src = self.root / "cold_src"
        dst = self.root / "archive" / "cold_dst"
        _write(src / "a.txt", "alpha")
        _write(src / "sub" / "b.bin", "b" * 4096)
        policy = {"reserve_gb": 0, "rules": [{
            "id": "m", "action": "relocate", "path": str(src),
            "to": str(dst), "why": "cold"}]}
        return src, dst, policy

    def test_relocate_moves_junctions_and_is_idempotent(self):
        src, dst, policy = self._setup()
        before = C.inspect_rule(policy["rules"][0])
        self.assertEqual(before["state"], "pending")
        self.assertEqual(before["files"], 2)
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "relocated", rec)
        self.assertTrue(rec["verified"])
        self.assertTrue(rec["content_verified"])
        self.assertEqual((dst / "a.txt").read_text(encoding="utf-8"), "alpha")
        self.assertEqual((dst / "sub" / "b.bin").stat().st_size, 4096)
        self.assertTrue(os.path.isjunction(src))
        self.assertTrue(C._same_path(os.readlink(src), str(dst)))
        # the junction still resolves the original paths
        self.assertEqual((src / "a.txt").read_text(encoding="utf-8"), "alpha")
        # the source copy is preserved in quarantine, not deleted
        q = Path(rec["quarantine_path"])
        self.assertEqual((q / "a.txt").read_text(encoding="utf-8"), "alpha")
        self.assertEqual((q / "sub" / "b.bin").stat().st_size, 4096)
        self.assertTrue(Path(rec["manifest_path"]).exists())
        self.assertEqual(rec["manifest_files"], 2)
        # second run is a no-op
        rec2 = C.run_apply(policy)[0]
        self.assertEqual(rec2["result"], "skipped")
        self.assertEqual(rec2["state_before"], "satisfied")

    def test_fast_inspect_and_blocked_apply_never_measure(self):
        src, dst, policy = self._setup()
        with mock.patch.object(C, "measure",
                               side_effect=AssertionError("must not measure")):
            row = C.inspect_rule(policy["rules"][0], measure_files=False)
            self.assertEqual(row["state"], "pending")
            self.assertEqual(row["bytes"], 0)
            self.assertEqual(row["files"], 0)
            self.assertIn("not measured", row["detail"])
            rec = C.apply_rule(policy["rules"][0], policy, dry_run=True)
            self.assertEqual(rec["result"], "dry_run")
        with mock.patch.dict(os.environ,
                             {"CUSTODIAN_ALLOW_DESTRUCTIVE": "0"}), \
                mock.patch.object(C, "measure",
                                  side_effect=AssertionError("must not measure")):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "blocked_destructive_disabled")
        self.assertFalse(os.path.isjunction(src))

    def test_relocate_never_unlinks_source(self):
        src, dst, policy = self._setup()
        with mock.patch("os.unlink", side_effect=AssertionError("unlink forbidden")), \
                mock.patch("os.rmdir", side_effect=AssertionError("rmdir forbidden")):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "relocated", rec)
        self.assertTrue((Path(rec["quarantine_path"]) / "a.txt").exists())

    def test_archive_leaves_no_junction(self):
        src, dst, policy = self._setup()
        policy["rules"][0]["action"] = "archive"
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "archived", rec)
        self.assertTrue(rec["content_verified"])
        self.assertFalse(src.exists())
        self.assertFalse(os.path.isjunction(src))
        self.assertTrue((dst / "a.txt").exists())
        q = Path(rec["quarantine_path"])
        self.assertEqual((q / "a.txt").read_text(encoding="utf-8"), "alpha")

    def test_insufficient_space_blocks_move(self):
        src, dst, policy = self._setup()
        with mock.patch.object(C, "free_bytes", return_value=10):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "blocked_insufficient_space")
        self.assertTrue((src / "a.txt").exists())
        self.assertFalse(os.path.isjunction(src))
        self.assertFalse(dst.exists())

    def test_partial_copy_never_gets_a_junction(self):
        src, dst, policy = self._setup()
        # simulate a robocopy that reports success but copies nothing
        with mock.patch.object(C, "_robocopy_copy", return_value=(1, "")):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "copy_incomplete")
        self.assertFalse(rec["verified"])
        self.assertFalse(os.path.isjunction(src))
        self.assertTrue((src / "a.txt").exists())

    def test_hash_mismatch_blocks_quarantine_and_junction(self):
        src, dst, policy = self._setup()

        class FakeCopy:
            @staticmethod
            def _copy_only_one(s, d):
                Path(d, "sub").mkdir(parents=True, exist_ok=True)
                Path(d, "a.txt").write_text("ALPHA-TAMPERED", encoding="utf-8")
                text = (
                    "               Total    Copied   Skipped  Mismatch    FAILED    Extras\n"
                    "    Dirs :          2         2         0         0         0         0\n"
                    "   Files :         2         1         0         0         0         0\n"
                    "   Bytes :      4101      4101         0         0         0         0\n"
                )
                return 1, text

        with mock.patch.object(C, "_robocopy_copy", side_effect=FakeCopy._copy_only_one):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "verification_failed", rec)
        self.assertFalse(rec["verified"])
        self.assertFalse(os.path.isjunction(src))
        self.assertEqual((src / "a.txt").read_text(encoding="utf-8"), "alpha")
        self.assertFalse((C.STATE_DIR / "quarantine").exists())

    def test_junction_failure_rolls_source_back(self):
        src, dst, policy = self._setup()
        with mock.patch.object(C, "_make_junction", return_value=False):
            rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "junction_failed_source_restored", rec)
        self.assertTrue((src / "a.txt").exists())
        self.assertFalse(os.path.isjunction(src))
        qdir = C.STATE_DIR / "quarantine"
        self.assertFalse(qdir.exists() and any(qdir.iterdir()))

    def test_make_junction_accepts_forward_slash_paths(self):
        # mklink treats "/" in a path as a switch, so _make_junction must
        # hand cmd native backslash paths.
        target = self.root / "target_dir"
        target.mkdir()
        (target / "a.txt").write_text("alpha", encoding="utf-8")
        link = str(self.root / "link_dir").replace("\\", "/")
        self.assertTrue(C._make_junction(link, str(target).replace("\\", "/")))
        self.assertTrue(os.path.isjunction(link))
        self.assertEqual((Path(link) / "a.txt").read_text(encoding="utf-8"), "alpha")

    def test_existing_junction_to_other_target_is_error(self):
        src, dst, policy = self._setup()
        other = self.root / "somewhere_else"
        other.mkdir()
        os.rename(src, other / "moved")
        C._make_junction(str(src), str(other))
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "error")
        self.assertEqual(rec["state_before"], "error")

    def test_missing_source_and_destination_is_not_actioned(self):
        policy = {"reserve_gb": 0, "rules": [{
            "id": "m", "action": "relocate",
            "path": str(self.root / "nope"),
            "to": str(self.root / "nowhere"), "why": "gone"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "skipped")
        self.assertEqual(rec["state_before"], "missing")

    def test_source_gone_destination_present_still_needs_junction(self):
        src, dst, policy = self._setup()
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["state_before"], "pending")
        self.assertEqual(rec["result"], "relocated", rec)
        self.assertTrue(rec["verified"])
        self.assertFalse(rec["content_verified"])
        self.assertTrue(os.path.isjunction(src))

    def test_robocopy_summary_parses_ints_and_detects_failures(self):
        text = (
            "               Total    Copied   Skipped  Mismatch    FAILED    Extras\n"
            "    Dirs :          2         2         0         0         0         0\n"
            "   Files :         10         9         1         0         0         0\n"
            "   Bytes :       4096      4096         0         0         0         0\n"
        )
        s = C._robocopy_summary(text)
        self.assertEqual(s["files"]["total"], 10)
        self.assertEqual(s["files"]["skipped"], 1)
        self.assertEqual(s["bytes"]["failed"], 0)
        bad = text.replace("    FAILED", "    FAILED").replace(
            "   Files :         10         9         1         0         0         0",
            "   Files :         10         9         1         0         1         0")
        self.assertEqual(C._robocopy_summary(bad)["files"]["failed"], 1)
        self.assertIsNone(C._robocopy_summary("ERROR 5 (0x00000005)"))

    def test_quarantine_preserves_tree(self):
        src = self.root / "stuck"
        _write(src / "ghost.txt", "keepme")
        moved = C._quarantine_tree(str(src))
        self.assertIsNotNone(moved)
        self.assertFalse(src.exists())
        self.assertEqual((Path(moved) / "ghost.txt").read_text(encoding="utf-8"), "keepme")
        self.assertTrue(Path(moved).is_relative_to(C.STATE_DIR / "quarantine"))

    def test_keep_rules_are_never_actioned(self):
        d = self.root / "keepme"
        _write(d / "x.txt", "keep")
        policy = {"reserve_gb": 0, "rules": [{
            "id": "k", "action": "keep", "path": str(d), "why": "live"}]}
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "skipped")
        self.assertEqual(rec["state_before"], "excluded")
        self.assertTrue((d / "x.txt").exists())

    def test_dry_run_changes_nothing(self):
        src, dst, policy = self._setup()
        rec = C.run_apply(policy, dry_run=True)[0]
        self.assertEqual(rec["result"], "dry_run")
        self.assertTrue((src / "a.txt").exists())
        self.assertFalse(dst.exists())

    def test_hold_blocks_apply_without_touching_files(self):
        src, dst, policy = self._setup()
        (self.state / "HOLD").write_text("owner pause", encoding="utf-8")
        rec = C.run_apply(policy)[0]
        self.assertEqual(rec["result"], "held")
        self.assertEqual(rec["state_before"], "held")
        self.assertTrue((src / "a.txt").exists())
        self.assertFalse(dst.exists())
        self.assertFalse(C.RECEIPTS.exists())
        # direct apply_rule is held too
        rec2 = C.apply_rule(policy["rules"][0], policy)
        self.assertEqual(rec2["result"], "held")

    def test_destructive_actions_blocked_without_override(self):
        src, dst, policy = self._setup()
        with mock.patch.dict(os.environ, {"CUSTODIAN_ALLOW_DESTRUCTIVE": "0"}):
            rec = C.run_apply(policy)[0]
            self.assertEqual(rec["result"], "blocked_destructive_disabled")
            self.assertTrue((src / "a.txt").exists())
            self.assertFalse(dst.exists())
            self.assertEqual(
                json.loads(C.RECEIPTS.read_text(encoding="utf-8").splitlines()[-1])["result"],
                "blocked_destructive_disabled",
            )
            cache = self.root / "cache"
            _write(cache / "old.txt", "old", age_hours=48)
            pp = {"reserve_gb": 0, "rules": [{
                "id": "p", "action": "purge", "path": str(cache),
                "max_age_hours": 24, "why": "cache"}]}
            recp = C.apply_rule(pp["rules"][0], pp)
            self.assertEqual(recp["result"], "blocked_destructive_disabled")
            self.assertTrue((cache / "old.txt").exists())


class TestRepositoryPolicy(unittest.TestCase):
    def test_shipped_policy_is_valid(self):
        pol = C.load_policy()
        ids = [r["id"] for r in pol["rules"]]
        self.assertIn("relocate-documents-chatgpt", ids)
        self.assertGreaterEqual(len(ids), 10)

    def test_no_rule_targets_windows_or_repo(self):
        pol = C.load_policy()
        for r in pol["rules"]:
            if r["action"] == "keep":
                continue
            low = r["path"].lower()
            if low.startswith("c:/windows"):
                # only the OS temp dir may be purged; nothing else under C:\Windows
                self.assertEqual(r["action"], "purge", r["id"])
                self.assertEqual(low, "c:/windows/temp", r["id"])
            self.assertNotIn("fabricaultima", low)
            if r["action"] in ("relocate", "archive"):
                self.assertFalse(r["to"].upper().startswith("C:"), r["id"])


if __name__ == "__main__":
    unittest.main()
