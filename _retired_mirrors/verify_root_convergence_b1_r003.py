"""Independent source-verified Root Sovereign Convergence proof-obligation verifier.

Owner-local noncanonical check; no Root, PB or vendor runtime mutation.
"""
from __future__ import annotations
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path

BASE = Path("C:/Users/iamhu/Documents/ChatGPT/Root Brain/work")
MODEL = BASE / "ROOT_SOVEREIGN_CONVERGENCE_CRITICAL_PATH_R003_B1_INTEGRATED_20261029.json"
REPORT = BASE / "ROOT_SOVEREIGN_CONVERGENCE_CRITICAL_PATH_R003_B1_INTEGRATED_20261029.md"
RECEIPT = BASE / "ROOT_SOVEREIGN_CONVERGENCE_CRITICAL_PATH_VERIFICATION_R003_B1_INTEGRATED_20261029.json"

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()

def require(ok: bool, reason: str) -> None:
    if not ok:
        raise AssertionError(reason)

def root_gate(model: dict) -> None:
    r = model["root_observation"]
    require(r["status"] == "LOCAL_GENESIS_RECORDED_BOUNDED", "ROOT_STATUS_PROMOTED")
    require(r["control_plane_effect"] == "READ_ONLY", "ROOT_EFFECT_PROMOTED")
    require(r["authority_effect"] == "NONE", "ROOT_AUTHORITY_PROMOTED")
    require(r["cryptographic_root_native_currentness"] == "NOT_ESTABLISHED", "ROOT_CURRENTNESS_PROMOTED")
    require(r["continuity_match"] is True, "ROOT_CONTINUITY_UNVERIFIED")
    require(r["independent_issuer_custody_verified"] is False, "FAKE_ISSUER")
    require(r["monotonic_witness_verified"] is False, "FAKE_WITNESS")
    require(r["registrar_adopted"] is False, "FAKE_REGISTRAR")
    require(r["human_gate_now"] == "NONE", "UNSUPPORTED_HUMAN_GATE")
    require(model["live_transport_observation"]["remote_authenticated_root_mcp"] is False, "REMOTE_ROOT_PROMOTED")
    require(model["release_rules"]["pb_I1"] == "HOLD_NOT_RELEASE_READY", "PB_PRODUCT_RELEASE_PREMATURE")
    require(model["release_rules"]["desktop_commander_retirement"] == "NO_GO_FORMAL_0_OF_29", "VENDOR_PARITY_PREMATURE")
    require(model["release_rules"]["r008"] == "UNKNOWN_NOT_EMPTY", "R008_MISCLASSIFIED")
    require(model["release_rules"]["hyperfabric_trading"] == "PAPER_ONLY_NO_LIVE_SIGNING", "TRADING_PREMATURE")
    require(model["release_rules"]["root_native_delegation"] == "NO_EFFECT", "ROOT_DELEGATION_PREMATURE")
    require(model["release_rules"]["human_gate_currently_actionable"] is False, "HUMAN_GATE_MISCLASSIFIED")
    for effect, value in model["effects"].items():
        require(value is False, "ILLICIT_EFFECT_" + effect)
    require(model["classification"] == "OWNER_LOCAL_NONCANONICAL_READ_ONLY_DEPENDENCY_ANALYSIS", "WRONG_CLASSIFICATION")

def source_gate(model: dict, check_files: bool = True) -> None:
    sources = model["source_manifest"]
    require(len(sources) == 26, "WRONG_SOURCE_COUNT")
    require(len({x["id"] for x in sources}) == len(sources), "DUPLICATE_SOURCE_ID")
    require(len({x["filename"] for x in sources}) == len(sources), "DUPLICATE_SOURCE_FILE")
    for s in sources:
        name = s["filename"]
        path = Path(s["path"])
        require(path.parent == BASE or (s["id"] in ("S24","S25") and path.parent == BASE / "PB_BROWSER_SOURCE_COMPANION_B1_R003_TIMESTAMP_GATED"), "SOURCE_OUTSIDE_BOUNDED_ROOT_" + s["id"])
        require(path.resolve().is_relative_to(BASE.resolve()), "SOURCE_ESCAPES_ROOT_" + s["id"])
        require(path.name == name and len(s["sha256"]) == 64, "SOURCE_ENTRY_INVALID_" + s["id"])
        require(s["scope"] == "OWNER_LOCAL_SOURCE_EVIDENCE_ONLY", "SOURCE_AUTHORITY_PROMOTED_" + s["id"])
        if check_files:
            require(path.is_file(), "SOURCE_MISSING_" + s["id"])
            contents = path.read_bytes()
            require(digest(contents) == s["sha256"], "SOURCE_HASH_MISMATCH_" + s["id"])
            if name.endswith(".json"):
                json.loads(contents.decode("utf-8-sig"))

