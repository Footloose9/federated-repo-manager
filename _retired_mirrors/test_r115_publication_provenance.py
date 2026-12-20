"""R115 adversarial reproducibility check, selected Root b251, no source edits.

A foreign file with exact expected content before this Root effect is *not*
proof that the current claim published it after crossing EFFECTING.
All effects, Stores, claim tokens and files are isolated to R115 temp state.
"""
from __future__ import annotations
import hashlib,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SRC=ROOT/"src"
PIN="8CB6415504BBF745D527EB3EBE456DAB98E8566F7671E1FAF3E9DE72DA90BCAF"
assert hashlib.sha256((SRC/"root_custody_runtime.py").read_bytes()).hexdigest().upper()==PIN
sys.path.insert(0,str(SRC))
from root_facing_consumer_adapter import RootFacingConsumer
from root_custody_runtime import RootCustodyRuntime,CustodyRefused
from greenfield_root import connection

class R115ForeignPublicationProvenance(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix="r115-provenance-",dir=HERE)
  self.addCleanup(self.temp.cleanup)
  self.state=Path(self.temp.name)/"state"
  self.consumer=RootFacingConsumer(self.state)
  token=self.consumer.handle({"method":"initialize","params":{}})["session_token"]
  self.data="R115 expected bytes but NOT Root-published\n"
  task=self.consumer.handle({"method":"root_local_objective_submit","params":{
    "session_token":token,"objective":"ROOT_NUCLEUS:R115 foreign preexisting false attribution",
    "relative_path":"root-cycle/r115-evidence.txt","content":self.data}})
  self.task_id=task["task_id"]
  self.claim=self.consumer.runtime.claim_next(
    worker_label="R115_WORKER_PROOF",session_label="R115_SESSION_PROOF")
  self.assertEqual(self.claim["status"],"RESERVED")
  self.target=self.consumer.effect_workspace/"root-cycle"/"r115-evidence.txt"
  self.target.parent.mkdir(parents=True,exist_ok=True)
 def test_foreign_preexisting_equal_bytes_must_not_be_attributed(self):
  # The separate actor places identical bytes *before* Root enters EFFECTING.
  # Actual Root effect is injected to crash immediately after fence.
  self.target.write_text(self.data,encoding="utf-8",newline="\n")
  with self.assertRaisesRegex(CustodyRefused,"INTERRUPTED_AFTER_FENCE"):
   self.consumer.runtime.execute_claim(
    self.claim,self.consumer.effect_workspace,
    inject_failure="AFTER_FENCE_BEFORE_EFFECT")
  with connection(self.consumer.runtime.db) as con:
   self.assertEqual(con.execute("SELECT status FROM root_owner_claims WHERE claim_id=?",
     (self.claim["claim_id"],)).fetchone()[0],"EFFECTING")
   self.assertEqual(con.execute("SELECT COUNT(*) FROM receipts WHERE task_id=?",
      (self.task_id,)).fetchone()[0],0)
  cold=RootCustodyRuntime(self.state)
  with self.assertRaisesRegex(CustodyRefused,
       "RECOVERY_PUBLICATION_PROVENANCE_REQUIRED"):
   cold.reconcile_existing_effect(self.claim,self.consumer.effect_workspace)
  with connection(cold.db) as con:
   self.assertEqual(con.execute("SELECT status FROM work WHERE task_id=?",
      (self.task_id,)).fetchone()[0],"PENDING")
   self.assertEqual(con.execute("SELECT COUNT(*) FROM learning WHERE task_id=?",
      (self.task_id,)).fetchone()[0],0)
 def test_actual_new_publication_with_crash_must_reconcile(self):
  with self.assertRaisesRegex(CustodyRefused,"INTERRUPTED_AFTER_EFFECT"):
   self.consumer.runtime.execute_claim(self.claim,self.consumer.effect_workspace,
     inject_failure="AFTER_EFFECT_BEFORE_RECEIPT")
  self.assertTrue(self.target.is_file())
  cold=RootCustodyRuntime(self.state)
  result=cold.reconcile_existing_effect(self.claim,self.consumer.effect_workspace)
  self.assertEqual(result["status"],"OWNER_LOCAL_CLAIM_EFFECT_COMPLETE")
  self.assertFalse(result["root_native_accepted"])
  self.assertEqual(self.target.read_text(encoding="utf-8"),self.data)

if __name__=="__main__":unittest.main(verbosity=2)
