"""Adversarial tests for M2-M4: safe reader, config.txt, evidence bundle,
signed receipts, C2SP wire format, and the two-domain pair round."""
import base64
import json
import os
import shutil
import stat
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))

from Core.mutual_witness import (  # noqa: E402
    EvidenceRefused, Signer, LedgerState, build_pair_bundles, c2sp_key_id,
    c2sp_vkey, checkpoint_digest, collect_readonly_evidence, commit_pair_round,
    emit_pair_c2sp, enroll_pair, evidence_bundle_digest, make_c2sp_note,
    make_receipt, pair_round, parse_boot_config, parse_c2sp_checkpoint,
    parse_os_release, safe_read, verify_c2sp_note, verify_evidence_bundle,
    verify_receipt, verify_quorum)
from Core.mutual_witness.c2sp import (  # noqa: E402
    C2SPError, c2sp_checkpoint_body, make_c2sp_cosignature)
from Core.mutual_witness.evidence import SCHEMA as EVIDENCE_SCHEMA  # noqa: E402
from Core.mutual_witness.receipts import (  # noqa: E402
    ReceiptError, collector_implementation_digest)
from Core.mutual_witness.errors import SignatureInvalid, WitnessError  # noqa: E402
from Core.mutual_witness.registry import RegistryInvalid  # noqa: E402

POSIX = (os.name == "posix")


def expect_code(case, code, fn, *args, **kwargs):
    with case.assertRaises(EvidenceRefused) as cm:
        fn(*args, **kwargs)
    case.assertIn(code, str(cm.exception.code))


class OsReleaseParserTests(unittest.TestCase):
    def test_parses_quotes_escapes_duplicates(self):
        text = ('# comment\nID=debian\nNAME="Debian \\"Trixie\\" GNU/Linux"\n'
                'PRETTY_NAME="Debian GNU/Linux 13"\nVERSION_ID=13\n'
                "PRETTY_NAME='Debian 13'\n")
        d = parse_os_release(text, required=("ID", "PRETTY_NAME"))
        self.assertEqual(d["ID"], "debian")
        self.assertEqual(d["NAME"], 'Debian "Trixie" GNU/Linux')
        self.assertEqual(d["PRETTY_NAME"], "Debian 13")
        self.assertEqual(d["VERSION_ID"], "13")

    def test_rejects_shell_injection_shapes(self):
        for bad in ("ID=$(reboot)\n", "ID=`reboot`\n", " ID=x\n",
                    "ID=\"unterminated\n", "1BAD=x\n", "ID=x extra\n",
                    "ID=\"$(reboot)\"\n"):
            with self.assertRaises(EvidenceRefused):
                parse_os_release(bad)

    def test_requires_mandatory_keys(self):
        expect_code(self, "OS_RELEASE_REQUIRED_KEY_MISSING", parse_os_release,
                    "ID=x\n", required=("ID", "PRETTY_NAME"))


