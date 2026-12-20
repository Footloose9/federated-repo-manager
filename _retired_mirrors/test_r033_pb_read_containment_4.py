"""R033 exact published R027 PB-stall isolation at the MCP stdio boundary.

The selected source and Store files are hash-read only. Child imports are
test-only injection. The Root main MCP stream stays available when a *read*
from PB stalls; no PB mutating method is dispatched and no selected release
or Windows profile is altered. Tests require actual Windows Python 3.12.
"""
from __future__ import annotations
import hashlib,importlib.util,json,os
from pathlib import Path
import queue,subprocess,sys,threading,time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"src/root_pb_read_containment_r033.py"
PUBLISHED=Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v037-r027-async-pb-owner-local-candidate")
R043=Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v035-r043-discovery-compat\server\root_mcp_stdio.py")
M001=Path(r"C:\Users\iamhu\AppData\Local\RootBrainGenesis\lifecycle\original_root_stage_b.sqlite")
PB=Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\generations\generation-0cc2f643ac4ade7ebae1\project-brain.sqlite")
PROFILE=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M038_PERMANENT_TUNNEL_BINDING_ISOLATED\original-root-brain.yaml")
HOST_V041=Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v041-r018-49b2286-35tool\server\root_mcp_stdio.py")
HOST_V041_SHA="D417F5E5513E055C2E7FE5626B89420503013F997BF092BA43886079A0FBDB3F"
CONFIGURED_R041B=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R041_FOUNDER_FIRST_NATIVE_EFFECT_BOOTSTRAP_20261121_P7K2\R041B_NATIVE_ACTIVATION\r041b_r016_39tool_readonly_successor.py")
CONFIGURED_R016=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R016_R015_M002_PROFILE_COHERENT_DISABLED_RELEASE_20261120_C6V2\r016_original_m001_source_coherent_m002_38tool.py")
CONFIGURED_R041B_SHA="E37B792D2072040A4250775289D9F989CA3514C69AB36B89B23C52E2D971BE05"
CONFIGURED_R016_SHA="276780DBF6A084ACD4770196C9B7E3CA6D5D7DE2C968E4A95EFF9E55462F6813"
SOURCE_SHA="C9C33D4B2063DB6E0875BB048A5A2D316C4B13C30F11D7EF51012DADB8993886"
FP="27087C85A4DF4078A79AD7F21CA7F71DDE021445ECE124B14B18D765E21ACAEC"
# Configured profile routes to R041B; source pins do not imply connected adoption.
# The R027 34-tool PB-stall fixture remains historical and test-only;
# WMI/path evidence does not attest the executed bytes or Root authority.
CURRENT_PROFILE_SHA="D1D2043C376943BC170B2B2AAF3957A34F65C9A2512F6E8520A12B22D5581930"
CHILD=r"""
import importlib.util,sys,time,threading
s=importlib.util.spec_from_file_location("r033_repo_test_child",sys.argv[1])
c=importlib.util.module_from_spec(s);sys.modules[s.name]=c;s.loader.exec_module(c)
mode=sys.argv[2]
old=c.load
once=threading.Event()
def load():
 m,d,sel,ctx=old()
 original=sel._pb_call
 def slower(req,context):
  if req.get("params",{}).get("name")=="brain_currentness" and not once.is_set():
   once.set()
   if mode=="delayed":time.sleep(4.5)
   elif mode=="hang":threading.Event().wait(100)
   elif mode=="raise":raise RuntimeError("TEST_ONLY_PB_READ_FAULT")
   else:raise RuntimeError("UNEXPECTED_TEST_MODE")
  return original(req,context)
 sel._pb_call=slower
 return m,d,sel,ctx
c.load=load
c.main()
"""
def sha(p:Path)->str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def env():
    return {k:v for k,v in os.environ.items()
      if not(k.upper().endswith(("_API_KEY","_TOKEN","_SECRET","_PASSWORD"))
        or k.upper().startswith(("OPENAI_","ANTHROPIC_","GROQ_","GEMINI_",
                                 "CONTROL_PLANE_","AWS_","AZURE_","GOOGLE_")))}
def body(result):
    return result.get("result",{}).get("structuredContent") or {}
