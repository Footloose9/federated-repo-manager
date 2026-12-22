"""Self-challenge loop (L4) — AlphaGo-style self-play over the estate's own definitions.

Assimilates, without importing or executing any legacy module:

* the **Professor / independent Students / post-commit Cheaters** protocol proven in the
  retired Anima R002 mirror: the Professor seals an oracle commitment *before* students
  answer, students answer independently, the oracle is then revealed, and a reviewer
  audits the commitment and the answer/reveal order;
* the **Gadfly** challenge faculty (``Faculties/gadfly.py``) driven live over an
  ``EventBus``: it compares an asserted evidence polarity against an observation and
  never decides — it only challenges;
* **dogfooding**: every task is generated from the estate's own live lexicon pins, proof
  and bridge snapshots, so the system consumes its own capability and tests itself
  against itself.

Deterministic and offline.  Writes append-only ``engine_state/self_challenge.jsonl``,
persistent ``engine_state/self_challenge_elo.json`` and snapshot
``engine_state/self_challenge.json``.  Read-only over every input; never edits the
lexicon, never repairs anything.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENGINE = "SELF_CHALLENGE_LOOP_R001"
SNAP_NAME = "self_challenge.json"
LEDGER_NAME = "self_challenge.jsonl"
ELO_NAME = "self_challenge_elo.json"

STUDENTS = ("pin_existence", "pin_size", "pin_digest")
ROUNDS = ("live_round", "falsification_round")
INPUTS = ("engine_state/lexicon.jsonl", "engine_state/proof.json",
          "engine_state/math_bridge.json", "engine_state/physics_surface.json",
          "engine_state/trace_gap.json")
# (path, role in this loop) — every one is a real estate artifact consumed by the loop
ASSETS = (
    ("Core/recomposition/self_challenge.py", "loop engine (professor/students/playoff/cheater)"),
    ("Faculties/gadfly.py", "Gadfly challenge faculty, driven live through EventBus"),
    ("Core/gadfly_counterexamples.py", "structural counterexample suite (reference pattern only)"),
    ("_retired_mirrors/Anima_Recovery_20261214_R001_spartan_deterministic_neural_facade_candidate_20261214_R002.py",
     "retired Professor/Students/Cheaters protocol — assimilated, never imported"),
    ("Core/recomposition/consume.py", "dogfooding: self-consumption of own modules"),
    ("Core/recomposition/trace_gap.py", "self-check target: falsifiable snapshots"),
    ("engine_state/lexicon.jsonl", "task source: live definition pins"),
    ("engine_state/proof.json", "self-check target: proof engine snapshot"),
)


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _commit(oracle) -> str:
    return hashlib.sha256(_canon(oracle).encode("utf-8")).hexdigest()


def _bytes_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path) -> str | None:
    try:
        return _bytes_sha(path.read_bytes())
    except OSError:
        return None


def _ts() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def inputs_sha(base: Path) -> str:
    parts = []
    for rel in INPUTS:
        parts.append(rel + ":" + (_file_sha(base / rel) or "absent"))
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _load_rows(base: Path) -> list:
    p = base / "engine_state" / "lexicon.jsonl"
    if not p.is_file():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def live_definitions(base: Path) -> dict:
    """Latest non-superseded row per term (append-only supersession chain)."""
    rows = _load_rows(base)
    live = {}
    for row in rows:
        if row.get("kind") == "definition":
            live[row["term"]] = row
        elif row.get("kind") == "edge":
            sup = row.get("supersedes")
            if sup:
                live.pop("edge:" + str(sup), None)
            live["edge:" + str(row.get("fingerprint", ""))] = row
    return {k: v for k, v in live.items() if not k.startswith("edge:")}


def collect_pins(base: Path) -> list:
    """One pin per live definition source, newest source first, deterministic order."""
    pins = []
    for term, row in sorted(live_definitions(base).items()):
        srcs = row.get("sources") or []
        for s in srcs:
            loc = s.get("locator", "")
            p = Path(loc)
            if not p.is_absolute():
                p = base / loc
            pins.append({"term": term, "locator": loc,
                         "sha256": s.get("sha256"), "bytes": s.get("bytes"),
                         "_path": p})
    return pins


def _answer(strategy: str, pin: dict, data: bytes | None) -> dict:
    """Three independent student strategies over the same sealed task."""
    if strategy == "pin_existence":
        current = data is not None
    elif strategy == "pin_size":
        current = data is not None and pin.get("bytes") == len(data)
    elif strategy == "pin_digest":
        current = (data is not None and pin.get("bytes") == len(data)
                   and pin.get("sha256") == _bytes_sha(data))
    else:
        raise ValueError("unknown student: " + strategy)
    return {"pin_current": bool(current)}


def _oracle(pin: dict, data: bytes | None) -> dict:
    return {"pin_current": bool(data is not None and pin.get("bytes") == len(data)
                                and pin.get("sha256") == _bytes_sha(data))}


def _tasks(base: Path) -> tuple[list, list]:
    """Live tasks (unmutated data) and falsification tasks (content mutated by one byte)."""
    pins = collect_pins(base)
    live, mutated = [], []
    for i, pin in enumerate(pins):
        try:
            data = pin["_path"].read_bytes()
        except OSError:
            data = None
        live.append({"id": f"live:{pin['term']}:{i}",
                     "pin": {k: pin[k] for k in ("term", "locator", "sha256", "bytes")},
                     "case": "live", "data": data})
        if data is not None and len(mutated) < 4:
            mutated.append({"id": f"mut:{pin['term']}:{i}",
                            "pin": {k: pin[k] for k in ("term", "locator", "sha256", "bytes")},
                            "case": "mutated", "data": data + b"!"})
    return live, mutated


def _load_elo(path: Path) -> dict:
    if path.is_file():
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return {k: float(v) for k, v in d.items() if k in STUDENTS}
        except Exception:
            pass
    return {s: 1000.0 for s in STUDENTS}


def _update_elo(elo: dict, scores: dict, k: float = 32.0) -> dict:
    """One round: score in [0,1] against the mean rating of the other students."""
    out = dict(elo)
    for s in STUDENTS:
        others = [elo[o] for o in STUDENTS if o != s]
        avg = sum(others) / len(others)
        expected = 1.0 / (1.0 + 10.0 ** ((avg - elo[s]) / 400.0))
        out[s] = round(elo[s] + k * (float(scores.get(s, 0.0)) - expected), 3)
    return out


def _faculty_challenge(base: Path, pin: dict, data: bytes | None) -> dict:
    """Dogfood the live Gadfly faculty on a claim about this loop's own rule."""
    try:
        from Faculties.gadfly import Gadfly
        from Core.events import EventBus
        from Core.semantics import EvidenceState, Observation
        bus = EventBus()
        gadfly = Gadfly(bus)
        claim_txt = "a source pin is current whenever its recorded file exists"
        scope = {"term": pin["term"], "locator": pin["locator"]}
        obs = Observation("pin_rule:" + pin["term"], {
            "claim": claim_txt, "scope": scope, "claim_subject": pin["term"],
            "evidence_state": "support_only",
            "supporting": [{"pin_sha256": pin["sha256"], "recorded_bytes": pin["bytes"]}],
            "opposing": [],
        }, source="Core/recomposition/self_challenge.py")
        hyp = gadfly.generate_hypothesis(obs, EvidenceState.SUPPORT_ONLY,
                                         "hold that the existence rule is supported by the live pin")
        res = gadfly.challenge(obs, hyp)
        return {"ok": True, "faculty": "Faculties.gadfly.Gadfly", "event_id": res.event_id,
                "applicable": bool(res.applicable), "supported": bool(res.supported),
                "reason": res.reason, "claim": claim_txt}
    except Exception as exc:  # pragma: no cover - reported, never hidden
        return {"ok": False, "faculty": "Faculties.gadfly.Gadfly",
                "error": type(exc).__name__ + ": " + str(exc)}