@unittest.skipUnless(POSIX, "safe_read requires POSIX")
class SafeReaderTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="mw-m2-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self._mkdir("etc")
        self._mkdir("usr/lib")
        self._write("usr/lib/os-release", b"ID=debian\nPRETTY_NAME=Debian\n")
        os.symlink("/usr/lib/os-release", os.path.join(self.root, "etc/os-release"))
        self._write("etc/ssh/sshd_config", b"PermitRootLogin no\n")

    def _mkdir(self, rel):
        os.makedirs(os.path.join(self.root, rel), exist_ok=True)

    def _write(self, rel, data):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_allowed_symlink_only_exact_pair(self):
        data = safe_read("/etc/os-release", root=self.root, encoding=None)
        self.assertEqual(data, b"ID=debian\nPRETTY_NAME=Debian\n")
        os.symlink("/usr/lib/os-release", os.path.join(self.root, "etc/other"))
        expect_code(self, "SAFE_READ_SYMLINK_REFUSED", safe_read,
                    "/etc/other", root=self.root)
        os.unlink(os.path.join(self.root, "etc/os-release"))
        os.symlink("/etc/ssh/sshd_config",
                   os.path.join(self.root, "etc/os-release"))
        expect_code(self, "SAFE_READ_SYMLINK_TARGET_UNLISTED", safe_read,
                    "/etc/os-release", root=self.root)

    def test_refuses_fifo_and_oversize(self):
        os.mkfifo(os.path.join(self.root, "etc/fifo"))
        expect_code(self, "SAFE_READ_NOT_REGULAR", safe_read,
                    "/etc/fifo", root=self.root)
        with self.assertRaises(EvidenceRefused) as cm:
            safe_read("/etc/ssh/sshd_config", root=self.root, max_bytes=4)
        self.assertEqual(cm.exception.code, "SAFE_READ_TOO_LARGE")

    def test_refuses_missing_and_relative(self):
        expect_code(self, "SAFE_READ_NOT_FOUND", safe_read, "/etc/nope",
                    root=self.root)
        expect_code(self, "SAFE_READ_PATH_NOT_ABSOLUTE", safe_read, "etc/x",
                    root=self.root)
        expect_code(self, "SAFE_READ_ROOT_INVALID", safe_read, "/etc/x",
                    root=os.path.join(self.root, "missing"))

    def test_pinned_tool_hash_and_version(self):
        import hashlib
        path = shutil.which("echo") or "/usr/bin/echo"
        if not os.path.exists(path) or "/proc/self/fd" == "":
            self.skipTest("no /proc")
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        expect_code(self, "TOOL_DIGEST_MISMATCH",
                    __import__("Core.mutual_witness.safeio", fromlist=["x"]).run_pinned_tool,
                    path, "0" * 64, "v", args=("hi",))
        if not os.path.exists("/proc/self/fd"):
            self.skipTest("no procfs")
        out = __import__("Core.mutual_witness.safeio", fromlist=["x"]).run_pinned_tool(
            path, digest, "PINNED", args=("hi",), version_args=("PINNED",))
        self.assertEqual(out["returncode"], 0)
        self.assertEqual(out["stdout"], "hi\n")
        self.assertEqual(out["sha256"], digest)


