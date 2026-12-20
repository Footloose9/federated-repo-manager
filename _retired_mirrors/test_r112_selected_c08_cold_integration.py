"""R112 integration of exact 12 R108 adversarial test bodies against LF source.
Disposable source-pinned Root clone only; no live Root/PB Store or lease.
"""
from __future__ import annotations
import hashlib,json,sqlite3,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SRC=HERE.parent/"src"
PINS={
"root_fabrica_source_baton_r006.py":"43B7671C2D2178A3A14ED6FB1DEA5E65D9A2C6A08AD9965C58EA0A7930050BBF",
 "root_facing_consumer_adapter.py":"862E6129F4E91237D2989C782DADC969C3DE9258FDECEF850686021A25D54FDD",
 "root_baton_integration.py":"77DC473AAD84ACFC8510DBA9CC4AB0F3380BF5E14F5925973C0CFDE9BC886973",
 "root_custody_runtime.py":"23DC180C7CA667FCABE90C114CF8C946EFA67CCE3C91B18D486ECF402FD47215",
 }
assert all(hashlib.sha256((SRC/k).read_bytes()).hexdigest().upper()==v for k,v in PINS.items())
sys.path.insert(0,str(SRC))
import root_fabrica_source_baton_r006 as addon
import root_baton_integration as baton

