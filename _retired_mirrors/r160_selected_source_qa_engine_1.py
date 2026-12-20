"""R160 exact-source QA on the EXISTING R007 scheduled task, no new scheduler.

This is owner-local source verification, NOT M001 native authorization.
Preflight leaves selected source unchanged. Run accepts only the exact R159
selected Git commit, verifies a separately checked-out source tree and
the seven historical evidence fixtures, executes actual pytest once and
publishes a cold-verifiable receipt. No cloud API credentials are forwarded.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
SELECTED = WORK / "ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105"
QA = HERE / "R161_REVIEWED_QA_WORKTREE"
CHECKPOINT = WORK / "ROOT_PB_C04_SELECTED_SOURCE_CONVERGENCE_20261109_M8Q2" / "R159_FINAL_SOURCE_EFFECT_QA_CHECKPOINT.json"
GIT = Path(r"C:\Program Files\Git\cmd\git.exe")
PY = Path(r"C:\Python312\python.exe")
BEFORE = "9cb3f145a666d185760c8770c5019eb6f8197ef1"
TARGET = "cecef1d06a437c3a796144334487b76b555dab6c"
TREE = "5ed8403327e49a759a826dfad96fcc7bcb8b6429"
BRANCH = "codex/r073-root-first-constituent-boundary"
TRACKED = 283
R159_CHECKPOINT_SHA = "E27789264BC9BA5C62E85025D7E1C5829E13FA0332C16D28641D580772C24A64"
SHA_PINS = {
    "scripts/r001_c04_causal_release_preflight.py": "250AC6092A847F1F483CA33287E5DDFDA5B99E46E03A600ED612699DFEC4751E",
    "src/root_global_convergence_directory_r001.py": "699B4ECA9ED40749EBB95F7819BF21B836BAE9868A9DDA0D20CD280A32EF0BAE",
    "src/root_fabrica_source_baton_r006.py": "62A0F588A796E4E54D65C785FB2B66CC44082D289811A2436A8A75184D5941DA",
    "src/root_pb_c04_q1_directory_r159.py": "8CD5D56662AC0439D43E9E94B16D93D574B9976BBC8ABBBC44B412E7660DBB09",
    "scripts/r159_directory_observation.py": "783BCAD39695D5B6DD9592B0205EC11B36B5275D515DBCBD94F01416A37C193C",
    "tests/test_r159_actual_pulse_directory_join.py": "51F17BD0D5EDB6BE2DD8A05915ECFC1A6C41C91EA3584061D771694EADE3D364",
}
FIXTURES = {
    "data/frozen/R002.json": "2A8DBAF8FB3F7656A08EA2F718D7E336E87EEC1AB246507C62DFDDBFC4C186D1",
    "data/frozen/R006.json": "7E6DDCB4EC3CAD27D8A2B96E7B9301A3F696FD417EC558F0C09F46C2707BBA5B",
    "data/frozen/R022.json": "81FB4DC941A0E056AE9282B6B7B97B1BC8EC5340F8FFE27BBAF86F69266F4F5E",
    "data/frozen/R028.json": "641911DA6915ED2AA17379A162B164ED8C3CA3BD98DAE26C3CD2DC03933DC95A",
    "data/frozen/R036_CROSSWALK.json": "A4454B7CC9BE02790F67579E9C31F04AA2C83803439CEFD97B473F0349E9E992",
    "data/frozen/R036_RELEASE.json": "7AAFD08347943BEA44411FB9CAEBC90310BA00662D1DD0D394FB3F7A6ACA48DA",
    "data/native/R003_P3_NATIVE_READ_ONLY_OBSERVATION.json": "EB7B7CF4CD43280643355B85C45056A2008831A435438B9264C7C180781B4A79",
}
# Above R036 crosswalk pin is independently verified at preflight, never
# guessed from a prior receipt. A mismatch fails before any selected effect.
MCP = Path(r"C:\Users\iamhu\AppData\Local\RootBrainTunnel\releases\root-mcp-v041-r018-49b2286-35tool\server\root_mcp_stdio.py")
MCP_SHA = "D417F5E5513E055C2E7FE5626B89420503013F997BF092BA43886079A0FBDB3F"
PROFILE = Path(r"C:\Users\iamhu\Documents\Codex\2026-10-24\ROOT_M038_PERMANENT_TUNNEL_BINDING_ISOLATED\original-root-brain.yaml")
PROFILE_SHA = "808F1B2B561BD007A7F7DC0A15705B4C9AF4AD471E6C6C6F2E8E310104C445C1"
LOCK = HERE / "R160_QA_RUN.lock"
LAST = HERE / "R160_LATEST_CURRENT_SOURCE_QA.json"
RECEIPTS = HERE / "qa_receipts"
LOGS = HERE / "qa_logs"

def require(v: bool, reason: str) -> None:
    if not v:
        raise RuntimeError(reason)

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest().upper()

def digest(p: Path) -> str:
    return sha(p.read_bytes())

def regular(p: Path) -> bool:
    if not p.is_file() or p.is_symlink():
        return False
    return not bool(getattr(p.lstat(), "st_file_attributes", 0) &
                    getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

def command(args, *, timeout=45, cwd=None, env=None):
    return subprocess.run(args, capture_output=True, text=True,
        encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        check=False, timeout=timeout, cwd=cwd, env=env)

def git(path: Path, *args: str) -> str:
    p = command([str(GIT), "-C", str(path), *args], timeout=45)
    require(p.returncode == 0, "R160_GIT_" + "_".join(args[:2]) + "_REFUSED")
    return p.stdout.strip()

def validate(*, selected_required: bool) -> dict:
    require(sys.platform == "win32" and GIT.is_file() and PY.is_file(),
            "R160_OWNER_WINDOWS_AND_TOOLS_REQUIRED")
    for p, pin in ((MCP,MCP_SHA),(PROFILE,PROFILE_SHA),(CHECKPOINT,R159_CHECKPOINT_SHA)):
        require(regular(p) and digest(p) == pin, "R160_SELECTED_SOURCE_UPSTREAM_PIN_DRIFT:" + p.name)
    qa_head = git(QA, "rev-parse", "HEAD")
    qa_tree = git(QA, "rev-parse", "HEAD^{tree}")
    qa_clean = git(QA, "status", "--porcelain=v1", "--untracked-files=no")
    qa_count = len(git(QA, "ls-files").splitlines())
    require(qa_head == TARGET and qa_tree == TREE and not qa_clean
            and qa_count == TRACKED, "R160_QA_SEPARATE_SOURCE_TREE_UNQUALIFIED")
    selected_head = git(SELECTED, "rev-parse", "HEAD")
    selected_tree = git(SELECTED, "rev-parse", "HEAD^{tree}")
    selected_branch = git(SELECTED, "branch", "--show-current")
    selected_clean = git(SELECTED, "status", "--porcelain=v1", "--untracked-files=no")
    require(selected_branch == BRANCH and not selected_clean,
            "R160_SELECTED_SOURCE_DIRTY_OR_BRANCH_CHANGED")
    if selected_required:
        require(selected_head == TARGET and selected_tree == TREE,
                "R160_SELECTED_SOURCE_NOT_TARGET_COMMIT")
    else:
        require(selected_head in (BEFORE, TARGET),
                "R160_SELECTED_SOURCE_NOT_REVIEWED_PREDECESSOR_OR_TARGET")
        if selected_head == TARGET:
            require(selected_tree == TREE, "R160_SELECTED_SOURCE_TREE_MISMATCH")
    for rel,pin in SHA_PINS.items():
        p = QA / rel
        require(regular(p) and digest(p) == pin,
                "R160_QA_SOURCE_BYTE_PIN_CHANGED:" + rel)
        if selected_head == TARGET:
            target = SELECTED / rel
            require(regular(target) and
                    target.read_bytes().replace(b"\r\n",b"\n") ==
                        p.read_bytes().replace(b"\r\n",b"\n"),
                    "R160_SELECTED_SOURCE_BYTES_DIVERGED:" + rel)
    for rel,pin in FIXTURES.items():
        for tree in (QA, SELECTED):
            p = tree / rel
            require(regular(p) and digest(p) == pin,
                    "R160_PRIVATE_EVIDENCE_PIN_INVALID:" + rel)
    require(git(QA,"rev-parse","HEAD")==qa_head
            and git(SELECTED,"rev-parse","HEAD")==selected_head
            and not git(QA,"status","--porcelain=v1","--untracked-files=no")
            and not git(SELECTED,"status","--porcelain=v1","--untracked-files=no"),
            "R160_SELECTED_OR_QA_SOURCE_CHANGED_DURING_PREFLIGHT")
    return {
        "schema":"BG_ROOT_R160_SELECTED_SOURCE_PREFLIGHT_V1",
        "status":"PASS_R160_SOURCE_CURRENT_EXACT" if selected_required
                 else "PASS_R160_CANDIDATE_QUALIFIED_PRE_ADOPTION",
        "candidate":TARGET,"tree":TREE,"selected_head":selected_head,
        "selected_tree":selected_tree,"tracked_files":TRACKED,
        "fixture_count":len(FIXTURES),
        "root_native_accepted":False,"authority_effect":"NONE",
    }

def safe_env() -> dict:
    names = {"SYSTEMROOT","WINDIR","COMSPEC","PATH","USERPROFILE","LOCALAPPDATA",
       "APPDATA","TEMP","TMP","PROGRAMDATA","HOMEDRIVE","HOMEPATH","PUBLIC"}
    env = {k:v for k,v in os.environ.items() if k.upper() in names}
    env.update({"PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1",
                "PYTEST_ADDOPTS":"-p no:cacheprovider","GIT_TERMINAL_PROMPT":"0"})
    return env

def run() -> dict:
    with LOCK.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("R160_SELECTED_QA_ALREADY_RUNNING") from exc
        try:
            initial = validate(selected_required=True)
            started = datetime.now(timezone.utc).isoformat()
            test = command([str(PY), "-B","-m","pytest","-q",
                            "-p","no:cacheprovider","tests"],
                           cwd=str(QA),env=safe_env(),timeout=360)
            try:
                post = validate(selected_required=True)
                stable = post["selected_head"]==initial["selected_head"]
            except (RuntimeError, OSError, KeyError):
                stable = False
            counts = {}
            for word in ("passed","failed","errors","skipped"):
                match = re.findall(r"(\d+)\s+"+word+r"\b",test.stdout)
                if match: counts[word]=int(match[-1])
            passed = (test.returncode == 0 and counts.get("passed",0)>=636
                      and "failed" not in counts and "errors" not in counts
                      and stable)
            ident=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            RECEIPTS.mkdir(exist_ok=True)
            LOGS.mkdir(exist_ok=True)
            log=LOGS / ("R160_SELECTED_SOURCE_QA_"+ident+".log")
            rawlog=("STDOUT\n"+test.stdout+"\nSTDERR\n"+test.stderr).encode("utf-8")
            with log.open("xb") as f:
                f.write(rawlog); f.flush(); os.fsync(f.fileno())
            require(digest(log)==sha(rawlog),"R160_QA_LOG_NOT_PERSISTED")
            receipt={
                "schema":"BG_ROOT_R160_SELECTED_SOURCE_PERSISTED_QA_RECEIPT_V1",
                "status":"PASS_CURRENT_SELECTED_HEAD_FULL_QA_REEXECUTED" if passed
                         else "HOLD_CURRENT_HEAD_REGRESSION_OR_SOURCE_DRIFT",
                "selected_head":TARGET,"tested_tree":TREE,
                "separate_qa_tree":git(QA,"rev-parse","HEAD^{tree}"),
                "test_exit":test.returncode,"counts":counts,
                "test_started_at_utc":started,
                "test_ended_at_utc":datetime.now(timezone.utc).isoformat(),
                "selected_source_stable_posttest":stable,
                "log_path":str(log),"log_sha256":sha(rawlog),
                "root_native_accepted":False,"authority_effect":"NONE",
                "production_mcp_release_adopted":False,
                "pb_protected_effects":0,
            }
            rec=RECEIPTS / ("R160_QA_"+ident+".json")
            rawrec=(json.dumps(receipt,sort_keys=True,indent=2)+"\n").encode()
            with rec.open("xb") as f:
                f.write(rawrec);f.flush();os.fsync(f.fileno())
            require(digest(rec)==sha(rawrec),"R160_QA_RECEIPT_NOT_DURABLE")
            pointer={
                "schema":"BG_ROOT_R160_QA_LAST_POINTER_V1",
                "status":receipt["status"],"selected_head":TARGET,
                "tested_tree":TREE,
                "receipt_path":str(rec),"receipt_sha256":sha(rawrec),
                "log_sha256":sha(rawlog),
                "test_ended_at_utc":receipt["test_ended_at_utc"],
                "root_native_accepted":False,"authority_effect":"NONE"
            }
            payload=(json.dumps(pointer,sort_keys=True,indent=2)+"\n").encode()
            with tempfile.NamedTemporaryFile(mode="wb",dir=HERE,delete=False,
                prefix="R160_PENDING_POINTER_",suffix=".json") as h:
                temp=Path(h.name);h.write(payload);h.flush();os.fsync(h.fileno())
            os.replace(temp,LAST)
            require(LAST.read_bytes()==payload, "R160_QA_POINTER_COLD_READBACK_FAILED")
            return {
                "status":receipt["status"],"tested_head":TARGET,
                "tests_passed":counts.get("passed",0),
                "receipt_sha256":sha(rawrec),"receipt_path":str(rec),
                "root_native_accepted":False,"authority_effect":"NONE"
            }
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__ == "__main__":
    try:
        require(sys.argv[1:] in (["preflight"],["run"]), "R160_MODE_ONLY_PRECHECK_OR_RUN")
        result = validate(selected_required=False) if sys.argv[1]=="preflight" else run()
        print(json.dumps(result,sort_keys=True))
        sys.exit(0 if not result["status"].startswith("HOLD") else 2)
    except Exception as e:
        print(json.dumps({"status":"R160_REFUSED",
                          "reason":type(e).__name__+":"+str(e)[:250],
                          "authority_effect":"NONE","root_native_accepted":False},
                          sort_keys=True))
        sys.exit(2)
