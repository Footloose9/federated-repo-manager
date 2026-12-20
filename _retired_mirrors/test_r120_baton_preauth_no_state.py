"""R120 adversarial cold tests: no MCP-created Store before exact QA admission.

Separate, disposable owner-local fixtures, not M001 native authority.
"""
from __future__ import annotations
import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ENTRY=ROOT/"src/root_baton_mcp_candidate.py"
EXPECTED_SHA="B5D0ED772DEAFF8E749A712370D28FB682FEA6E997D041C0742B6A8531AE353D"
EXPECTED_FP="F2ADB26C4CD978B4F41202587F100D7683683B2F7DCA00DE0705922D808FCD29"
assert hashlib.sha256(ENTRY.read_bytes()).hexdigest().upper()==EXPECTED_SHA
class R120PreauthNoStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r120-test-",dir=str(ROOT))
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.processes=[]
        self.addCleanup(self._close)
    def _close(self):
        for p in self.processes:
            try:
                if p.stdin:p.stdin.close()
            except OSError:pass
            try:p.wait(timeout=12)
            except subprocess.TimeoutExpired:
                p.kill();p.wait(timeout=5)
            if p.stdout:p.stdout.close()
            if p.stderr:p.stderr.close()
    def launch(self,qa=False,candidate=True,part="a"):
        state=self.base/part/"state"
        env={k:v for k,v in os.environ.items() if not
             (k.upper().endswith(("_API_KEY","_SECRET","_TOKEN")) or
             k.upper().startswith(("OPENAI_","ANTHROPIC_","AWS_","AZURE_")))}
        env["ROOT_BATON_MCP_CANDIDATE"]="1" if candidate else ""
        env["ROOT_BATON_CANDIDATE_DISABLE_PB"]="1"
        env["ROOT_BATON_STATE_DIR"]=str(state)
        env["PYTHONDONTWRITEBYTECODE"]="1"
        env.pop("ROOT_BATON_DISPOSABLE_QA_ENABLED",None)
        if qa:env["ROOT_BATON_DISPOSABLE_QA_ENABLED"]="1"
        p=subprocess.Popen([sys.executable,"-I","-B",str(ENTRY)],
            cwd=str(ROOT),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,text=True,encoding="utf-8")
        self.processes.append(p)
        return p,state
    def rpc(self,p,id,name,params):
        req={"jsonrpc":"2.0","id":id,"method":name,"params":params}
        p.stdin.write(json.dumps(req,sort_keys=True,separators=(",",":"))+"\n")
        p.stdin.flush()
        reply=json.loads(p.stdout.readline())
        self.assertEqual(reply.get("id"),id)
        return reply
    def baton(self,p,id,args):
        return self.rpc(p,id,"tools/call",{"name":"root_local_baton","arguments":args})
    def refusal(self,result,message):
        self.assertIn("error",result)
        self.assertEqual(result["error"]["message"],"ROOT_BATON_CANDIDATE_FAIL_CLOSED")
        self.assertIn(message,result["error"].get("data",{}).get("reason",""))
        self.assertFalse(result.get("root_native_accepted",True))
    def no_store(self,state):
        self.assertFalse((state/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite").exists())
        self.assertFalse((state/"TARGET_DISPOSABLE_TEST_ISSUER_KEY.json").exists())
        self.assertFalse((state/"effect-workspace").exists())
    def test_01_remote_default_fails_closed_without_creating_test_store(self):
        p,state=self.launch(qa=False)
        reply=self.baton(p,1,{"action":"initialize"})
        self.refusal(reply,"ROOT_BATON_EFFECTS_DISABLED_UNTIL_CALLER_TRUST_QUALIFIED")
        self.no_store(state)
    def test_02_unqualified_witness_and_submit_do_not_create_store(self):
        p,state=self.launch(qa=False)
        self.refusal(self.baton(p,1,{"action":"witness_evidence_read",
            "session_token":"FORGED_R120"}),"ROOT_BATON_EFFECTS_DISABLED_UNTIL_CALLER_TRUST_QUALIFIED")
        self.refusal(self.baton(p,2,{"action":"submit","session_token":"FORGED_R120",
            "objective":"ROOT_NUCLEUS:forged","relative_path":"r120/no.txt","content":"no"}),
            "ROOT_BATON_EFFECTS_DISABLED_UNTIL_CALLER_TRUST_QUALIFIED")
        self.no_store(state)
    def test_03_qa_session_requires_initialize_before_any_store(self):
        p,state=self.launch(qa=True)
        self.refusal(self.baton(p,1,{"action":"witness_evidence_read",
            "session_token":"FORGED_R120"}),"ROOT_BATON_INITIALIZE_REQUIRED")
        self.no_store(state)
        init=self.baton(p,2,{"action":"initialize"})
        self.assertNotIn("error",init)
        value=init["result"]["structuredContent"]
        self.assertFalse(value["root_native_acceptance"])
        self.assertTrue((state/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite").exists())
        before=hashlib.sha256((state/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite").read_bytes()).hexdigest()
        self.refusal(self.baton(p,3,{"action":"status","session_token":"WRONG"}),
                     "ROOT_BATON_SESSION_AUTH_REFUSED")
        after=hashlib.sha256((state/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite").read_bytes()).hexdigest()
        self.assertEqual(before,after)
        good=self.baton(p,4,{"action":"witness_evidence_read",
                             "session_token":value["session_token"]})
        self.assertNotIn("error",good)
        self.assertFalse(good["result"]["structuredContent"]["native_root_acceptance"])
    def test_04_cannot_bypass_disabled_mcp_with_qa_flag(self):
        p,state=self.launch(qa=True,candidate=False)
        self.refusal(self.baton(p,1,{"action":"initialize"}),
                     "OWNER_LOCAL_BATON_CANDIDATE_DISABLED")
        self.no_store(state)
    def test_05_invalid_action_refuses_before_store_creation(self):
        p,state=self.launch(qa=True)
        self.refusal(self.baton(p,1,{"action":"elevate_root_native_authority"}),
                     "ROOT_BATON_ACTION_INVALID")
        self.no_store(state)
    def test_06_full_35_tool_discovery_is_metadata_only_no_state(self):
        p,state=self.launch(qa=False)
        reply=self.rpc(p,1,"tools/list",{})
        tools=reply["result"]["tools"]
        self.assertEqual(len(tools),35)
        self.assertEqual(reply["result"]["toolSurfaceFingerprint"],EXPECTED_FP)
        self.assertEqual(tools[-1]["name"],"root_local_baton")
        self.no_store(state)
if __name__=="__main__":unittest.main(verbosity=2)
