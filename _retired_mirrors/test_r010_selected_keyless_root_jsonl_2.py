"""R010 actual selected Root-facing keyless signed-stage recovery regressions."""
from __future__ import annotations

from contextlib import closing,contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC=Path(__file__).resolve().parents[1]/"src"
sys.path.insert(0,str(SRC))
from root_keyless_stage_observer_r010 import inspect,fixture_path,ReadOnlyRefused
from root_keyless_r023_jsonl_r010 import KeylessStageObserver,KeylessObserverRefused

R029=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_R029_PUBLIC_ONLY_SIGNED_STAGE_RECOVERY_R001_20261107_N6C4")
CHECK_PIN="74D9A4F0A00B26D2105C2CC0F2F21D3C30AE7CD524CF9FA5C1103658611E1C59"
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
HAS_R029=(R029/"R029_PUBLIC_ONLY_RECOVERY_CHECKPOINT.json").is_file() and (
 sha(R029/"R029_PUBLIC_ONLY_RECOVERY_CHECKPOINT.json")==CHECK_PIN)
@contextmanager
def sqlite_write(path):
 connection=sqlite3.connect(path)
 try:
  with connection:
   yield connection
 finally:
  connection.close()

def admission():
 return {"status":"PASS_OWNER_LOCAL_ROUTING_ONLY",
         "root_native_acceptance":False,"authority_effect":"NONE"}