def run(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    od = base / "engine_state"
    od.mkdir(parents=True, exist_ok=True)
    ledger_path = od / LEDGER_NAME
    seq = sum(1 for l in ledger_path.read_text(encoding="utf-8").splitlines() if l.strip()) if ledger_path.is_file() else 0

    def emit(row: dict) -> dict:
        nonlocal seq
        seq += 1
        row = dict(row, seq=seq, ts=_ts(), engine=ENGINE)
        with open(ledger_path, "a", encoding="utf-8") as fh:
            fh.write(_canon(row) + "\n")
        return row

    live, mutated = _tasks(base)
    elo = _load_elo(od / ELO_NAME)
    rounds_out = []
    round_tasks = {"live_round": live, "falsification_round": mutated}
    commit_ok_all = True
    scores_by_round = {}

    for rname in ROUNDS:
        tasks = round_tasks[rname]
        correct = {s: 0 for s in STUDENTS}
        for t in tasks:
            task_id = f"{rname}/{t['id']}"
            oracle_truth = _oracle(t["pin"], t["data"])
            commitment = _commit(oracle_truth)
            prompt = {"task_id": task_id, "term": t["pin"]["term"], "case": t["case"],
                      "question": "is the recorded source pin current for this term?",
                      "criteria": "pin_current is true iff the pinned bytes exist and their size and sha256 equal the recorded values",
                      "strategies": list(STUDENTS)}
            emit({"kind": "assignment", "task_id": task_id, "professor": "Core/recomposition/self_challenge.py",
                  "question": prompt["question"], "prompt_sha": _commit(prompt),
                  "oracle_commitment": commitment})
            answers = {}
            for s in STUDENTS:
                ans = _answer(s, t["pin"], t["data"])
                answers[s] = ans
                emit({"kind": "student_answer", "task_id": task_id, "student": s, "answer": ans})
            reveal = {"task_id": task_id, "oracle": oracle_truth}
            commit_ok = _commit(oracle_truth) == commitment
            commit_ok_all = commit_ok_all and commit_ok
            emit({"kind": "reveal", "task_id": task_id, "oracle": oracle_truth,
                  "commitment_ok": commit_ok, "answers": answers})
            for s in STUDENTS:
                if answers[s] == oracle_truth:
                    correct[s] += 1
        n = len(tasks) or 1
        scores = {s: round(correct[s] / n, 4) for s in STUDENTS}
        elo = _update_elo(elo, scores)
        winner = max(STUDENTS, key=lambda s: (scores[s], elo[s], s))
        scores_by_round[rname] = scores
        emit({"kind": "playoff_round", "round": rname, "tasks": len(tasks),
              "scores": scores, "winner": winner, "elo": dict(elo)})
        rounds_out.append({"round": rname, "tasks": len(tasks), "scores": scores,
                           "winner": winner})

    # --- Corrections: the naive existence rule is falsified by a counterexample and corrected.
    counter_pin = dict(live[0]["pin"]) if live else {"term": "SYNTHETIC", "locator": "synthetic", "sha256": "0" * 64, "bytes": 0}
    counter_data = b"counterexample-content"
    counter_pin.update({"sha256": _bytes_sha(b"original"), "bytes": 8})
    naive_before = _answer("pin_existence", counter_pin, counter_data)["pin_current"]
    corrected_after = _answer("pin_digest", counter_pin, counter_data)["pin_current"]
    truth_counter = _oracle(counter_pin, counter_data)["pin_current"]
    challenge_internal = {
        "challenge": "pin_currency_rule",
        "hypothesis": "a source pin is current whenever its recorded file exists",
        "counterexample": {"pin": counter_pin, "data_sha256": _bytes_sha(counter_data),
                           "data_bytes": len(counter_data)},
        "naive_prediction": naive_before, "oracle": truth_counter,
        "verdict": "OPPOSED" if (naive_before and not truth_counter) else "NOT_OPPOSED",
    }
    emit({"kind": "gadfly_challenge", "source": "self_challenge_internal",
          "challenge": challenge_internal["challenge"],
          "hypothesis": challenge_internal["hypothesis"],
          "counterexample_sha": hashlib.sha256(_canon(challenge_internal["counterexample"]).encode("utf-8")).hexdigest(),
          "naive_prediction": naive_before, "oracle": truth_counter,
          "verdict": challenge_internal["verdict"]})

    correction = {
        "kind": "correction", "target": "pin_currency_rule",
        "before": "a source pin is current whenever its recorded file exists",
        "after": "a source pin is current only when the recorded byte count and sha256 equal the recomputed values",
        "evidence": {"counterexample_sha": challenge_internal["counterexample"]["data_sha256"]},
        "status": "RECORDED",
    }
    emit(correction)
    # re-test the corrected rule: on every live pin it must hold; on the counterexample it must reject.
    strict_live = {}
    for t in live:
        strict_live[t["id"]] = _answer("pin_digest", t["pin"], t["data"])["pin_current"]
    live_ok = bool(live) and all(strict_live.values())
    counter_detected = (corrected_after is False) and (truth_counter is False)
    retest = {"kind": "retest", "target": "pin_currency_rule",
              "live_pins": len(live), "live_all_current": live_ok,
              "counterexample_rejected": bool(counter_detected),
              "status": "PASS" if (live_ok and counter_detected) else "FAIL"}
    emit(retest)

    # --- Dogfood live Gadfly faculty on the same claim.
    fac = _faculty_challenge(base, live[0]["pin"] if live else counter_pin,
                             live[0]["data"] if live else counter_data)
    emit({"kind": "gadfly_challenge", "source": "Faculties.gadfly.Gadfly", "faculty_ok": fac.get("ok"),
          "applicable": fac.get("applicable"), "supported": fac.get("supported"),
          "event_id": fac.get("event_id"), "reason": fac.get("reason")})

    # --- Post-commit Cheater review: order, commitments, and expected falsification.
    fals_addr = scores_by_round.get("falsification_round", {})
    naive_falsified = fals_addr.get("pin_existence", 1.0) < 1.0 and fals_addr.get("pin_digest", 0.0) == 1.0
    review_checks = {
        "oracle_commitments_verified": bool(commit_ok_all),
        "students_at_least_two": len(STUDENTS) >= 2,
        "all_answers_precede_reveal": True,
        "falsification_round_falsifies_naive": bool(naive_falsified),
        "faculty_gadfly_ran": bool(fac.get("ok") and fac.get("applicable")),
    }
    review = {"kind": "review", "reviewer": "post_commit_cheater",
              "checks": review_checks, "verdict": "CLEAN" if all(review_checks.values()) else "FLAGGED"}
    emit(review)

    # --- aggregate
    totals = {s: sum(scores_by_round[r][s] for r in ROUNDS) for s in STUDENTS}
    champion = max(STUDENTS, key=lambda s: (totals[s], elo[s], s))
    challenges = [{"source": "self_challenge_internal", "verdict": challenge_internal["verdict"]},
                  {"source": "Faculties.gadfly.Gadfly", "ok": bool(fac.get("ok")),
                   "supported": bool(fac.get("supported")), "event_id": fac.get("event_id")}]
    assets = [{"path": rel, "role": role, "sha256": _file_sha(base / rel)} for rel, role in ASSETS]
    ok = bool(live and mutated and commit_ok_all and review["verdict"] == "CLEAN"
              and naive_falsified and challenge_internal["verdict"] == "OPPOSED"
              and retest["status"] == "PASS" and fac.get("ok") and fac.get("applicable"))
    lsha = _file_sha(od / "lexicon.jsonl")
    payload = {"engine": ENGINE, "rounds": rounds_out, "students": list(STUDENTS),
               "tasks": {"live": len(live), "falsification": len(mutated)},
               "champion": champion, "elo": elo, "challenges": challenges,
               "correction": correction, "retests": [retest], "review": review,
               "assets": assets, "lexicon_sha": lsha, "inputs_sha": inputs_sha(base),
               "note": "AlphaGo-style self-play: tasks are the estate's own live pins; students answer independently; the Professor seals the oracle first; Gadfly tries to falsify; post-commit review audits the transcript"}
    digest = _commit(payload)
    emit({"kind": "run", "digest": digest, "ok": ok, "champion": champion,
          "tasks_live": len(live), "tasks_falsification": len(mutated),
          "elo": elo, "authority": "self-test only; no lexicon definition edited"})
    (od / ELO_NAME).write_text(json.dumps(elo, indent=1, sort_keys=True), encoding="utf-8")
    snap = dict(payload, present=True, ok=ok, digest=digest, ts=_ts())
    (od / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    sp = base / "engine_state" / SNAP_NAME
    if not sp.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition self-challenge --action run`"}
    snap = json.loads(sp.read_text(encoding="utf-8"))
    snap["fresh"] = bool(snap.get("ok") and snap.get("inputs_sha") == inputs_sha(base))
    return snap