def gate_graph(model: dict) -> tuple[list[str], dict[str, int]]:
    gates = model["gates"]
    require(len(gates) == 23, "WRONG_GATE_COUNT")
    ids = [x["id"] for x in gates]
    require(len(set(ids)) == len(ids), "DUPLICATE_GATE_ID")
    require(len(model["portfolio_snapshot"]) == 12, "PORTFOLIO_INCOMPLETE")
    refs = {x["id"] for x in model["source_manifest"]}
    by_id = {g["id"]:g for g in gates}
    for g in gates:
        require(g["evidence_sources"] and all(s in refs for s in g["evidence_sources"]), "INVALID_EVIDENCE_" + g["id"])
        require(g["acceptance_proof"] and g["negative_test"] and g["next_bounded_work"], "MISSING_PROOF_OBLIGATION_" + g["id"])
        for dep in g["hard_dependencies"]:
            require(dep in by_id and dep != g["id"], "UNKNOWN_OR_SELF_DEPENDENCY_" + g["id"])
    require(by_id["ROOT_NATIVE_CURRENTNESS"]["status"] == "NOT_ESTABLISHED", "NATIVE_CURRENTNESS_FAKE")
    require(by_id["PB_R008_PENDING"]["status"] == "UNKNOWN_SOURCE_CURRENTNESS", "R008_SOURCE_MISLABEL")
    require(by_id["DEVICE_PARITY_29"]["status"] == "NOT_ACCEPTED_0_OF_29", "DEVICE_PARITY_PROMOTED")
    require(by_id["PB_I1_RELEASE"]["status"] == "HOLD_NOT_RELEASE_READY", "PRODUCT_RELEASE_PROMOTED")
    require(by_id["PB_CURRENT_ATTACHMENT"]["status"] == "UNKNOWN_UNQUALIFIED", "PB_RUNTIME_PROMOTED")
    require(by_id["H1_SECOND_HOST"]["status"] == "BLOCKED_HOST_UNAVAILABLE", "SECOND_HOST_PREMATURE")
    require(by_id["H1_SECOND_HOST"]["hard_dependencies"] == [], "H1_WRONGLY_DEPENDS_ON_FULL_CHAT_CENSUS")
    b1=model["browser_integration"]
    require(b1["classification"]=="THIN_ADAPTER_NOT_ROOT_CONSTITUENT_OR_TRUST_KERNEL", "B1_WRONG_RESIDENCY")
    require(b1["status"]=="SOURCE_POLICY_PASS_RUNTIME_SUCCESSOR_UNKNOWN", "B1_STATUS_UPGRADED")
    require(b1["review_local_state"]=="LOCAL_UI_REVIEWED_QUARANTINED", "B1_BAD_REVIEW_STATE")
    require(b1["authenticated_human_principal"] is False, "B1_FORGED_HUMAN_APPROVAL")
    require(b1["pb_exchange_admission"] is False, "B1_FALSE_ADMISSION")
    require(b1["root_authority_effect"]=="NONE", "B1_ROOT_EFFECT")
    require(b1["new_browser_profile"] is False and b1["new_host_permissions"] is False, "B1_NEW_BROWSER_EFFECT")
    require(b1["latest_source_chrome_runtime"]=="NOT_TESTED", "B1_FALSE_CHROME_ACCEPTANCE")
    require(b1["native_right_click_ui"]=="UNKNOWN_NOT_TESTED", "B1_FALSE_CONTEXT_MENU_ACCEPTANCE")
    require(b1["critical_path_graph_edges_added"]==0, "B1_IMPLICIT_DEPENDENCY")
    require(b1["source_case_count"]==14, "B1_SOURCE_CASE_CLAIM")
    require(by_id["BROWSER_B1"]["status"]=="R005_SOURCE_REVIEW_GATED_UPDATED_CHROME_RUNTIME_UNKNOWN", "B1_GATE_STATUS")
    require({"S23","S24","S25","S26"}.issubset(set(by_id["BROWSER_B1"]["evidence_sources"])), "B1_EVIDENCE_MISSING")
    require(all("BROWSER_B1" not in g["hard_dependencies"] for g in gates), "B1_FALSE_ROOT_DEPENDENCY")

    graph={x["id"]:set(x["hard_dependencies"]) for x in gates}
    visited, visiting=set(), set()
    ordered=[]
    def walk(x: str) -> None:
        require(x not in visiting,"CYCLIC_DEPENDENCY")
        if x in visited: return
        visiting.add(x)
        for dep in sorted(graph[x]):
            walk(dep)
        visiting.remove(x)
        visited.add(x)
        ordered.append(x)
    for id in ids: walk(id)
    def descendants(x: str) -> int:
        result=set()
        def visit(node: str):
            for other, deps in graph.items():
                if node in deps and other not in result:
                    result.add(other)
                    visit(other)
        visit(x)
        return len(result)
    for row in model["leverage_rank"]:
        require(row["reachable_downstream_gate_count"]==descendants(row["id"]),"LEVERAGE_CALC_MISMATCH_"+row["id"])
    for c in model["critical_cut_sets"]:
        require(c["cut"] and all(x in by_id for x in c["cut"]), "CUT_WITH_UNKNOWN_GATE")
    require(len(model["critical_cut_sets"])==4, "WRONG_CUT_SET_COUNT")
    return ordered,{id:descendants(id) for id in ids}