class BootConfigParserTests(unittest.TestCase):
    def test_model_filters_and_inheritance(self):
        text = ("dtparam=spi=on\n[pi5]\ndtparam=i2c_arm=on\n"
                "[cm1]\ndtparam=legacy=on\n[all]\ndtparam=base=yes\n")
        r5 = parse_boot_config(text, model="pi5")
        self.assertEqual(r5["dtparams"]["i2c_arm"], "on")
        self.assertEqual(r5["dtparams"]["spi"], "on")
        self.assertEqual(r5["dtparams"]["base"], "yes")
        self.assertNotIn("legacy", r5["dtparams"])
        rcm1 = parse_boot_config(text, model="cm1")
        self.assertEqual(rcm1["dtparams"]["legacy"], "on")
        self.assertNotIn("i2c_arm", rcm1["dtparams"])

    def test_same_type_replaces_previous(self):
        text = "[pi5]\ndtparam=a=1\n[pi4]\ndtparam=b=2\n[pi5]\ndtparam=c=3\n"
        r = parse_boot_config(text, model="pi5")
        self.assertEqual(r["dtparams"], {"a": "1", "c": "3"})
        r4 = parse_boot_config(text, model="pi4")
        self.assertEqual(r4["dtparams"], {"b": "2"})

    def test_none_blocks_until_all(self):
        text = "[none]\ndtparam=off=1\n[pi5]\ndtparam=alsooff=1\n"
        r = parse_boot_config(text, model="pi5")
        self.assertEqual(r["dtparams"], {})
        r2 = parse_boot_config(text + "[all]\ndtparam=on=1\n", model="pi5")
        self.assertEqual(r2["dtparams"], {"on": "1"})

    def test_context_filters(self):
        text = ("[0x12345678]\ndtparam=serial=yes\n"
                "[EDID=deadbeef]\ndtparam=edid=yes\n"
                "[gpio4=1]\ndtparam=gpio=yes\n"
                "[tryboot]\ndtparam=try=yes\n"
                "[boot_arg1=7]\ndtparam=boot=yes\n")
        r = parse_boot_config(text, model="pi5", serial=0x12345678,
                              edid="deadbeef", gpio={4: 1}, tryboot=True,
                              bootvars={"boot_arg1": 7})
        for k in ("serial", "edid", "gpio", "try", "boot"):
            self.assertEqual(r["dtparams"][k], "yes")
        r2 = parse_boot_config(text, model="pi5", serial=0x1,
                               edid="other", gpio={"4": 0}, tryboot=False,
                               bootvars={"boot_arg1": 6})
        self.assertEqual(r2["dtparams"], {})

    def test_unresolved_filter_refused(self):
        expect_code(self, "BOOT_CONFIG_FILTER_UNRESOLVED", parse_boot_config,
                    "[gpio4=1]\ndtparam=x=1\n", model="pi5")
        expect_code(self, "BOOT_CONFIG_FILTER_UNRESOLVED", parse_boot_config,
                    "[pi5]\ndtparam=x=1\n", model=None)
        expect_code(self, "BOOT_CONFIG_UNKNOWN_FILTER", parse_boot_config,
                    "[magic]\n")

    def test_quoted_comma_params_and_overlay(self):
        text = ("dtparam=audio=on,spi=on\n"
                'dtoverlay=tpm-slb9670,param="a,b",flag\n')
        r = parse_boot_config(text, model="pi5")
        self.assertEqual(r["dtparams"], {"audio": "on", "spi": "on"})
        self.assertEqual(r["dtoverlays"][0]["name"], "tpm-slb9670")
        self.assertEqual(r["dtoverlays"][0]["params"],
                         {"param": "a,b", "flag": True})

    def test_include_cycle_depth_and_containment(self):
        root = "/boot/firmware/config.txt"
        files = {"/boot/firmware/config.txt": "include extra.txt\n",
                 "/boot/firmware/extra.txt": "dtparam=a=1\n"}
        r = parse_boot_config(files[root], path=root, files=files)
        self.assertEqual(r["dtparams"], {"a": "1"})
        self.assertEqual(r["includes"][0]["path"], "/boot/firmware/extra.txt")
        cyc = {root: "include b.txt\n",
               "/boot/firmware/b.txt": "include config.txt\n"}
        expect_code(self, "BOOT_CONFIG_INCLUDE_CYCLE", parse_boot_config,
                    cyc[root], path=root, files=cyc)
        deep = {root: "include a.txt\n", "/boot/firmware/a.txt":
                "include b.txt\n", "/boot/firmware/b.txt": "dtparam=x=1\n"}
        expect_code(self, "BOOT_CONFIG_INCLUDE_DEPTH", parse_boot_config,
                    deep[root], path=root, files=deep, max_include_depth=1)
        outside = {root: "include ../../etc/evil.txt\n"}
        expect_code(self, "BOOT_CONFIG_INCLUDE_OUTSIDE_BASE",
                    parse_boot_config, outside[root], path=root,
                    files=outside)

    def test_inactive_include_is_not_read(self):
        root = "/boot/firmware/config.txt"
        text = "[pi4]\ninclude missing.txt\n[pi5]\ndtparam=a=1\n"
        r = parse_boot_config(text, path=root, files={root: text},
                              model="pi5")
        self.assertEqual(r["dtparams"], {"a": "1"})
        self.assertEqual(r["includes"], [])

    def test_syntax_errors_are_typed(self):
        for bad in ("dtparam=a=1,\n", 'dtparam=a="unterminated\n',
                    "[pi5\n", "[a][b]\n", "dtoverlay=bad!name\n"):
            with self.assertRaises(EvidenceRefused):
                parse_boot_config(bad, model="pi5")


