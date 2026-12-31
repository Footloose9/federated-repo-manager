"""Trace Gap causal-predictive engine (R006 live implementation).

A causal trace is an ordered chain: source change -> derived snapshot ->
God Mode criterion.  A *trace gap* is a node whose recorded snapshot no longer
matches the source it was derived from.  The engine detects open gaps and
predicts the exact effect (the criterion that must now be non-PASS), then
verifies the prediction against the live criterion state.

Read-only over sources; writes append-only engine_state/trace_gap_ledger.jsonl
and snapshot engine_state/trace_gap.json.  It never repairs anything.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENGINE = "TRACE_GAP_CAUSAL_PREDICTIVE_R001"
# TRACE_GAP_ENGINE — anchored lexicon term this module implements
SNAP_NAME = "trace_gap.json"
LEDGER_NAME = "trace_gap_ledger.jsonl"

# (gap id, source file, derived snapshot, engine that owns it, criterion predicted non-PASS)
RULES = (
    ("G01", "engine_state/lexicon.jsonl", "engine_state/proof.json",
     "Core.recomposition.proof", "spartan_proof_engine_synergy"),
    ("G02", "engine_state/lexicon.jsonl", "engine_state/math_bridge.json",
     "Core.recomposition.math_bridge", "mathematics_connected"),
    ("G03", "engine_state/lexicon.jsonl", "engine_state/physics_surface.json",
     "Core.recomposition.physics_bridge", "physics_connected"),
    ("G04", "engine_state/lexicon.jsonl", "engine_state/lexicon_scm_dictionary.json",
     "Core.recomposition.scm_sync", "lexicon_scm_synced"),
    ("G05", "Tests", "engine_state/test_run.json",
     "Core.recomposition.suite", "suite_green"),
    ("G06", "engine_state/components.json", "engine_state/weave_runtime.json",
     "Core.recomposition.weave", "weave_projection_current"),
    ("G07", "engine_state/weave_runtime.json", "engine_state/one_root.json",
     "Core.recomposition.one_root", "one_root_one_runtime"),
    ("G08", "engine_state/one_root.json", "engine_state/composite_brains.json",
     "Core.recomposition.brains", "composite_brains_consolidated"),
    ("G09", "engine_state/composite_brains.json", "engine_state/fabrica_ultima_weave.json",
     "Core.recomposition.weave", "composite_brains_in_weave"),
    ("G10", "engine_state/weave_runtime.json", "engine_state/weave_views.json",
     "Core.recomposition.weave", "weave_views_current"),
    ("G11", "engine_state/estate_operating_hud_intents.json", "engine_state/estate_operating_hud.json",
     "Core.recomposition.scope_intents", "scope_intents_adopted"),
    ("G12", "engine_state/knowledge_intake.json", "engine_state/estate_operating_hud.json",
     "Core.recomposition.vault_intake", "vault_content_consumed"),
    ("G13", "engine_state/estate_census_refresh_20261231.json", "engine_state/estate_disposition.json",
     "Core.recomposition.estate_disposition", "estate_disposition_mapped"),
    ("G14", "engine_state/coordination_lease_state.json",
     "engine_state/coordination_lease_state.json",
     "Core.coordination.driver_leases", "writers_lease_bound"),
    ("G15", "engine_state/worker_state.json", "engine_state/worker_state.json",
     "Core.coordination.lease_reconcile", "coordination_ledgers_reconciled"),
    ("G16", "engine_state/estate_deception_events.jsonl", "engine_state/estate_deception.json",
     "Core.recomposition.deception", "estate_deception_digested"),
    ("G17", "engine_state/estate_deception.json", "engine_state/tessera.json",
     "Core.recomposition.tessera", "tessera_clue_category_proven"),
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mtime(path: Path) -> float:
    return max((p.stat().st_mtime for p in path.rglob("*.py")), default=0.0) if path.is_dir() else path.stat().st_mtime


def detect(repo=None) -> list:
    base = Path(repo) if repo else REPO
    gaps = []
    lpath = base / "engine_state" / "lexicon.jsonl"
    lsha = _sha(lpath) if lpath.is_file() else None
    for gid, src, snap, engine, crit in RULES:
        sp = base / snap
        ssrc = base / src
        where = base / "engine_state"
        if gid in ("G14", "G15") and not sp.is_file():
            continue  # INCR-030 A3: an uninitialised coordination ledger is not drift
        if not sp.is_file():
            gaps.append({"id": gid, "kind": "snapshot_missing", "source": src, "snapshot": snap,
                         "engine": engine, "predicted_criterion": crit,
                         "predicted_effect": f"{crit} must be non-PASS until {Path(snap).stem} exists"})
            continue
        if gid == "G05":
            try:
                stamp_start = json.loads(sp.read_text(encoding="utf-8")).get("started_epoch") or 0
            except Exception:
                stamp_start = 0
            newer = _mtime(ssrc) > stamp_start
            if newer:
                gaps.append({"id": gid, "kind": "source_newer_than_stamp", "source": src, "snapshot": snap,
                             "engine": engine, "predicted_criterion": crit,
                             "predicted_effect": f"{crit} must be non-PASS: test files changed after last run"})
            continue
        if gid == "G06":
            try:
                from . import weave as wvm
                wst = wvm.status(base)
            except Exception:
                wst = {"present": False}
            if not (wst.get("present") and wst.get("fresh") and wst.get("ok")):
                gaps.append({"id": gid, "kind": "weave_digest_drift" if not wst.get("fresh") else "weave_health_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "snapshot_digest": wst.get("runtime_digest"),
                             "current_digest": wst.get("digest"),
                             "predicted_effect": f"{crit} must be non-PASS: estate weave sources changed after {snap} was derived"})
            continue
        if gid == "G07":
            try:
                from . import one_root as orm
                ost = orm.status(base)
            except Exception:
                ost = {"present": False}
            if not (ost.get("present") and ost.get("fresh") and ost.get("ok")):
                gaps.append({"id": gid,
                             "kind": "one_root_drift" if not ost.get("fresh") else "one_root_health_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "snapshot_digest": ost.get("digest"),
                             "checks": ost.get("checks"),
                             "predicted_effect": f"{crit} must be non-PASS: the one-root declaration is not fresh/ok against the live weave runtime and census"})
            continue
        if gid == "G08":
            try:
                from . import brains as brm
                bst = brm.status(base)
            except Exception:
                bst = {"present": False}
            if not (bst.get("present") and bst.get("fresh") and bst.get("ok")):
                gaps.append({"id": gid,
                             "kind": "brains_drift" if not bst.get("fresh") else "brains_health_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "snapshot_digest": bst.get("digest"),
                             "checks": bst.get("checks"),
                             "predicted_effect": f"{crit} must be non-PASS: the composite-brain materialisation is not fresh/ok against the live one-root declaration and catalogs"})
            continue
        if gid == "G09":
            try:
                from . import brains as brm
                wv = brm.woven(base)
            except Exception:
                wv = {"present": False, "ok": False}
            if not wv.get("ok"):
                gaps.append({"id": gid,
                             "kind": "brains_not_woven" if wv.get("present") else "brains_block_missing",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "checks": wv.get("checks"),
                             "woven_ids": wv.get("woven_ids"), "expected_ids": wv.get("expected_ids"),
                             "predicted_effect": f"{crit} must be non-PASS: the one-OS weave does not carry the composite brains with their current catalogs"})
            continue
        if gid == "G10":
            try:
                from . import weave as wvm
                wst = wvm.status(base)
            except Exception:
                wst = {}
            if not (wst.get("checks") or {}).get("views_registry_current"):
                gaps.append({"id": gid, "kind": "weave_views_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "runtime_digest": wst.get("runtime_digest"),
                             "current_digest": wst.get("digest"),
                             "predicted_effect": f"{crit} must be non-PASS: the canonical view registry does not carry the weave runtime's source digest"})
            continue
        if gid == "G11":
            try:
                from . import scope_intents as sim
                sst = sim.status(base)
            except Exception:
                sst = {"present": False, "ok": False}
            if sst.get("present") and not sst.get("ok"):
                gaps.append({"id": gid, "kind": "scope_intents_invalid",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit, "counts": sst.get("counts"),
                             "predicted_effect": f"{crit} must be non-PASS: the advisory scope-intent ledger has live entries without actor, scope or expiry"})
            continue
        if gid == "G12":
            try:
                from . import vault_intake as vim
                vst = vim.status(base)
            except Exception:
                vst = {"present": False, "ok": False}
            if not (vst.get("present") and vst.get("ok")):
                gaps.append({"id": gid,
                             "kind": "vault_intake_missing" if not vst.get("present") else "vault_intake_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "present": vst.get("present"), "consumed": vst.get("consumed"),
                             "current": vst.get("current"), "fresh": vst.get("fresh"), "age_s": vst.get("age_s"),
                             "predicted_effect": f"{crit} must be non-PASS: no fresh, current vault intake record with selected note evidence exists"})
            continue
        if gid == "G13":
            try:
                from . import estate_disposition as edm
                est_d = edm.status(base)
            except Exception:
                est_d = {"present": False, "ok": False}
            if not (est_d.get("present") and est_d.get("ok")):
                gaps.append({"id": gid,
                             "kind": "estate_disposition_missing" if not est_d.get("present") else "estate_disposition_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "present": est_d.get("present"), "current": est_d.get("current"),
                             "fresh": est_d.get("fresh"), "age_s": est_d.get("age_s"),
                             "items": est_d.get("items"),
                             "predicted_effect": f"{crit} must be non-PASS: no current disposition map over the newest estate census exists"})
            continue
        if gid == "G16":
            try:
                from . import deception as dcm
                dcg = dcm.status(base)
            except Exception:
                dcg = {"present": False, "ok": False}
            if not (dcg.get("present") and dcg.get("ok")):
                gaps.append({"id": gid,
                             "kind": "estate_deception_missing" if not dcg.get("present") else "estate_deception_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "present": dcg.get("present"), "current": dcg.get("current"),
                             "events_current": dcg.get("events_current"),
                             "config_current": dcg.get("config_current"),
                             "invariants_ok": dcg.get("invariants_ok"),
                             "failed_invariants": dcg.get("failed_invariants"),
                             "requests": dcg.get("requests"), "digest": dcg.get("digest"),
                             "predicted_effect": f"{crit} must be non-PASS: the deception digest is missing, stale against the events snapshot or pin, or an invariant failed"})
            continue
        if gid == "G17":
            try:
                from . import tessera as tsm
                tsg = tsm.status(base)
            except Exception:
                tsg = {"present": False, "ok": False}
            if not (tsg.get("present") and tsg.get("ok")):
                gaps.append({"id": gid,
                             "kind": "tessera_missing" if not tsg.get("present") else "tessera_drift",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit,
                             "present": tsg.get("present"), "current": tsg.get("current"),
                             "events_current": tsg.get("events_current"),
                             "deception_current": tsg.get("deception_current"),
                             "obligations_ok": tsg.get("obligations_ok"),
                             "failed_obligations": tsg.get("failed_obligations"),
                             "morphisms": tsg.get("morphisms"), "digest": tsg.get("digest"),
                             "predicted_effect": f"{crit} must be non-PASS: the Tessera clue-category record is missing, stale against the deception digest or events, or an obligation failed"})
            continue
        if gid == "G15":
            try:
                from Core.coordination import coordinator_leases as clm
                from Core.coordination import lease_reconcile as lr
                from Core.coordination import workers as wkm
                now_c = clm.now_utc()
                est_c = base / "engine_state"
                rep = lr.status(est_c, now=now_c)
                wreg = wkm.registry(est_c, now_utc=now_c)
                bad = (not rep.get("ok")) or bool(wreg.get("stale_recovery_candidates")) \
                    or wreg.get("status") != "PASS"
            except Exception:
                rep, wreg, bad = {}, {}, True
            if bad:
                gaps.append({"id": gid, "kind": "coordination_ledger_unreconciled",
                             "source": src, "snapshot": snap, "engine": engine,
                             "predicted_criterion": crit, "unreconciled": rep.get("unreconciled"),
                             "stale_candidates": wreg.get("stale_recovery_candidates"),
                             "predicted_effect": f"{crit} must be non-PASS: a coordination ledger entry awaits explicit reconciliation"})
            continue
        if gid == "G14":
            try:
                from Core.coordination import driver_leases as dlm
                wr = dlm.writers_report(base / "engine_state")
            except Exception:
                wr = {"present": False, "ok": False}
            if not wr.get("ok"):
                kind = ("writer_lease_unbound" if wr.get("unbonded")
                        else "lease_stale_unreconciled" if wr.get("stale_ids")
                        else "writer_lease_ledger_invalid")
                gaps.append({"id": gid, "kind": kind, "source": src, "snapshot": snap,
                             "engine": engine, "predicted_criterion": crit,
                             "stale_ids": wr.get("stale_ids"), "live_locks": wr.get("live_locks"),
                             "unbonded": wr.get("unbonded"),
                             "predicted_effect": f"{crit} must be non-PASS: a live writer holds no lease or a stale lease is unreconciled"})
            continue
        try:
            snap_lex = json.loads(sp.read_text(encoding="utf-8")).get("lexicon_sha")
        except Exception:
            snap_lex = None
        if gid == "G04":
            snap_lex = json.loads(sp.read_text(encoding="utf-8")).get("source_sha") or snap_lex
        if snap_lex is not None and lsha and snap_lex != lsha:
            gaps.append({"id": gid, "kind": "lexicon_drift", "source": src, "snapshot": snap,
                         "engine": engine, "predicted_criterion": crit,
                         "snapshot_lexicon_sha": snap_lex, "current_lexicon_sha": lsha,
                         "predicted_effect": f"{crit} must be non-PASS: lexicon changed after {snap} was derived"})
    return gaps


def _actual_statuses(repo=None) -> dict:
    from . import godmode
    rep = godmode.evaluate(Path(repo)) if repo else godmode.evaluate()
    return {c["id"]: c["status"] for c in rep["criteria"]}


def _self_test(base: Path) -> dict:
    """Execute the detector against a synthetic drifted copy: predictions must fire."""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "engine_state").mkdir()
        lexb = (base / "engine_state" / "lexicon.jsonl").read_bytes()
        (t / "engine_state" / "lexicon.jsonl").write_bytes(lexb)
        for snap in ("engine_state/proof.json", "engine_state/math_bridge.json",
                     "engine_state/physics_surface.json", "engine_state/lexicon_scm_dictionary.json"):
            p = base / snap
            if p.is_file():
                d = json.loads(p.read_text(encoding="utf-8"))
                for k in ("lexicon_sha", "source_sha"):
                    if k in d:
                        d[k] = "0" * 64
                (t / snap).write_text(json.dumps(d), encoding="utf-8")
        gaps = detect(t)
        ids = sorted(g["id"] for g in gaps)
        return {"gaps_detected": len(gaps), "ids": ids,
                "all_have_prediction": all(g.get("predicted_criterion") and g.get("predicted_effect") for g in gaps),
                "ok": {"G01", "G02", "G03"}.issubset(set(ids)) and all(g.get("predicted_effect") for g in gaps)}


def run(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    gaps = detect(base)
    actual = _actual_statuses(base)
    for g in gaps:
        g["actual_status"] = actual.get(g["predicted_criterion"], "UNKNOWN")
        g["prediction_verified"] = g["actual_status"] != "PASS"
    st = _self_test(base)
    unverified = sum(1 for g in gaps if not g["prediction_verified"])
    payload = {"engine": ENGINE, "rules": len(RULES), "open_gaps": len(gaps),
               "gaps": gaps, "verification": actual,
               "predictions_verified": sum(1 for g in gaps if g["prediction_verified"]),
               "predictions_unverified": unverified,
               "self_test": st,
               "note": "predictions are falsifiable: a gap whose criterion still PASSes is an unverified prediction"}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    od = base / "engine_state"
    od.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    row = {"kind": "trace_gap_run", "ts": ts, "digest": digest, "open_gaps": len(gaps),
           "gap_ids": [g["id"] for g in gaps], "predictions_verified": payload["predictions_verified"],
           "predictions_unverified": unverified, "self_test_ok": st["ok"],
           "authority": "prediction only; nothing repaired"}
    with open(od / LEDGER_NAME, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    # Snapshot bytes are deterministic for identical state: ts lives only in the
    # append-only ledger, so a lexicon term pinned to this snapshot is not
    # invalidated merely because the engine ran again with nothing to report.
    snap = dict(payload, present=True, digest=digest,
                ok=bool(st["ok"] and unverified == 0))
    (od / SNAP_NAME).write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    return snap


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    sp = base / "engine_state" / SNAP_NAME
    if not sp.is_file():
        return {"present": False, "engine": ENGINE, "fresh": False,
                "note": "run `python -B -m Core.recomposition trace-gap --action run`"}
    snap = json.loads(sp.read_text(encoding="utf-8"))
    snap["fresh"] = bool(snap.get("ok") and sorted(g["id"] for g in detect(base)) == sorted(g["id"] for g in snap.get("gaps", [])))
    return snap