class R108C08TypedAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="r108-fixed-c08-",dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.state=Path(self.temp.name)/"state"
        self.consumer=addon.FabricaComposedRootFacingConsumer(self.state)
        self.token=self.consumer.handle({"method":"initialize","params":{}})["session_token"]
        self.assertFalse(self.consumer.handle({"method":"initialize","params":{}})["root_native_acceptance"])
    def submit(self,name,rel):
        a=self.consumer.handle({"method":"root_local_objective_submit","params":{
            "session_token":self.token,"objective":"ROOT_NUCLEUS:R108_"+name,
            "relative_path":rel,"content":name+"\n"}})
        self.assertEqual(a["status"],"PENDING")
        return a["task_id"]
    def typed_plan(self,a,b):
        return self.consumer.handle({"method":"root_local_baton_prepare_typed","params":{
            "session_token":self.token,
            "tasks_by_child":{"CENSUS_R001":a,"PB_PURE_R002":b}}})
    def status(self,task):
        with closing(sqlite3.connect(self.consumer.runtime.db)) as con:
            return con.execute("SELECT status FROM work WHERE task_id=?",(task,)).fetchone()[0]
    def plan_path(self):return self.state/"root-baton-plan.json"
    def rewrite(self,change):
        plan=json.loads(self.plan_path().read_text(encoding="utf-8"))
        change(plan)
        body=dict(plan);body.pop("plan_sha256",None)
        plan["plan_sha256"]=baton._sha((baton._canonical(body)+"\n").encode())
        self.plan_path().write_text(json.dumps(plan,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    def complete_one(self,first,second):
        self.assertEqual(self.typed_plan(first,second)["status"],"ROOT_TYPED_BATON_PLAN_PERSISTED")
        completed=self.consumer.handle({"method":"root_local_select_execute",
                                         "params":{"session_token":self.token}})
        self.assertEqual(completed["status"],"OWNER_LOCAL_VERIFIED")
        done=completed["task_id"]
        other=next(t for t in (first,second) if t!=done)
        self.assertEqual(self.status(other),"PENDING")
        return done,other
    def reject_join(self,reason):
        with self.assertRaisesRegex(addon.base.ConsumerRefused,reason):
            self.consumer.handle({"method":"root_local_baton_join_read",
                                  "params":{"session_token":self.token}})
    def test_01_actual_nested_effect_scopes_refused_before_plan_write(self):
        a=self.submit("ONE","root-cycle/r108/parent.txt")
        b=self.submit("TWO","root-cycle/r108/parent.txt/child.txt")
        with self.assertRaisesRegex(addon.base.ConsumerRefused,
             "BATON_TYPED_CHILD_EFFECT_SCOPE_OVERLAP"):
            self.typed_plan(a,b)
        self.assertFalse(self.plan_path().exists())
        self.assertEqual(self.status(a),self.status(b))
        self.assertEqual(self.status(a),"PENDING")
    def test_02_disjoint_real_task_scopes_and_real_two_receipts_join(self):
        a=self.submit("THREE","root-cycle/r108/a.txt")
        b=self.submit("FOUR","root-cycle/r108/b.txt")
        prepared=self.typed_plan(a,b)
        self.assertEqual(prepared["status"],"ROOT_TYPED_BATON_PLAN_PERSISTED")
        first=self.consumer.handle({"method":"root_local_select_execute",
            "params":{"session_token":self.token}})
        second=self.consumer.handle({"method":"root_local_select_execute",
            "params":{"session_token":self.token}})
        self.assertEqual({first["task_id"],second["task_id"]},{a,b})
        self.assertEqual({self.status(a),self.status(b)},{"COMPLETE"})
        joined=self.consumer.handle({"method":"root_local_baton_join_read",
            "params":{"session_token":self.token}})
        self.assertEqual(joined["join"]["status"],"JOIN_READY")
        self.assertFalse(joined["native_acceptance"])
    def test_03_duplicate_completed_task_rebinding_refused_on_join(self):
        a=self.submit("FIVE","root-cycle/r108/aa.txt")
        b=self.submit("SIX","root-cycle/r108/bb.txt")
        done,pending=self.complete_one(a,b)
        self.rewrite(lambda plan:plan.update(task_ids_by_child={k:done for k in plan["task_ids_by_child"]}))
        self.reject_join("FABRICA_BATON_CHILD_TASK_BINDING_INVALID")
        self.assertEqual(self.status(pending),"PENDING")
    def test_04_duplicate_completed_task_rebinding_refused_before_next_effect(self):
        a=self.submit("SEVEN","root-cycle/r108/aa2.txt")
        b=self.submit("EIGHT","root-cycle/r108/bb2.txt")
        done,pending=self.complete_one(a,b)
        self.rewrite(lambda plan:plan.update(task_ids_by_child={k:done for k in plan["task_ids_by_child"]}))
        with self.assertRaisesRegex(addon.base.ConsumerRefused,
             "FABRICA_BATON_CHILD_TASK_BINDING_INVALID"):
            self.consumer.handle({"method":"root_local_select_execute",
                                  "params":{"session_token":self.token}})
        self.assertEqual(self.status(pending),"PENDING")
    def test_05_child_task_swap_recalculated_hash_refused(self):
        a=self.submit("NINE","root-cycle/r108/c1.txt")
        b=self.submit("TEN","root-cycle/r108/c2.txt")
        self.typed_plan(a,b)
        self.rewrite(lambda p:p.update(task_ids_by_child={
            "CENSUS_R001":b,"PB_PURE_R002":a}))
        self.reject_join("FABRICA_BATON_PLAN_TASK_OR_DONOR_DRIFT")
    def test_06_forged_child_baton_object_recalculated_hash_refused(self):
        a=self.submit("ELEVEN","root-cycle/r108/d1.txt")
        b=self.submit("TWELVE","root-cycle/r108/d2.txt")
        self.typed_plan(a,b)
        self.rewrite(lambda p:p["plan"]["child_batons"][0].update(
            temporary_role_expectation="NATIVE_ROOT_WORKER_GRANTED"))
        self.reject_join("FABRICA_BATON_PLAN_TASK_OR_DONOR_DRIFT")
    def test_07_changed_owner_manifest_pin_recalculated_hash_refused(self):
        a=self.submit("THIRTEEN","root-cycle/r108/e1.txt")
        b=self.submit("FOURTEEN","root-cycle/r108/e2.txt")
        self.typed_plan(a,b)
        self.rewrite(lambda p:p.update(owner_contract_sha256="0"*64))
        self.reject_join("FABRICA_BATON_OWNER_BINDING_CHANGED")
    def test_08_added_unreviewed_plan_field_recalculated_hash_refused(self):
        a=self.submit("FIFTEEN","root-cycle/r108/f1.txt")
        b=self.submit("SIXTEEN","root-cycle/r108/f2.txt")
        self.typed_plan(a,b)
        self.rewrite(lambda p:p.update(native_root_accepted=True))
        self.reject_join("FABRICA_BATON_PLAN_TASK_OR_DONOR_DRIFT")
    def test_09_original_legacy_two_task_baton_still_joins_via_overlay(self):
        a=self.submit("SEVENTEEN","root-cycle/r108/g1.txt")
        b=self.submit("EIGHTEEN","root-cycle/r108/g2.txt")
        plan=self.consumer.handle({"method":"root_local_baton_prepare","params":{
            "session_token":self.token,"task_ids":[a,b]}})
        self.assertEqual(plan["status"],"ROOT_BATON_PLAN_PERSISTED")
        for i in range(2):
            self.assertEqual(self.consumer.handle({"method":"root_local_select_execute",
              "params":{"session_token":self.token}})["status"],"OWNER_LOCAL_VERIFIED")
        join=self.consumer.handle({"method":"root_local_baton_join_read",
                                  "params":{"session_token":self.token}})
        self.assertEqual(join["join"]["status"],"JOIN_READY")
    def test_10_legacy_child_task_rebind_recalculated_hash_refused(self):
        a=self.submit("NINETEEN","root-cycle/r108/h1.txt")
        b=self.submit("TWENTY","root-cycle/r108/h2.txt")
        self.consumer.handle({"method":"root_local_baton_prepare",
                "params":{"session_token":self.token,"task_ids":[a,b]}})
        self.rewrite(lambda p:p.update(task_ids_by_child={"root-hive":a,"root-foreman":a}))
        self.reject_join("FABRICA_BATON_CHILD_TASK_BINDING_INVALID")
    def test_11_wrong_source_sha_refused_without_any_effect(self):
        a=self.submit("TWENTYONE","root-cycle/r108/i1.txt")
        b=self.submit("TWENTYTWO","root-cycle/r108/i2.txt")
        self.typed_plan(a,b)
        with patch.object(addon,"_sha",return_value="0"*64):
            with self.assertRaisesRegex(addon.base.ConsumerRefused,
                                        "FABRICA_INCUMBENT_SOURCE_CHANGED"):
                self.consumer.handle({"method":"root_local_select_execute",
                                      "params":{"session_token":self.token}})
        self.assertEqual(self.status(a),self.status(b))
        self.assertEqual(self.status(a),"PENDING")
    def test_12_tampered_join_barrier_recalculated_hash_refused(self):
        a=self.submit("TWENTYTHREE","root-cycle/r108/j1.txt")
        b=self.submit("TWENTYFOUR","root-cycle/r108/j2.txt")
        self.typed_plan(a,b)
        self.rewrite(lambda p:p["plan"]["join_barrier"].update(join_id="FORGED_JOIN"))
        self.reject_join("FABRICA_BATON_PLAN_TASK_OR_DONOR_DRIFT")

if __name__=="__main__":unittest.main(verbosity=2)