def report_gate(model: dict) -> None:
    text=REPORT.read_text(encoding="utf-8-sig")
    require("Critical-Path Convergence Review R003" in text, "REPORT_MISMATCH")
    require("proof-dependency DAG" in text and "**not** a measured schedule" in text, "CPM_OVERCLAIM")
    require("29" in text and "0/29" in text, "PARITY_MISSING")
    for g in model["gates"]:
        require(chr(96)+g["id"]+chr(96) in text, "GATE_UNRENDERED_"+g["id"])
    for s in model["source_manifest"]:
        require(s["filename"] in text and s["sha256"] in text, "SOURCE_UNRENDERED_"+s["id"])

def validate(model: dict, check_files=True, check_report=True) -> tuple[list[str],dict[str,int]]:
    require(model["schema"] == "ROOT_SOVEREIGN_CONVERGENCE_CRITICAL_PATH_REVIEW_R003_B1_INTEGRATED", "R002_SCHEMA_REQUIRED")
    root_gate(model)
    source_gate(model,check_files)
    ordered,leverage=gate_graph(model)
    if check_report: report_gate(model)
    return ordered,leverage

def reject_mutation(name: str, model: dict, mutation: callable, check_files=True) -> None:
    altered=copy.deepcopy(model)
    mutation(altered)
    try:
        validate(altered,check_files,check_report=False)
    except (AssertionError,ValueError,KeyError):
        return
    raise AssertionError("NEGATIVE_ACCEPTED_"+name)