class Session:
    def __init__(self,mode:str="healthy"):
        cmd=([sys.executable,"-I","-B",str(SOURCE)] if mode=="healthy"
             else [sys.executable,"-I","-B","-c",CHILD,str(SOURCE),mode])
        self.proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,
          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1,env=env())
        self.q=queue.Queue();self.n=0
        def read():
            try:
                for line in self.proc.stdout:
                    if line.strip():
                        self.q.put((time.monotonic(),json.loads(line)))
            finally:self.q.put((time.monotonic(),None))
        threading.Thread(target=read,daemon=True).start()
    def send(self,name:str,params=None):
        self.n+=1
        self.proc.stdin.write(json.dumps({"jsonrpc":"2.0","id":self.n,
             "method":name,"params":params or {}},separators=(",",":"))+"\n")
        self.proc.stdin.flush()
        return self.n
    def get(self,timeout=10):
        stamp,value=self.q.get(timeout=timeout)
        if not isinstance(value,dict):
            raise AssertionError("R033_MCP_STDIO_PREMATURE_EOF")
        return stamp,value
    def call(self,name,params=None):
        ident=self.send(name,params)
        _,value=self.get()
        assert value["id"]==ident
        return value
    def wait_pb(self):
        init=self.call("initialize",{"protocolVersion":"2025-06-18","capabilities":{},
                  "clientInfo":{"name":"r033-qa","version":"1"}})
        assert init["result"]["serverInfo"]["version"].startswith("0.3.8-r033")
        defs=self.call("tools/list")["result"]
        assert len(defs["tools"])==34 and defs["toolSurfaceFingerprint"]==FP
        for _ in range(100):
            status=self.call("tools/call",{"name":"root_transport_profile","arguments":{}})
            if str(body(status).get("root_pb_local_integration",{}).get("status","")).endswith("CURRENT"):
                return
            time.sleep(.1)
        raise AssertionError("R033_PB_NEVER_CURRENT")
    def close(self):
        if not self.proc.stdin.closed:self.proc.stdin.close()
        self.proc.wait(timeout=9)
        assert self.proc.returncode==0, self.proc.stderr.read()[-600:]
        assert self.proc.stderr.read()==""
    def abort(self):
        if self.proc.poll() is None:
            self.proc.kill();self.proc.wait(timeout=5)

