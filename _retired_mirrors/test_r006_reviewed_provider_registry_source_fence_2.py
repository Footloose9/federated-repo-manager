"""R006 reuses existing Root source_refs to fence reviewed policy revocation.

Explicitly refuses before claim and after reservation; old R005 preflight
semantics remain unchanged. All test registries and Stores are disposable.
"""
from __future__ import annotations
from contextlib import closing
import hashlib,json
from pathlib import Path
import shutil,sqlite3,sys,tempfile,unittest
from unittest.mock import patch

QB=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(QB/"src"))
from root_facing_consumer_adapter import RootFacingConsumer
from root_local_runtime import RootLocalRuntimeError
import root_local_provider_receipt_policy_r005 as policy

RECEIPT="R004_FRESH_QA"
TARGET="root-cycle/provider-evidence/R004_FRESH_QA.json"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

class ReviewedRegistrySourceFenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="root-r006-fence-")
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)
        self.state=self.path/"state"
        self.consumer=RootFacingConsumer(self.state)
        self.token=self.consumer.handle({"method":"initialize","params":{}})["session_token"]
        self.registry=self.path/"registry.json"
        self.source=self.path/"R004_FRESH_MODEL_BOUND_SOURCE.json"
        self.cold=self.path/"R004_INDEPENDENT_COLD_SOURCE_EFFECT_AND_NEGATIVE_VERIFICATION.json"
        original=json.loads(policy.REGISTRY.read_bytes())
        self.review=original["receipts"][RECEIPT]
        self.original_sha=sha(policy.REGISTRY)
        for orig,dest in [
            (policy.REGISTRY,self.registry),
            (policy.WORK/self.review["folder"]/self.review["source_name"],self.source),
            (policy.WORK/self.review["folder"]/self.review["cold_name"],self.cold)
        ]:
            shutil.copyfile(orig,dest)
        self.assertEqual(sha(self.registry),self.original_sha)
        self.assertEqual(sha(self.source),self.review["source_sha256"])
        self.assertEqual(sha(self.cold),self.review["cold_sha256"])

    def lookup(self, folder, name):
        if name==self.review["source_name"]:return self.source
        if name==self.review["cold_name"]:return self.cold
        raise AssertionError("unreviewed source path")

    def submit(self):
        with patch.object(policy,"REGISTRY",self.registry):
            with patch.object(policy,"_source_path",side_effect=self.lookup):
                return self.consumer.handle({
                    "method":"root_local_objective_submit",
                    "params":{
                        "session_token":self.token,
                        "objective":"ROOT_NUCLEUS:R006 qualify registry source fence",
                        "relative_path":TARGET,
                        "reviewed_local_model_receipt_id":RECEIPT,
                        "expected_registry_sha256":self.original_sha,
                    },
                })

    def revoke(self):
        obj=json.loads(self.registry.read_bytes())
        obj["receipts"].pop(RECEIPT)
        obj["status"]="OWNER_LOCAL_REVIEWED_RECEIPT_REVOKED"
        self.registry.write_bytes((json.dumps(obj,sort_keys=True,indent=2)+"\n").encode("utf-8"))
        self.assertNotEqual(sha(self.registry),self.original_sha)
        self.assertEqual(sha(self.source),self.review["source_sha256"])

    def counters(self):
        with closing(sqlite3.connect(self.consumer.runtime.db)) as db:
            return {
                "claims":db.execute("SELECT count(*) FROM root_owner_claims").fetchone()[0],
                "completed":db.execute("SELECT count(*) FROM work WHERE status='COMPLETE'").fetchone()[0],
                "pending":db.execute("SELECT count(*) FROM work WHERE status='PENDING'").fetchone()[0],
                "receipts":db.execute("SELECT count(*) FROM receipts").fetchone()[0],
                "learning":db.execute("SELECT count(*) FROM learning").fetchone()[0],
            }

    def effect(self):
        return self.state/"effect-workspace"/TARGET

    def test_01_two_registered_source_refs_are_durable(self):
        task=self.submit()
        with closing(sqlite3.connect(self.consumer.runtime.db)) as db:
            row=db.execute("SELECT intent_json FROM work WHERE task_id=?",
                           (task["task_id"],)).fetchone()
        self.assertIsNotNone(row)
        plan=json.loads(row[0])
        refs=plan["source_refs"]
        self.assertEqual(len(refs),2)
        self.assertEqual(refs[0]["source_path"],str(self.source.resolve()))
        self.assertEqual(refs[0]["sha256"],self.review["source_sha256"])
        self.assertEqual(refs[1]["source_path"],str(self.registry.resolve()))
        self.assertEqual(refs[1]["sha256"],self.original_sha)
        self.assertEqual(self.counters()["pending"],1)

    def test_02_revoke_before_claim_refuses_without_effect_or_learning(self):
        self.submit()
        self.revoke()
        with self.assertRaisesRegex(Exception,"SOURCE_BINDING_CHANGED"):
            self.consumer.handle({"method":"root_local_select_execute",
                                  "params":{"session_token":self.token}})
        self.assertFalse(self.effect().exists())
        self.assertEqual(self.counters(),
                         {"claims":0,"completed":0,"pending":1,"receipts":0,"learning":0})

    def test_03_revoke_after_reservation_refuses_without_effect_or_learning(self):
        self.submit()
        claim=self.consumer.runtime.claim_next(
            worker_label=self.consumer.worker_label,
            session_label=self.consumer.session_label)
        self.assertEqual(claim["status"],"RESERVED")
        self.revoke()
        with self.assertRaisesRegex(Exception,"SOURCE_BINDING_CHANGED"):
            self.consumer.runtime.execute_claim(claim,self.consumer.effect_workspace)
        self.assertFalse(self.effect().exists())
        self.assertEqual(self.counters(),
                         {"claims":1,"completed":0,"pending":1,"receipts":0,"learning":0})

    def test_04_primary_source_changed_before_submit_fails_before_write(self):
        with self.assertRaisesRegex(RootLocalRuntimeError,
                                    "PRIMARY_REVIEWED_SOURCE_PIN_CHANGED"):
            self.consumer.runtime.submit_objective(
                objective="ROOT_NUCLEUS:R006 primary source guard",
                source_path=self.source,
                source_id="R006_VALIDATED_PROVIDER_SOURCE",
                relative_path=TARGET,
                content='{"authority_effect":"NONE"}\n',
                mission_id="ROOT_MISSION:PRIMARY",
                expected_source_sha256="0"*64,
                additional_source_pins=(
                    (self.registry,"R005_REVIEWED_MODEL_REGISTRY",self.original_sha),),
            )
        self.assertEqual(self.counters()["pending"],0)

    def test_05_registry_change_between_review_and_submit_fails_before_write(self):
        with self.assertRaisesRegex(RootLocalRuntimeError,
                                    "ADDITIONAL_REVIEWED_SOURCE_PIN_CHANGED"):
            self.consumer.runtime.submit_objective(
                objective="ROOT_NUCLEUS:R006 registry review freshness",
                source_path=self.source,
                source_id="R006_VALIDATED_PROVIDER_SOURCE",
                relative_path=TARGET,
                content='{"authority_effect":"NONE"}\n',
                mission_id="ROOT_MISSION:PRIMARY",
                expected_source_sha256=self.review["source_sha256"],
                additional_source_pins=(
                    (self.registry,"R005_REVIEWED_MODEL_REGISTRY","0"*64),),
            )
        self.assertEqual(self.counters()["pending"],0)

    def test_06_duplicate_extra_sources_refused_before_write(self):
        with self.assertRaisesRegex(RootLocalRuntimeError,
                                    "ADDITIONAL_SOURCE_DUPLICATE_REFUSED"):
            self.consumer.runtime.submit_objective(
                objective="ROOT_NUCLEUS:R006 duplicate",
                source_path=self.source,
                source_id="R006_VALIDATED_PROVIDER_SOURCE",
                relative_path=TARGET,
                content='{"authority_effect":"NONE"}\n',
                mission_id="ROOT_MISSION:PRIMARY",
                additional_source_pins=(
                    (self.source,"R006_DUPLICATE",self.review["source_sha256"]),),
            )
        self.assertEqual(self.counters()["pending"],0)

    def test_07_registries_cannot_be_symlinks_as_additional_sources(self):
        fake=self.path/"source_link.json"
        try:
            fake.symlink_to(self.registry)
        except (OSError,NotImplementedError):
            self.skipTest("owner-local Windows symlink creation unavailable")
        with self.assertRaisesRegex(RootLocalRuntimeError,
                                    "ADDITIONAL_SOURCE_NOT_REGULAR_PINNED_PATH"):
            self.consumer.runtime.submit_objective(
                objective="ROOT_NUCLEUS:R006 symlink deny",
                source_path=self.source,
                source_id="R006_VALIDATED_PROVIDER_SOURCE",
                relative_path=TARGET,
                content='{"authority_effect":"NONE"}\n',
                mission_id="ROOT_MISSION:PRIMARY",
                additional_source_pins=(
                    (fake,"R005_REVIEWED_MODEL_REGISTRY",self.original_sha),),
            )
        self.assertEqual(self.counters()["pending"],0)

if __name__=="__main__":
    unittest.main(verbosity=2)
