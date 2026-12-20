"""R107 exact existing Root owner-local C07 session/worker identity regression.

No selected source, PB work, actual ChatGPT session, protected grants or native
M001 Store/keys. Every effect (where present) is inside disposable tempfile.
"""
from __future__ import annotations
import sqlite3,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from root_custody_runtime import RootCustodyRuntime,CustodyRefused,CLAIM_SCHEMA
from root_facing_consumer_adapter import RootFacingConsumer

class R107SessionFence(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="r107-c07-",ignore_cleanup_errors=False)
        self.addCleanup(self.temp.cleanup)
        self.state=Path(self.temp.name)/"state"
        self.consumer=RootFacingConsumer(self.state)
        self.token=self.consumer.handle({"method":"initialize","params":{}})["session_token"]
    def submit(self,name):
        res=self.consumer.handle({"method":"root_local_objective_submit","params":{
            "session_token":self.token,"objective":f"ROOT_NUCLEUS:R107 {name}",
            "relative_path":f"root-cycle/{name}.txt","content":name+"\n"}})
        self.assertEqual(res["status"],"PENDING")
        return res["task_id"]
    def claim(self,task,worker="WORKER_A",session="SESSION_A",**kw):
        return self.consumer.runtime.claim_next(
           worker_label=worker,session_label=session,
           allowed_task_ids={task},**kw)
    def census(self):
        with closing(sqlite3.connect(self.consumer.runtime.db)) as con:
            active=con.execute("SELECT COUNT(*) FROM root_owner_claims WHERE status IN ('RESERVED','EFFECTING')").fetchone()[0]
            events=con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            return (active,events)

    def test_01_mapped_session_duplicate_has_structured_refusal_not_sql_error(self):
        first=self.submit("first");second=self.submit("second")
        one=self.claim(first,session_labels={first:"SESSION_SHARED"})
        self.assertEqual(one["status"],"RESERVED")
        before=self.census()
        denied=self.claim(second,worker="WORKER_B",session="SESSION_B",
                          session_labels={second:"SESSION_SHARED"})
        self.assertEqual(denied["status"],"WORKER_SESSION_ACTIVE_CLAIM_REFUSED")
        self.assertIs(denied["root_native_accepted"],False)
        self.assertEqual(denied["authority_effect"],"NONE")
        self.assertEqual(before,self.census())
        with closing(sqlite3.connect(self.consumer.runtime.db)) as con:
            self.assertEqual(con.execute("SELECT status FROM work WHERE task_id=?",(second,)).fetchone()[0],"PENDING")

    def test_02_mapped_worker_invalid_label_refused(self):
        task=self.submit("badworker")
        before=self.census()
        with self.assertRaisesRegex(CustodyRefused,"OWNER_LOCAL_WORKER_LABEL_INVALID"):
            self.claim(task,worker_labels={task:"INVALID WORKER WITH SPACES"})
        self.assertEqual(before,self.census())

    def test_03_mapped_session_invalid_label_refused(self):
        task=self.submit("badsession")
        before=self.census()
        with self.assertRaisesRegex(CustodyRefused,"OWNER_LOCAL_WORKER_LABEL_INVALID"):
            self.claim(task,session_labels={task:"INVALID SESSION WITH SPACES"})
        self.assertEqual(before,self.census())

    def test_04_lowercase_mapped_session_refused(self):
        task=self.submit("casefold")
        with self.assertRaisesRegex(CustodyRefused,"OWNER_LOCAL_WORKER_LABEL_INVALID"):
            self.claim(task,session_labels={task:"session_shared"})
        self.assertEqual(self.census()[0],0)

    def test_05_mapped_worker_integer_refused(self):
        task=self.submit("invalidtype")
        with self.assertRaisesRegex(CustodyRefused,"OWNER_LOCAL_WORKER_LABEL_INVALID"):
            self.claim(task,worker_labels={task:42})
        self.assertEqual(self.census()[0],0)

    def test_06_two_independent_mapped_sessions_can_reserve_distinct_tasks(self):
        first=self.submit("left");second=self.submit("right")
        a=self.claim(first,worker="WORKER_A",session="SESSION_1",
                     session_labels={first:"SESSION_LEFT"},worker_labels={first:"WORKER_LEFT"})
        b=self.claim(second,worker="WORKER_B",session="SESSION_2",
                     session_labels={second:"SESSION_RIGHT"},worker_labels={second:"WORKER_RIGHT"})
        self.assertEqual(a["status"],b["status"])
        self.assertEqual(a["status"],"RESERVED")
        self.assertEqual(self.census()[0],2)
        self.assertNotEqual(a["session_label"],b["session_label"])
        self.assertFalse(a["root_native_accepted"] or b["root_native_accepted"])

    def test_07_duplicate_survives_cold_reopen(self):
        first=self.submit("coldone");second=self.submit("coldtwo")
        a=self.claim(first,session_labels={first:"SESSION_PERSIST"})
        self.assertEqual(a["status"],"RESERVED")
        reentry=RootCustodyRuntime(self.state)
        denied=reentry.claim_next(
            worker_label="WORKER_NEW",session_label="SESSION_NEW",
            allowed_task_ids={second},session_labels={second:"SESSION_PERSIST"})
        self.assertEqual(denied["status"],"WORKER_SESSION_ACTIVE_CLAIM_REFUSED")
        self.assertEqual(self.census()[0],1)

    def test_08_effecting_claim_keeps_mapped_session_fence(self):
        first=self.submit("effectfirst");second=self.submit("effectsecond")
        a=self.claim(first,session_labels={first:"SESSION_FENCED"})
        self.assertEqual(a["status"],"RESERVED")
        with self.assertRaisesRegex(CustodyRefused,"INTERRUPTED_AFTER_FENCE_PENDING_OWNER_RECONCILIATION"):
            self.consumer.runtime.execute_claim(
                a,self.consumer.effect_workspace,inject_failure="AFTER_FENCE_BEFORE_EFFECT")
        denied=self.claim(second,worker="WORKER_B",session="SESSION_B",
                          session_labels={second:"SESSION_FENCED"})
        self.assertEqual(denied["status"],"WORKER_SESSION_ACTIVE_CLAIM_REFUSED")
        self.assertEqual(self.census()[0],1)

    def test_09_completed_session_can_be_reused_only_after_receipt(self):
        first=self.submit("donefirst");second=self.submit("donesecond")
        a=self.claim(first,session_labels={first:"SESSION_REUSE"})
        result=self.consumer.runtime.execute_claim(a,self.consumer.effect_workspace)
        self.assertEqual(result["status"],"OWNER_LOCAL_CLAIM_EFFECT_COMPLETE")
        b=self.claim(second,worker="WORKER_B",session="SESSION_B",
                     session_labels={second:"SESSION_REUSE"})
        self.assertEqual(b["status"],"RESERVED")
        self.assertEqual(self.census()[0],1)

    def test_10_unique_partial_index_still_enforces_no_double_active(self):
        task=self.submit("indexone")
        a=self.claim(task,session_labels={task:"SESSION_INDEX"})
        self.assertEqual(a["status"],"RESERVED")
        with closing(sqlite3.connect(self.consumer.runtime.db)) as con:
            rows=con.execute("PRAGMA index_list('root_owner_claims')").fetchall()
            self.assertTrue(any(x[1]=="uq_root_owner_active_claim_per_session" and x[2] for x in rows))
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE root_owner_claims SET session_label='SESSION_INDEX' WHERE claim_id='NON_EXISTENT'")
                con.execute("INSERT INTO root_owner_claims(claim_id,task_id,generation,mission_id,worker_label,session_label,token_sha256,source_plan_sha256,effect_scope,status,owner_local_only) VALUES (?,?,?,?,?,?,?,?,?,'RESERVED',1)",
                    ("FAKE_CLAIM","FAKE_TASK","TEST_GENERATION","ROOT_MISSION:PRIMARY",
                     "WORKER_FAKE","SESSION_INDEX","A"*64,"B"*64,"root-cycle/index2.txt"))
            con.rollback()
        self.assertEqual(self.census()[0],1)

    def test_11_default_session_repeat_is_refused(self):
        first=self.submit("defaultone");second=self.submit("defaulttwo")
        self.assertEqual(self.claim(first)["status"],"RESERVED")
        denied=self.claim(second,worker="WORKER_B",session="SESSION_A")
        self.assertEqual(denied["status"],"WORKER_SESSION_ACTIVE_CLAIM_REFUSED")
        self.assertEqual(self.census()[0],1)

if __name__=="__main__":unittest.main(verbosity=2)