class R033RootPBIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name!="nt":raise unittest.SkipTest("R033 is source-pinned Windows acceptance")
        cls.before={n:sha(p) for n,p in {
            "source":SOURCE,"published":PUBLISHED/"server/root_mcp_stdio.py",
            "manifest":PUBLISHED/"release-manifest.json","R043":R043,
            "M001":M001,"PB":PB,"profile":PROFILE,"host_v041":HOST_V041,
            "configured_r041b":CONFIGURED_R041B,"configured_r016":CONFIGURED_R016}.items()}
        assert cls.before["source"]==SOURCE_SHA
        assert cls.before["published"]=="D186CAB043A692BABC02E42BF1F8AE426266C0ED11F19E9E652F289AA313AAE0"
        assert cls.before["profile"]==CURRENT_PROFILE_SHA
        assert cls.before["host_v041"]==HOST_V041_SHA
        profile=PROFILE.read_text(encoding="utf-8-sig")
        assert cls.before["configured_r041b"]==CONFIGURED_R041B_SHA
        assert cls.before["configured_r016"]==CONFIGURED_R016_SHA
        assert CONFIGURED_R041B.as_posix() in profile
        assert "root-mcp-v041-r018-routebound-808f1b-35tool" not in profile
        assert "root-mcp-v041-r018-49b2286-35tool" not in profile
    @classmethod
    def tearDownClass(cls):
        now={n:sha(p) for n,p in {
            "source":SOURCE,"published":PUBLISHED/"server/root_mcp_stdio.py",
            "manifest":PUBLISHED/"release-manifest.json","R043":R043,
            "M001":M001,"PB":PB,"profile":PROFILE,"host_v041":HOST_V041,
            "configured_r041b":CONFIGURED_R041B,"configured_r016":CONFIGURED_R016}.items()}
        if now!=cls.before:raise AssertionError("R033_PROTECTED_SOURCE_CHANGED")
    def assert_root(self,response):
        result=body(response)
        self.assertFalse(response["result"]["isError"])
        self.assertEqual(result["status"],"LOCAL_GENESIS_RECORDED_BOUNDED")
        self.assertEqual(result["authority_effect"],"NONE")
        self.assertEqual(result["cryptographic_root_native_currentness"],"NOT_ESTABLISHED")
    def test_01_healthy_34_tools_pb_reads_and_write_denial(self):
        s=Session()
        try:
            s.wait_pb()
            read=s.call("tools/call",{"name":"brain_currentness","arguments":{}})
            self.assertFalse(read["result"]["isError"])
            self.assertEqual((body(read).get("result") or body(read))["status"],"CURRENT")
            denied=s.call("tools/call",{"name":"brain_work_claim","arguments":{}})
            self.assertTrue(denied["result"]["isError"])
            self.assertEqual(body(denied)["reason"],"PB_EFFECT_OWNER_REQUIRED")
            self.assert_root(s.call("tools/call",{"name":"root_bounded_status","arguments":{}}))
            s.close()
        finally:s.abort()
    def test_02_pb_read_stall_is_bounded_root_available(self):
        s=Session("delayed")
        try:
            s.wait_pb()
            first=s.send("tools/call",{"name":"brain_currentness","arguments":{}})
            begin=time.monotonic()
            root=s.send("tools/call",{"name":"root_bounded_status","arguments":{}})
            busy=s.send("tools/call",{"name":"brain_currentness","arguments":{}})
            r=[s.get(timeout=6) for _ in range(3)]
            self.assertEqual([v["id"] for _,v in r],[root,busy,first])
            self.assertLess(r[0][0]-begin,1.0)
            self.assert_root(r[0][1])
            self.assertEqual(body(r[1][1])["reason"],"PB_READ_DISPATCH_BUSY")
            self.assertEqual(body(r[2][1])["reason"],"PB_READ_TIMEOUT")
            self.assertLess(r[2][0]-begin,4.0)
            # The PB operation is intentionally delayed 4.5 seconds, whereas
            # the independent PB timeout is about 2.5 seconds. A fixed sleep
            # after that timeout is not a recovery proof: worker scheduling
            # may shift actual start beyond the naive (2.5 + 2.4) estimate.
            time.sleep(2.4)
            self.assertTrue(s.q.empty(),"PB_TIMEOUT_DUPLICATED_READ_RESPONSE")
            recovery_deadline = time.monotonic() + 3.0
            while True:
                # A timed-out read may never later reply, even after its
                # background worker finishes. Duplicate IDs remain forbidden.
                self.assertTrue(s.q.empty(),"PB_TIMEOUT_LATE_DUPLICATE_READ_RESPONSE")
                recovered=s.call("tools/call",{"name":"brain_currentness","arguments":{}})
                if not recovered["result"]["isError"]:
                    self.assertEqual((body(recovered).get("result") or body(recovered))["status"],"CURRENT")
                    break
                self.assertEqual(body(recovered)["reason"],"PB_READ_DISPATCH_BUSY")
                self.assertLess(time.monotonic(),recovery_deadline,
                                "PB_READ_NOT_RESTORED_AFTER_BOUNDED_WORKER_SCHEDULING_GRACE")
                time.sleep(0.1)
            s.close()
        finally:s.abort()
    def test_03_indefinite_pb_stall_has_only_one_busy_worker(self):
        s=Session("hang")
        try:
            s.wait_pb()
            first=s.send("tools/call",{"name":"brain_currentness","arguments":{}})
            root=s.send("tools/call",{"name":"root_bounded_status","arguments":{}})
            busy=s.send("tools/call",{"name":"brain_currentness","arguments":{}})
            responses=[s.get(timeout=6)[1] for _ in range(3)]
            self.assertEqual([v["id"] for v in responses],[root,busy,first])
            self.assert_root(responses[0])
            self.assertEqual(body(responses[1])["reason"],"PB_READ_DISPATCH_BUSY")
            self.assertEqual(body(responses[2])["reason"],"PB_READ_TIMEOUT")
            self.assert_root(s.call("tools/call",{"name":"root_existing_event_readiness","arguments":{}}))
            another=s.call("tools/call",{"name":"brain_currentness","arguments":{}})
            self.assertEqual(body(another)["reason"],"PB_READ_DISPATCH_BUSY")
            s.close()
        finally:s.abort()
    def test_04_2026_modern_discovery_and_error_framing(self):
        s=Session()
        try:
            s.wait_pb()
            modern={"io.modelcontextprotocol/protocolVersion":"2026-07-28"}
            discover=s.call("server/discover",{"_meta":modern})
            self.assertEqual(discover["result"]["resultType"],"complete")
            self.assertFalse(discover["result"]["capabilities"]["tools"]["listChanged"])
            root=s.call("tools/call",{"name":"root_bounded_status","arguments":{},
                                       "_meta":modern})
            self.assertEqual(root["result"]["resultType"],"complete")
            self.assert_root(root)
            s.close()
        finally:s.abort()
    def test_05_source_pin_drift_refuses_before_init(self):
        spec=importlib.util.spec_from_file_location("r033_repo_source_pin",SOURCE)
        mod=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
        with patch.object(mod,"EXPECTED_ENTRY_SHA","0"*64):
            with self.assertRaisesRegex(RuntimeError,"R033_PINNED_SOURCE_DRIFT"):
                mod.verify_manifest()

if __name__=="__main__":unittest.main(verbosity=2)