def main() -> int:
    require(MODEL.is_file() and REPORT.is_file(), "OUTPUT_ABSENT")
    require(not RECEIPT.exists(), "VERIFICATION_RECEIPT_ALREADY_EXISTS")
    model=json.loads(MODEL.read_text(encoding="utf-8-sig"))
    import subprocess
    ext=BASE/"PB_BROWSER_SOURCE_COMPANION_B1_R003_TIMESTAMP_GATED"
    chk=json.loads((BASE/"ROOT_PROJECT_CHECKPOINT_BROWSER_SOURCE_COMPANION_B1_R005_TIMESTAMP_GATED_20261029.json").read_text(encoding="utf-8-sig"))
    assert chk["successor_verification"]["assertions_completed"]==14, "R005_SCOPE_MISMATCH"
    assert chk["pb_exchange_intake"]["status"]=="SOURCE_BOUND_DESIGN_ONLY","R005_PB_ADMISSION_FAKED"
    assert chk["review_authority_boundary"]["authenticated_human_principal_approval"]=="NOT_ESTABLISHED","R005_PRINCIPAL_FAKED"
    assert chk["runtime_disposition"]["chrome_runtime_retest"]=="NOT_RUN","R005_FALSE_CHROME_RUN"
    assert chk["runtime_disposition"]["new_browser_profile_created"] is False,"R005_FALSE_PROFILE"
    for filename,expected_sha in chk["source_lineage"]["successor_source_sha256"].items():
        assert digest((ext/filename).read_bytes())==expected_sha, "R005_SOURCE_HASH_MISMATCH_"+filename
    run=subprocess.run(["node",str(ext/"test_review_policy.mjs")],capture_output=True,text=True,timeout=20,check=False)
    assert run.returncode==0,"R005_NODE_POLICY_FAILED"
    behavior=json.loads(run.stdout)
    assert behavior["status"]=="PASS" and len(behavior["negative_checks"])==14,"R005_NODE_CASES_MISMATCH"
    assert behavior["negative_checks"]["reviewed_export"]=="ALLOWED_WITH_SEPARATE_LOCAL_UI_ANNOTATION","R005_VALID_CASE_MISSING"

    ordered,leverage=validate(model)
    tests=[
        ("source_sha_mismatch",lambda x:x["source_manifest"][0].__setitem__("sha256","0"*64),True),
        ("root_currentness_forge",lambda x:x["root_observation"].__setitem__("cryptographic_root_native_currentness","CURRENT"),False),
        ("cycle",lambda x:next(g for g in x["gates"] if g["id"]=="M001_BASELINE")["hard_dependencies"].append("ROOT_NATIVE_CURRENTNESS"),False),
        ("r008_empty",lambda x:next(g for g in x["gates"] if g["id"]=="PB_R008_PENDING").__setitem__("status","EMPTY"),False),
        ("vendor_parity_forge",lambda x:next(g for g in x["gates"] if g["id"]=="DEVICE_PARITY_29").__setitem__("status","ACCEPTED_29_OF_29"),False),
        ("pb_product_release_forge",lambda x:x["release_rules"].__setitem__("pb_I1","RELEASE_READY"),False),
        ("protected_effect_forge",lambda x:x["effects"].__setitem__("root_store_mutated",True),False),
        ("wrong_evidence_ref",lambda x:next(g for g in x["gates"] if g["id"]=="PB_R008_PENDING")["evidence_sources"].append("S999"),False),
        ("live_trading_forge",lambda x:x["release_rules"].__setitem__("hyperfabric_trading","ACTIVE_LIVE"),False),
        ("fake_second_host",lambda x:next(g for g in x["gates"] if g["id"]=="H1_SECOND_HOST").__setitem__("status","HOST_QUALIFIED"),False),
        ("h1_false_custody_dependency",lambda x:next(g for g in x["gates"] if g["id"]=="H1_SECOND_HOST")["hard_dependencies"].append("SOURCE_CUSTODY"),False),
        ("b1_false_chrome_runtime",lambda x:x["browser_integration"].__setitem__("latest_source_chrome_runtime","PASS"),False),
        ("b1_false_principal",lambda x:x["browser_integration"].__setitem__("authenticated_human_principal",True),False),
        ("b1_false_pb_admission",lambda x:x["browser_integration"].__setitem__("pb_exchange_admission",True),False),
        ("b1_false_root_dependency",lambda x:next(g for g in x["gates"] if g["id"]=="ROOT_NATIVE_CURRENTNESS")["hard_dependencies"].append("BROWSER_B1"),False),
        ("b1_false_browser_permission",lambda x:x["browser_integration"].__setitem__("new_host_permissions",True),False),

    ]
    for name,mutator,real_hash_test in tests:
        reject_mutation(name,model,mutator,check_files=real_hash_test)
    r={
        "schema":"ROOT_SOVEREIGN_CONVERGENCE_CRITICAL_PATH_VERIFICATION_R003_B1_INTEGRATED",
        "classification":"OWNER_LOCAL_NONCANONICAL_COLD_PROCESS_VERIFY",
        "observed_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "status":"PASS_SOURCE_BOUND_GRAPH_AND_GATES",
        "sources_verified":len(model["source_manifest"]),
        "gates_verified":len(model["gates"]),
        "portfolio_domains":len(model["portfolio_snapshot"]),
        "cut_sets":len(model["critical_cut_sets"]),
        "negative_injection_checks":len(tests),
        "negative_injection_names":[t[0] for t in tests],
        "topological_gate_order":ordered,
        "blocked_leverage_order":model["leverage_rank"][:8],
        "source_manifest_digest":digest(json.dumps(model["source_manifest"],sort_keys=True,separators=(",",":")).encode("utf-8")),
        "artifacts":{
           MODEL.name:digest(MODEL.read_bytes()),
           REPORT.name:digest(REPORT.read_bytes()),
           Path(__file__).name:digest(Path(__file__).read_bytes()),
        },
        "root_currentness":"NOT_ESTABLISHED",
        "root_authority":"NONE",
        "protected_root_mutation":False,
        "pb_runtime_attachment":"UNKNOWN_NOT_OBSERVED",
        "formal_vendor_parity":"0/29_NOT_ACCEPTED",
        "rollback":"Remove only the additive critical-path report, model, verifier and receipt; preserve all original sources and protected state"
    }
    RECEIPT.write_text(json.dumps(r,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({k:r[k] for k in ["status","sources_verified","gates_verified","portfolio_domains","cut_sets","negative_injection_checks"]}))
    print("ROOT_RISK_CUTS="+",".join(c["id"] for c in model["critical_cut_sets"]))
    print("MODEL_SHA256="+r["artifacts"][MODEL.name])
    print("REPORT_SHA256="+r["artifacts"][REPORT.name])
    return 0

if __name__=="__main__":
    raise SystemExit(main())
