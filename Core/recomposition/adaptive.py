"""Adaptive criteria: the system's own power to add, evaluate, and retire
godmode criteria without editing godmode.py.

A criterion is a row in an append-only ledger (engine_state/criteria_adaptive.jsonl):
    {"kind": "criterion", "id", "question", "probe", "params", "basis", "rev", "fingerprint"}

The probe is a name from PROBES below -- small, read-only checks that already
live inside the software. No free-form code is stored or executed, so adding a
criterion cannot widen the trust boundary: it only composes an existing check
into a new question. Every row is fingerprinted; a revision keeps the old row.

The evaluator is godmode.evaluate: it reads active criteria at import time into
godmode.CRITERIA and evaluates them alongside the owner's core benchmark. The
adaptive_criteria criterion is PASS only when at least one active custom
criterion exists, all of them were evaluated this run, and the ledger verifies.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STORE_REL = "engine_state/criteria_adaptive.jsonl"
ID_RE = re.compile(r"^[a-z][a-z0-9_]{3,40}$")
STATUSES = ("PASS", "PARTIAL", "FAIL", "UNKNOWN")


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _fingerprint(row: dict) -> str:
    body = {k: v for k, v in row.items() if k != "fingerprint"}
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- probes ----
def _probe_witness_chain(repo: Path, params: dict) -> dict:
    from Core.recomposition import witness
    w = witness.anchor_status(repo_root=repo)
    ok = bool(w.get("chain_ok") and int(w.get("records") or 0) >= 1)
    return {"ok": ok, "evidence": {"chain_ok": w.get("chain_ok"), "records": w.get("records"),
                                   "anchored": w.get("anchored"), "last_seq": w.get("last_seq")}}


def _probe_lexicon_ok(repo: Path, params: dict) -> dict:
    from Core.recomposition import lexicon
    p = repo / "engine_state" / "lexicon.jsonl"
    if not p.is_file():
        return {"ok": False, "evidence": {"lexicon": "absent"}}
    v = lexicon.verify(lexicon.Store(p, create=False))
    return {"ok": bool(v.get("ok") and v.get("definitions", 0) > 0),
            "evidence": {"ok": v.get("ok"), "definitions": v.get("definitions"),
                         "edges": v.get("edges"), "tampered": len(v.get("tampered") or []),
                         "stale": len(v.get("stale") or [])}}


def _probe_suite_green(repo: Path, params: dict) -> dict:
    from Core.recomposition import suite
    st = suite.status(repo)
    return {"ok": st.get("status") == "PASS",
            "evidence": {k: st.get(k) for k in ("status", "ok", "rc", "failed", "utc")}}


def _probe_steward_converged(repo: Path, params: dict) -> dict:
    from Core.recomposition import steward
    st = steward.status(repo)
    ok = bool(st.get("present") and st.get("fresh") and st.get("converged") and st.get("ok"))
    return {"ok": ok, "evidence": {"present": st.get("present"), "fresh": st.get("fresh"),
                                   "converged": st.get("converged"),
                                   "needs": [n.get("action") for n in (st.get("needs") or [])]}}


def _probe_now_present(repo: Path, params: dict) -> dict:
    p = repo / "Knowledge" / "NOW.md"
    ok = p.is_file() and "## Verified current state" in p.read_text(encoding="utf-8", errors="replace")
    return {"ok": bool(ok), "evidence": {"path": str(p.relative_to(repo)), "present": p.is_file()}}


def _probe_self_challenge_clean(repo: Path, params: dict) -> dict:
    from Core.recomposition import self_challenge
    st = self_challenge.status()
    review = st.get("review") or {}
    ok = bool(st.get("fresh") and review.get("verdict") == "CLEAN")
    return {"ok": ok, "evidence": {"fresh": st.get("fresh"), "verdict": review.get("verdict"),
                                   "digest": st.get("digest")}}


def _probe_arbitrary_bounds_clean(repo: Path, params: dict) -> dict:
    """Monster class: arbitrary timeouts / ceilings.  Same scan as the guard test."""
    from Core import arbitrary_bounds as ab
    rep = ab.evaluate(repo)
    return {"ok": bool(rep.get("ok")),
            "evidence": {k: rep.get(k) for k in ("ok", "hits", "sites", "open_debt", "bad_reason")}
            | {"unregistered": rep.get("unregistered", [])[:10], "stale": rep.get("stale", [])[:10]}}


PROBES = {
    "witness_chain": _probe_witness_chain,
    "lexicon_ok": _probe_lexicon_ok,
    "suite_green": _probe_suite_green,
    "steward_converged": _probe_steward_converged,
    "now_present": _probe_now_present,
    "self_challenge_clean": _probe_self_challenge_clean,
    "arbitrary_bounds_clean": _probe_arbitrary_bounds_clean,
}


# ---------------------------------------------------------------- ledger ----
class AdaptiveError(ValueError):
    pass


class Store:
    """Append-only criteria ledger; latest row per id wins."""

    def __init__(self, path=None, *, create=True):
        self.path = Path(path) if path else REPO / STORE_REL
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.rows: list[dict] = []
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line:
                    try:
                        self.rows.append(json.loads(line))
                    except Exception:
                        self.rows.append({"kind": "corrupt", "raw": line[:200]})
        self.latest: dict[str, dict] = {}
        for r in self.rows:
            if r.get("kind") in ("criterion", "retire") and r.get("id"):
                self.latest[r["id"]] = r

    def append(self, row: dict) -> dict:
        row = dict(row)
        row["fingerprint"] = _fingerprint(row)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
        self.rows.append(row)
        self.latest[row["id"]] = row
        return row

    def active(self) -> list[dict]:
        return [r for r in self.latest.values()
                if r.get("kind") == "criterion" and r.get("active", True)]


def verify(store: Store) -> dict:
    tampered = []
    for r in store.rows:
        if r.get("kind") == "corrupt":
            tampered.append({"id": None, "reason": "unparseable row"})
            continue
        if r.get("fingerprint") != _fingerprint(r):
            tampered.append({"id": r.get("id"), "reason": "fingerprint mismatch"})
    active = store.active()
    return {"rows": len(store.rows), "active": len(active), "tampered": tampered,
            "ok": not tampered and len(active) >= 0,
            "ids": [r["id"] for r in active]}


def define(store: Store, cid: str, question: str, probe: str, *,
           params: dict | None = None, basis: str = "") -> dict:
    if not ID_RE.match(cid or ""):
        raise AdaptiveError("ID_INVALID: lowercase identifier 4-41 chars")
    if not isinstance(question, str) or not question.strip().endswith("?"):
        raise AdaptiveError("QUESTION_MUST_BE_A_QUESTION")
    if probe not in PROBES:
        raise AdaptiveError("PROBE_UNKNOWN: " + str(probe))
    prev = store.latest.get(cid)
    rev = 1 + int((prev or {}).get("rev", 0))
    row = {"kind": "criterion", "id": cid, "question": question.strip(), "probe": probe,
           "params": params or {}, "basis": basis, "rev": rev, "active": True}
    return store.append(row)


def retire(store: Store, cid: str, *, basis: str = "") -> dict:
    if cid not in store.latest:
        raise AdaptiveError("ID_UNKNOWN: " + cid)
    prev = store.latest[cid]
    rev = 1 + int(prev.get("rev", 0))
    return store.append({"kind": "retire", "id": cid, "rev": rev, "active": False,
                         "basis": basis})


def load(repo=None) -> list[dict]:
    p = (Path(repo) if repo else REPO) / STORE_REL
    if not p.is_file():
        return []
    try:
        return [dict(r) for r in Store(p, create=False).active()
                if r.get("probe") in PROBES]
    except Exception:
        return []


def evaluate_one(repo: Path, criterion: dict) -> dict:
    """Read-only probe evaluation; never raises."""
    cid, probe = criterion.get("id"), criterion.get("probe")
    fn = PROBES.get(probe)
    if fn is None:
        return {"id": cid, "question": criterion.get("question"), "probe": probe,
                "status": "UNKNOWN", "evidence": {"error": "probe missing"}}
    try:
        res = fn(Path(repo), criterion.get("params") or {})
        status = "PASS" if res.get("ok") else "FAIL"
        return {"id": cid, "question": criterion.get("question"), "probe": probe,
                "status": status, "evidence": res.get("evidence") or {}}
    except Exception as exc:
        return {"id": cid, "question": criterion.get("question"), "probe": probe,
                "status": "UNKNOWN", "evidence": {"error": str(exc)[:160]}}