def _fixture_root():
    root = tempfile.mkdtemp(prefix="mw-ev-")
    for d in ("etc", "usr/lib", "boot/firmware", "etc/ssh"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    with open(os.path.join(root, "usr/lib/os-release"), "w") as fh:
        fh.write('ID=debian\nNAME="Debian GNU/Linux"\n'
                 "PRETTY_NAME=\"Debian GNU/Linux 13 (trixie)\"\nVERSION_ID=13\n")
    os.symlink("/usr/lib/os-release", os.path.join(root, "etc/os-release"))
    with open(os.path.join(root, "boot/firmware/config.txt"), "w") as fh:
        fh.write("[pi5]\ndtparam=spi=on\ninclude overlay.txt\n")
    with open(os.path.join(root, "boot/firmware/overlay.txt"), "w") as fh:
        fh.write("dtoverlay=tpm-slb9670\n")
    with open(os.path.join(root, "etc/ssh/sshd_config"), "w") as fh:
        fh.write("PermitRootLogin no\nPasswordAuthentication no\n")
    return root


@unittest.skipUnless(POSIX, "evidence collector requires POSIX safe_read")
class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = _fixture_root()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.bundle = collect_readonly_evidence(
            root=self.root, service_config_paths=("/etc/ssh/sshd_config",),
            boot_context={"model": "pi5"})
        self.signer = Signer.generate()

    def test_bundle_verifies_and_has_per_source_digests(self):
        res = verify_evidence_bundle(self.bundle)
        self.assertTrue(res["ok"])
        self.assertEqual(res["schema"], EVIDENCE_SCHEMA)
        kinds = sorted(s["kind"] for s in self.bundle["sources"])
        self.assertEqual(kinds, ["boot-config", "boot-config-include",
                                 "os-release", "service-config"])
        for s in self.bundle["sources"]:
            self.assertEqual(len(s["sha256"]), 64)
        self.assertEqual(self.bundle["boot"]["dtparams"]["spi"], "on")
        self.assertIn("tpm-slb9670",
                      [o["name"] for o in self.bundle["boot"]["dtoverlays"]])

    def test_tampering_evidence_is_rejected(self):
        b = json.loads(json.dumps(self.bundle))
        b["sources"][0]["text"] = b["sources"][0]["text"].replace("13", "14")
        b["bundle_sha256"] = evidence_bundle_digest(b)
        with self.assertRaises(EvidenceRefused):
            verify_evidence_bundle(b)

    def test_missing_mandatory_input_refused(self):
        os.unlink(os.path.join(self.root, "boot/firmware/config.txt"))
        with self.assertRaises(EvidenceRefused):
            collect_readonly_evidence(root=self.root,
                                      boot_context={"model": "pi5"})

    def test_private_key_material_refused(self):
        path = os.path.join(self.root, "etc/ssh/bad_config")
        with open(path, "w") as fh:
            fh.write("-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n")
        with self.assertRaises(EvidenceRefused) as cm:
            collect_readonly_evidence(
                root=self.root, service_config_paths=("/etc/ssh/bad_config",),
                boot_context={"model": "pi5"})
        self.assertEqual(cm.exception.code, "EVIDENCE_PRIVATE_KEY_MATERIAL")

    def test_receipt_roundtrip_and_domain_separation(self):
        receipt = make_receipt(self.bundle, self.signer, run_id="run-001",
                               issued_at="2026-12-24T07:00:00Z")
        res = verify_receipt(receipt, self.bundle, run_id="run-001")
        self.assertTrue(res["ok"])
        self.assertEqual(res["collector_digest"],
                         collector_implementation_digest())
        self.assertEqual(receipt["core_material_digest"],
                         self.bundle["bundle_sha256"])
        blob = json.dumps(receipt)
        self.assertNotIn("PRIVATE KEY", blob)
        self.assertNotIn("private", blob.lower())
        # signed under the wrong domain must not verify
        unsigned = {k: v for k, v in receipt.items() if k != "sig"}
        receipt["sig"] = self.signer.sign_object("checkpoint", unsigned)
        with self.assertRaises(SignatureInvalid):
            verify_receipt(receipt, self.bundle)

    def test_milestone_receipt_binds_artifacts(self):
        from Core.mutual_witness import make_milestone_receipt, verify_milestone_receipt
        root = tempfile.mkdtemp(prefix="mw-ms-")
        self.addCleanup(shutil.rmtree, root, True)
        path = os.path.join(root, "artifact.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("milestone evidence\n")
        receipt = make_milestone_receipt(
            "M2", ["artifact.txt"], self.signer, issued_at="2026-12-24T07:00:00Z",
            note="synthetic", repo_root=root)
        res = verify_milestone_receipt(receipt, repo_root=root,
                                       public_key=self.signer)
        self.assertTrue(res["ok"])
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("tampered\n")
        with self.assertRaises(ReceiptError):
            verify_milestone_receipt(receipt, repo_root=root)

    def test_receipt_rejects_changed_bundle_run_and_collector(self):
        receipt = make_receipt(self.bundle, self.signer, run_id="run-001",
                               issued_at="2026-12-24T07:00:00Z")
        other = json.loads(json.dumps(self.bundle))
        other["sources"][1]["text"] += "\n"
        other["bundle_sha256"] = evidence_bundle_digest(other)
        with self.assertRaises(WitnessError):
            verify_receipt(receipt, other)
        with self.assertRaises(ReceiptError):
            verify_receipt(receipt, self.bundle, run_id="run-002")
        with self.assertRaises(ReceiptError):
            verify_receipt(receipt, self.bundle, collector_digest="0" * 64)
        with self.assertRaises(ReceiptError):
            verify_receipt(receipt, self.bundle,
                           public_key=Signer.generate())


class C2SPAndPairTests(unittest.TestCase):
    def setUp(self):
        self.root_signer = Signer.generate()
        self.pi_signer = Signer.generate()
        self.laptop_signer = Signer.generate()

    def _enroll(self, laptop_root="software", lap_ev=None):
        return enroll_pair(
            self.root_signer, self.pi_signer, self.laptop_signer,
            pi_evidence_digest="a" * 64,
            laptop_evidence_digest=lap_ev, laptop_root_type=laptop_root)

    def test_c2sp_checkpoint_and_note_roundtrip(self):
        body = c2sp_checkpoint_body("example.com/log", 42, b"\x11" * 32)
        parsed = parse_c2sp_checkpoint(body)
        self.assertEqual(parsed["size"], 42)
        self.assertEqual(parsed["tree_hash"], b"\x11" * 32)
        self.assertEqual(body.split(b"\n")[1], b"42")
        ts = 1700000000
        note = make_c2sp_note(body, self.pi_signer, "pi5.root-m001.invalid", ts)
        # independent structure check of the 0x04 signature payload
        sig_line = note.splitlines()[-1]
        self.assertTrue(sig_line.startswith("\u2014 pi5.root-m001.invalid "))
        payload = base64.b64decode(sig_line.split(" ")[2])
        self.assertEqual(len(payload), 4 + 8 + 64)
        self.assertEqual(payload[:4], c2sp_key_id(
            "pi5.root-m001.invalid", self.pi_signer.pub_raw))
        self.assertEqual(struct.unpack(">Q", payload[4:12])[0], ts)
        res = verify_c2sp_note(note, name="pi5.root-m001.invalid",
                               pub_raw=self.pi_signer.pub_raw,
                               expected_origin="example.com/log",
                               expected_size=42,
                               expected_hash=b"\x11" * 32)
        self.assertEqual(res["timestamp"], ts)
        self.assertEqual(res["size"], 42)

    def test_c2sp_rejects_tamper_and_wrong_key(self):
        body = c2sp_checkpoint_body("example.com/log", 7, b"\x22" * 32)
        note = make_c2sp_note(body, self.pi_signer, "pi5.root-m001.invalid", 5)
        with self.assertRaises(SignatureInvalid):
            verify_c2sp_note(note.replace("example.com/log", "evil.com/log", 1),
                             name="pi5.root-m001.invalid",
                             pub_raw=self.pi_signer.pub_raw)
        with self.assertRaises(SignatureInvalid):
            verify_c2sp_note(note, name="pi5.root-m001.invalid",
                             pub_raw=self.laptop_signer.pub_raw)
        with self.assertRaises(C2SPError):
            verify_c2sp_note(note, name="pi5.root-m001.invalid",
                             pub_raw=self.pi_signer.pub_raw,
                             expected_size=8)

    def test_c2sp_vkey_shape(self):
        vk = c2sp_vkey("pi5.root-m001.invalid", self.pi_signer.pub_raw)
        name, kid, pub = vk.split("+", 2)
        self.assertEqual(name, "pi5.root-m001.invalid")
        self.assertEqual(len(kid), 8)
        raw = base64.b64decode(pub)
        self.assertEqual(raw[0], 0x04)
        self.assertEqual(raw[1:], self.pi_signer.pub_raw)

    def test_pair_enrollment_policy(self):
        reg, parsed = self._enroll()
        self.assertEqual(parsed.policy.threshold, 2)
        self.assertEqual(parsed.policy.min_hardware_domains, 1)
        self.assertEqual(parsed.domains(), ["laptop-host", "pi5-tpm"])
        with self.assertRaises(RegistryInvalid):
            self._enroll(laptop_root="hardware", lap_ev=None)

    def test_pair_round_mutual_cosign_and_rollback(self):
        reg, parsed = self._enroll()
        challenge = "ab" * 16
        state = LedgerState()
        built = build_pair_bundles(parsed, self.pi_signer, self.laptop_signer,
                                   state, challenge, {"pi": 1}, {"lap": 1},
                                   "2026-12-24T07:00:00Z")
        rv = commit_pair_round(parsed, challenge, built["bundles"], [state])
        self.assertTrue(rv.approved)
        self.assertEqual(set(rv.domains), {"laptop-host", "pi5-tpm"})
        self.assertEqual(rv.hardware_domains, ("pi5-tpm",))
        self.assertEqual(state.head("pi5").seq, 1)
        self.assertEqual(state.head("laptop").seq, 1)
        # replaying the same round is refused (rollback/replay)
        from Core.mutual_witness.errors import RollbackError
        with self.assertRaises(RollbackError):
            verify_quorum(parsed, challenge, built["bundles"], state=state)

    def test_pair_round_c2sp_notes_verify(self):
        reg, parsed = self._enroll()
        state = LedgerState()
        challenge = "cd" * 16
        out = pair_round(parsed, self.pi_signer, self.laptop_signer, state,
                         challenge, {"pi": 2}, {"lap": 2},
                         "2026-12-24T07:00:00Z")
        notes = emit_pair_c2sp(out["bundles"], self.pi_signer,
                               self.laptop_signer, timestamp=1766560000)
        self.assertEqual(set(notes), {"pi5", "laptop"})
        # pi5 checkpoint is cosigned in C2SP form by the laptop (and vice versa)
        res_pi = verify_c2sp_note(
            notes["pi5"], name="laptop.root-m001.invalid",
            pub_raw=self.laptop_signer.pub_raw, expected_origin="pi5",
            expected_size=1)
        res_lap = verify_c2sp_note(
            notes["laptop"], name="pi5.root-m001.invalid",
            pub_raw=self.pi_signer.pub_raw, expected_origin="laptop",
            expected_size=1)
        self.assertEqual(res_pi["size"], res_lap["size"])
        for note in notes.values():
            payload = base64.b64decode(note.splitlines()[-1].split(" ")[2])
            self.assertEqual(len(payload), 76)
        # checkpoint body hash equals the exact M1 checkpoint digest
        body = parse_c2sp_checkpoint(notes["pi5"].split("\n\n")[0] + "\n")
        self.assertEqual(body["tree_hash"].hex(),
                         checkpoint_digest(out["bundles"][0]["checkpoint"]))


if __name__ == "__main__":
    unittest.main()