@unittest.skipUnless(HAS_R029,"Pinned R029 keyless historical fixture not available on this host")
class SelectedKeylessRecoveryTests(unittest.TestCase):
 def setUp(self):
  self.case="fixture_r023_crashafter"
  self.secret=R029/self.case/"state/TARGET_DISPOSABLE_TEST_ISSUER_KEY.json"
  self.assertFalse(self.secret.exists(),"R029 historical fixture must be keyless")

 def test_01_public_key_valid_without_issuer_key(self):
  before=sha(R029/self.case/"state/TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite")
  result=inspect(self.case,home=R029)
  self.assertEqual(result["status"],"IN_PROGRESS_STAGE_ABSENT_UNRESOLVED")
  self.assertTrue(result["public_signature_verified"])
  self.assertTrue(result["test_anchor_verified"])
  self.assertFalse(result["private_signer_key_loaded"])
  self.assertFalse(result["stage_cleanup_authorized"])
  self.assertEqual(sha(R029/self.case/"state/TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"),before)
  self.assertFalse(self.secret.exists())

 def test_02_historical_done_stays_read_only(self):
  done=inspect("fixture_r023_realpositive",home=R029)
  self.assertEqual(done["status"],"DONE_STAGE_ABSENT")
  self.assertFalse(done["automatic_replay_authorized"])
  self.assertFalse(done["root_native_accepted"])

 def test_03_session_and_write_method_refusals(self):
  observer=KeylessStageObserver(R029,self.case,admission)
  hello=observer.handle({"method":"initialize","params":{}})
  self.assertEqual(hello["methods"],["initialize","root_local_signed_stage_readonly_inspect"])
  self.assertFalse(hello["private_test_issuer_key_loaded"])
  self.assertFalse(hello["root_custody_runtime_instantiated"])
  session=hello["session_token"]
  with self.assertRaisesRegex(KeylessObserverRefused,"ROOT_KEYLESS_SESSION_REFUSED"):
   observer.handle({"method":"root_local_signed_stage_readonly_inspect",
                    "params":{"session_token":"FORGED"}})
  for method in ("root_local_objective_submit","root_local_select_execute",
                 "root_local_rollback_claim","root_local_test_stage_compensation_execute"):
   with self.assertRaisesRegex(KeylessObserverRefused,"ROOT_KEYLESS_METHOD_NOT_FOUND"):
    observer.handle({"method":method,"params":{"session_token":session}})
  with self.assertRaisesRegex(KeylessObserverRefused,"ROOT_KEYLESS_READ_FIELDS_REFUSED"):
   observer.handle({"method":"root_local_signed_stage_readonly_inspect",
    "params":{"session_token":session,"cleanup":True}})
  current=observer.handle({"method":"root_local_signed_stage_readonly_inspect",
                           "params":{"session_token":session}})
  self.assertEqual(current["observer_transport"],"EXISTING_ROOT_FACING_JSONL_ENTRYPOINT")
  self.assertEqual(current["status"],"IN_PROGRESS_STAGE_ABSENT_UNRESOLVED")
  self.assertFalse(current["root_native_accepted"])

 def test_04_no_signer_constructor_or_private_key_access(self):
  from root_local_runtime import RootLocalRuntime
  from root_custody_runtime import RootCustodyRuntime
  with patch.object(RootLocalRuntime,"_load_or_create_test_issuer",
                    side_effect=AssertionError("PRIVATE_SIGNING_RUNTIME_CONSTRUCTED")):
   with patch.object(RootCustodyRuntime,"__init__",
                     side_effect=AssertionError("CUSTODY_ACTUATOR_CONSTRUCTED")):
    result=KeylessStageObserver(R029,self.case,admission).handle({
     "method":"initialize","params":{}})
    self.assertEqual(result["status"],"PASS_SELECTED_OWNER_LOCAL_KEYLESS_RECOVERY_READ")

 def test_05_real_selected_cli_cold_jsonl_no_private_key(self):
  state=R029/self.case/"state/TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"
  before=sha(state)
  cmd=[sys.executable,"-B",str(SRC/"root_facing_consumer_adapter.py"),
       "--keyless-evidence-home",str(R029),"--keyless-case",self.case]
  env=dict(os.environ)
  env["PYTHONPATH"]=str(SRC)
  env["OPENAI_API_KEY"]=""
  env["ROOT_PB_UNAVAILABLE_FOR_TEST"]="1"
  with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                        text=True,bufsize=1,env=env) as proc:
   self.assertIsNotNone(proc.stdin)
   self.assertIsNotNone(proc.stdout)
   def send(data):
    proc.stdin.write(json.dumps(data)+"\n")
    proc.stdin.flush()
    line=proc.stdout.readline()
    self.assertTrue(line)
    return json.loads(line)
   hello=send({"jsonrpc":"2.0","id":1,"method":"initialize","params":{}})
   self.assertEqual(hello["result"]["status"],"PASS_SELECTED_OWNER_LOCAL_KEYLESS_RECOVERY_READ")
   session=hello["result"]["session_token"]
   self.assertNotIn("root_local_select_execute",hello["result"]["methods"])
   fail=send({"jsonrpc":"2.0","id":2,"method":"root_local_select_execute",
       "params":{"session_token":session}})
   self.assertIn("ROOT_KEYLESS_METHOD_NOT_FOUND",fail["error"]["message"])
   read=send({"jsonrpc":"2.0","id":3,"method":"root_local_signed_stage_readonly_inspect",
       "params":{"session_token":session}})
   self.assertEqual(read["result"]["status"],"IN_PROGRESS_STAGE_ABSENT_UNRESOLVED")
   self.assertTrue(read["result"]["public_signature_verified"])
   self.assertFalse(read["result"]["private_test_issuer_key_loaded"])
   self.assertFalse(read["result"]["stage_cleanup_authorized"])
   proc.stdin.close()
   self.assertEqual(proc.wait(timeout=20),0)
  self.assertEqual(sha(state),before)
  self.assertFalse(self.secret.exists())

 def test_06_bad_case_name_and_unqualified_evidence_home_refuse(self):
  for name in ("../fixture_r023_crashafter","fixture_r023_../../unsafe",
               "fixture_r023_invalid/path", "..", "other_case"):
   with self.assertRaisesRegex(ReadOnlyRefused,"EXACT_R029_FIXTURE_REQUIRED"):
    fixture_path(name,R029)
  with tempfile.TemporaryDirectory(prefix="root-r010-unqualified-home-") as temp:
   with self.assertRaisesRegex(ReadOnlyRefused,"QUALIFIED_R029_CHECKPOINT_MISSING"):
    fixture_path(self.case,Path(temp))

 def test_07_reject_checkpoint_tamper_before_db_access(self):
  with tempfile.TemporaryDirectory(prefix="root-r010-forged-checkpoint-") as temp:
   home=Path(temp)
   (home/"R029_PUBLIC_ONLY_RECOVERY_CHECKPOINT.json").write_text('{"status":"FORGED"}',
                                                                  encoding="utf-8")
   with self.assertRaisesRegex(ReadOnlyRefused,"QUALIFIED_R029_CHECKPOINT_SHA_DRIFT"):
    fixture_path(self.case,home)

 def _copy_case_fixture(self):
  temp=tempfile.TemporaryDirectory(prefix="root-r010-negative-signed-")
  home=Path(temp.name)
  for name in ("R029_PUBLIC_ONLY_RECOVERY_CHECKPOINT.json",
               "R020_PINNED_NT_DIRECTORY_SOURCE.py"):
   shutil.copy2(R029/name,home/name)
  shutil.copytree(R029/self.case,home/self.case)
  # Clone the exact intent file referenced by the registered signed grant.
  db=home/self.case/"state/TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"
  with closing(sqlite3.connect("file:"+db.as_posix()+"?mode=ro&immutable=1",uri=True)) as con:
   filename=json.loads(con.execute("SELECT payload_json FROM root_owner_stage_compensations").fetchone()[0])["intent_filename"]
  shutil.copy2(R029/filename,home/filename)
  self.addCleanup(temp.cleanup)
  return home,db

 def test_08_forged_signature_fails_in_keyless_reader(self):
  home,db=self._copy_case_fixture()
  with sqlite_write(db) as con:
   con.execute("UPDATE root_owner_stage_compensations SET signature_b64='AAAAAAAA'")
  with self.assertRaisesRegex(ReadOnlyRefused,"SIGNED_GRANT_PUBLIC_SIGNATURE_INVALID"):
   inspect(self.case,home=home)

 def test_09_revoked_test_anchor_fails_in_keyless_reader(self):
  home,db=self._copy_case_fixture()
  with sqlite_write(db) as con:
   con.execute("UPDATE issuer_anchors SET status='REVOKED'")
  with self.assertRaisesRegex(ReadOnlyRefused,"SIGNED_TEST_ANCHOR_UNQUALIFIED"):
   inspect(self.case,home=home)

 def test_10_event_chain_tamper_refuses_before_status(self):
  home,db=self._copy_case_fixture()
  with sqlite_write(db) as con:
   con.execute("UPDATE events SET event_digest='FALSE' WHERE sequence=1")
  with self.assertRaisesRegex(ReadOnlyRefused,"EVENT_CHAIN_DIGEST_MISMATCH"):
   inspect(self.case,home=home)

 def test_11_private_key_present_does_not_trigger_signer_creation(self):
  home,db=self._copy_case_fixture()
  key=home/self.case/"state/TARGET_DISPOSABLE_TEST_ISSUER_KEY.json"
  key.write_text("FORGED_DO_NOT_OPEN",encoding="utf-8")
  with patch("pathlib.Path.read_text",autospec=True,wraps=Path.read_text) as patched:
   result=inspect(self.case,home=home)
   self.assertEqual(result["status"],"IN_PROGRESS_STAGE_ABSENT_UNRESOLVED")
   reads=[str(c.args[0]) for c in patched.call_args_list if c.args]
   self.assertNotIn(str(key),reads)
  self.assertEqual(key.read_text(encoding="utf-8"),"FORGED_DO_NOT_OPEN")

if __name__=="__main__":
 unittest.main(verbosity=2)
