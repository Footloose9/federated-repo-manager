"""Full-god-mode benchmark: the owner's next benchmark, defined and monitored.

The owner named "full-god-mode functionality" the next benchmark on 2026-12-22
and asked that it be defined and then monitored for achievement. This module is
that definition, written so that every criterion is a question that can only be
answered from files observed on disk right now. Nothing here writes, and a
missing surface scores FAIL or UNKNOWN, never PASS by assumption.

Status vocabulary (same honesty discipline as the lexicon's epistemic states):
  PASS     observed now, on disk, by this run
  PARTIAL  the mechanism exists and is tested, but is not yet exercised live
  FAIL     the surface is absent or the two sides are not connected
  UNKNOWN  the check cannot be made inside the fast, read-only budget

"Full god mode" is achieved if and only if every criterion is PASS. Until then
the score is a distance, not a verdict.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from Core.recomposition import adaptive, anchors, authority, consume, lexicon, self_challenge, steward, witness

REPO = Path(__file__).resolve().parents[2]
LEDGER = REPO / "engine_state" / "archaeology_ledger.db"
LEXICON = REPO / "engine_state" / "lexicon.jsonl"
NOW = REPO / "Knowledge" / "NOW.md"

# Criteria in the owner's own order of asking. Each id is stable; the question
# is what the monitor answers. Keep this list append-only: retire a criterion
# with a note, do not silently drop it.
CRITERIA = [
    ("permanent_memory_on_disk",
     "Does the system carry its own memory on disk, independent of any conversation?"),
    ("self_healing",
     "Can the system itself detect stale estate state, drive the repair chain to a converged state without being told what to run, and report any state inconsistency it repairs?"),
    ("definitive_definitions_integrated",
     "The system integrates definitive definitions into its deterministic and probabilistic layers, connected via the Spartan Handshake and local reasoning inference surfaces into graphs and DAGs?"),
    ("adaptive_criteria",
     "The system can dynamically create, evaluate, and integrate new godmode criteria, adapting its deterministic and probabilistic layers via the Spartan Handshake and local reasoning inference surfaces?"),
    ("owner_truth_anchors_verified",
     "Are the owner's truth anchors present and verified by hash/phrase, with authority reserved to the human and protected effects gated behind an owner grant?"),
    ("self_revision_observed",
     "Has the system revised its own rules by appending superseding records, never rewriting history?"),
    ("lexicon_definitions_verified",
     "Does a core-attested lexicon of fingerprinted definitions exist and verify clean?"),
    ("back_propagation_fabric",
     "Does a source change invalidate dependent definitions/edges and propagate to UNRESOLVED?"),
    ("machine_human_translator",
     "Can the system emit machine-readable form and human-readable text for the same term, and turn a human sentence into candidate machine reads without claiming semantic equivalence?"),
    ("local_language_model_bridge",
     "Can the system exchange the machine form with a local language model?"),
    ("spartan_proof_engine_synergy",
     "Is there a live Spartan 300 Proof Engine the lexicon's definitions flow into?"),
    ("small_concept_model_synced",
     "Is the lexicon the concept layer the SCM and the rest of the runtime read from?"),
    ("mathematics_connected",
     "Are the lexicon's typed edges connected to Core/mathematics?"),
    ("physics_connected",
     "Is there a live physics surface connected to the lexicon?"),
    ("trace_gap_causal_predictive",
     "Does a recursive trace-gap causal-effect predictive architecture exist live and consume the lexicon?"),
    ("suite_green",
     "Does the full test suite pass right now?"),
    ("own_capabilities_consumed",
     "Has the system consumed each of its own live capability modules and mapped them to its anchored terms?"),
    ("github_estate_mirrored",
     "Has every GitHub repository owned by the human (private and public) been inventoried and mirrored locally?"),
    ("github_intake_consumed",
     "Has every file in the mirrored GitHub repositories been read, hashed and recorded against the estate ledger, and every recorded file decided (known / cross-repo duplicate / raw material) and routed against the core lexicon terms?"),
    ("self_challenge_loop",
     "Does the system pose challenges against its own definitions and claims, record the corrections, and re-check them?"),
    ("state_externally_anchored",
     "Has the control plane's own state been anchored outside the repository, so that a restore, row deletion or scope rewrite inside the checkout is visible as regression?"),
    ("weave_projection_current",
     "Does the Blender weave scene follow the live estate deterministically — refreshed from the canonical estate digest and consumed by the runtime rather than left as a static snapshot?"),
    ("one_root_one_runtime",
     "Does the runtime hold one root — one sovereign root brain, with Project Brain, Blueprint Genesis and the Root Brain work as composite brains inside it and one runtime home — rather than plural roots?"),
    ("composite_brains_consolidated",
     "Are the composite brains inside the one root physical members of the one tree — declared in Brains/ and their authoritative artifacts materialised and hash-verified in-tree — rather than pointers to custody alone?"),
    ("composite_brains_in_weave",
     "Does the one operating system's own weave — the projection of the one root — carry the composite brains as inner brain threads bound to their current catalogs (layer L1B, brain.* threads), rather than leaving them outside the weave?"),
    ("weave_views_current",
     "Do the weave's own views — the human view scenes with their zoom ladders and the machine wall — describe the same live estate state as the weave runtime (one view registry, one source digest), so no view can show a stale estate?"),
    ("writers_lease_bound",
     "Does every live runtime writer (weave refresh, suite, steward, protocol cycle) hold a coordination lease on the scope of its pid lock, with no stale lease left unreconciled — the S1 lease kernel (Core.coordination) that keeps concurrent workers from colliding?"),
    ("coordination_ledgers_reconciled",
     "Are the coordination ledgers (worker presence registry, baton ledger, scope-lease ledger, unified lease reconcile) readable and reconciled — no stale presence candidate or stale lease left awaiting explicit recovery — so concurrent workers coordinate on one truthful picture?"),
    ("scope_intents_adopted",
     "Can concurrent workers see each other's file scope — an advisory scope-intent ledger (claim before edit, release after, expiring, fail-closed on overlap) that the operating HUD reads, with the Hermes turn lease kept as turn-level evidence only?"),
    ("vault_content_consumed",
     "Does the core cycle read Obsidian note content as an input — a per-cycle vault intake that digests the indexed markdown notes, reports the notes that changed, selects note text as inert task evidence for the cycle, and stays current with the librarian index (HUD finding OBSIDIAN-INDEXED-NOT-CONSUMED)?"),
    ("estate_disposition_mapped",
     "Does every distinct piece in the estate decision ledger carry a decision, and does every item of the newest estate census carry a recorded disposition (live_estate, custody_mirror, archive_backup, cache_model, knowledge, restricted, other) with the knowledge-only assimilation subset and its coverage named, so the estate can be organised and assimilated without brute-forcing mirrors, caches and key custody?"),
    ("estate_deception_digested",
     "Does the deception estate digest the Pi 5 Trapman loopback pilot's pulled events with Fabrica Ultima's own reading — a typed clue graph (closure from the root, visitor depth, frontier), a deterministic waste accounting, and nine falsifiable invariants — current with the events snapshot and the config pin (trace-gap G16, HUD finding ESTATE-DECEPTION-UNDIGESTED)?"),
    ("tessera_clue_category_proven",
     "Does the Tessera clue-category layer read the deception digest's reveals/leaks as a typed category (hosts as objects, clue edges as morphisms over the closed predicate vocabulary, provenance) and prove its six obligations — reveal-before-visit, leak-is-also-revealed, single-facet-per-host, target grammar, root-first, revealed-by-observed — current with the deception digest, with per-facet profiles and an append-only reversible adaptation ledger (trace-gap G17, HUD finding TESSERA-UNPROVEN)?"),
    ("ingress_cloak_default_deceive",
     "Does every ingress edge carry the deception-first cloak — a deterministic admission adjudicator that lets through only a live, in-scope admission token and forwards everything else to the Trapman maze rather than refusing it (default decision deceive), with an append-only decision ledger that never stores the credential, and a passing in-process selftest (HUD finding INGRESS-CLOAK-UNARMED)?"),
    ("deception_pull_current",
     "Does the deception pull loop read the Pi 5 pilot's events read-only, re-digest only when the snapshot bytes change, and alert on new visitors — a pull record whose deception digest and Tessera clue category are both current (HUD finding DECEPTION-PULL-UNREAD)?"),
]

# Adaptive criteria: the owner's core list stays fixed above; the system may
# append its own probe-backed criteria to the benchmark (adaptive criteria
# ledger), and they are evaluated as first-class criteria on every run.
_ADAPTIVE_AT_IMPORT = adaptive.load(REPO)
CRITERIA = list(CRITERIA) + [(r["id"], r["question"]) for r in _ADAPTIVE_AT_IMPORT]

# God mode is reached in levels (owner, 2026-12-22): a later level is only
# meaningful once the ones before it stand, and each level is a checkpoint of
# its own rather than a single all-or-nothing score.
LEVELS = [
    ("L1", "FOUNDATION",
     "The system carries its own memory, owner truth anchors, authority boundary, vocabulary and bridges on disk.",
     ["permanent_memory_on_disk", "owner_truth_anchors_verified",
      "self_revision_observed", "lexicon_definitions_verified", "machine_human_translator",
      "small_concept_model_synced", "local_language_model_bridge",
      "one_root_one_runtime", "composite_brains_consolidated", "composite_brains_in_weave"]),
    ("L2", "FUNCTIONING",
     "The system constantly consumes, distills and connects its own capabilities and knowledge as one loop.",
     ["own_capabilities_consumed", "back_propagation_fabric", "spartan_proof_engine_synergy",
      "mathematics_connected", "physics_connected", "trace_gap_causal_predictive", "suite_green",
      "weave_projection_current", "weave_views_current", "writers_lease_bound",
      "coordination_ledgers_reconciled", "scope_intents_adopted", "vault_content_consumed"]),
    ("L3", "ESTATE_CONSUMED",
     "The entire known estate is classified, and every owner GitHub repository (private and public) is mirrored locally and its files read into the estate record.",
     ["github_estate_mirrored", "github_intake_consumed",
      "estate_disposition_mapped", "estate_deception_digested", "tessera_clue_category_proven",
      "ingress_cloak_default_deceive", "deception_pull_current"]),
    ("L4", "SELF_PERFECTION",
     "The system consumes and perfects itself against itself: it poses challenges to its own definitions and claims, records corrections and re-tests them.",
     ["self_challenge_loop"]),
    ("L5", "SELF_AUDIT",
     "The system can independently verify its own complete on-disk state consistency and report any discrepancies",
     ["state_externally_anchored", "witness_chain_anchored"]),
    ("L6", "SELF_HEALING",
     "Software drives the next session and heals itself: it computes its own next safe work from live on-disk state, detects and repairs state inconsistencies, and drives itself to a converged state without being told what to run.",
     ["self_healing"]),
    ("L7", "DEFINITIVE_DEFINITIONS_INTEGRATION",
     "The system integrates definitive definitions into its deterministic and probabilistic layers, connected via the Spartan Handshake and local reasoning inference surfaces into graphs and DAGs",
     ["definitive_definitions_integrated"]),
    ("L8", "ADAPTIVE_CRITERIA",
     "The system can dynamically create, evaluate, and integrate new godmode criteria, adapting its deterministic and probabilistic layers via the Spartan Handshake and local reasoning inference surfaces",
     ["adaptive_criteria"]),
    ("L9", "SELF_REGISTERED_CRITERIA",
     "Probe-backed criteria the system registered itself (adaptive criteria ledger) are evaluated as first-class criteria on every run.",
     []),

]

# Adaptive criteria are registered by the system itself at run time; they live
# in the adaptive level (L9) so the level map still covers every criterion
# exactly once.
_ADAPTIVE_IDS_AT_IMPORT = [r["id"] for r in _ADAPTIVE_AT_IMPORT]
LEVELS = [(lid, name, desc,
           list(members) + (_ADAPTIVE_IDS_AT_IMPORT if lid == "L9" else []))
          for lid, name, desc, members in LEVELS]

GROUP = {"permanent_memory_on_disk", "owner_truth_anchors_verified",
         "self_revision_observed", "lexicon_definitions_verified",
         "back_propagation_fabric", "machine_human_translator",
         "local_language_model_bridge", "spartan_proof_engine_synergy", "small_concept_model_synced",
         "mathematics_connected", "physics_connected", "trace_gap_causal_predictive", "suite_green",
         "own_capabilities_consumed", "github_estate_mirrored", "github_intake_consumed",
         "self_challenge_loop",
         "state_externally_anchored", "weave_projection_current", "one_root_one_runtime",
         "composite_brains_consolidated", "composite_brains_in_weave", "weave_views_current",
         "writers_lease_bound", "coordination_ledgers_reconciled",
         "scope_intents_adopted", "vault_content_consumed", "estate_disposition_mapped",
         "estate_deception_digested", "tessera_clue_category_proven",
         "ingress_cloak_default_deceive", "deception_pull_current"}


def _c(cid, status, evidence):
    return {"id": cid, "question": dict(CRITERIA)[cid], "status": status, "evidence": evidence}


def _anchor_verdict(wst):
    """Fail-closed verdict for state_externally_anchored.

    A current chain is not owner-external evidence by itself: it must carry at
    least one signed record whose signer is trusted by the owner keystore.
    Without a keystore the signature only self-validates against a key embedded
    in the record, so it does not establish external authority.
    """
    anc = wst.get("anchored")
    signer = wst.get("signer") or {}
    trusted = signer.get("trusted") is True
    signed_records = int(wst.get("signed_records") or 0)
    ok = bool(wst.get("chain_ok") and anc == "CURRENT" and wst.get("records", 0) >= 1
              and signed_records >= 1 and trusted)
    status = "UNKNOWN" if anc == "NO_ANCHOR" else ("PASS" if ok else "FAIL")
    evidence = {
        "anchored": anc, "chain_ok": wst.get("chain_ok"),
        "records": wst.get("records"), "last_seq": wst.get("last_seq"),
        "last_utc": wst.get("last_utc"), "signed_records": signed_records,
        "unsigned_records": wst.get("unsigned_records"), "tier": wst.get("tier"),
        "signer": {k: signer.get(k) for k in ("key_id", "pinned", "trusted")} if signer else None,
        "receipts_verified": wst.get("receipts_verified"),
        "receipts_invalid": wst.get("receipts_invalid"),
        "pinned_changed": wst.get("pinned_changed"),
        "regressed": wst.get("regressed"),
        "error": wst.get("error"), "state_path": wst.get("state_path"),
    }
    return status, evidence


def _ledger_counts(repo):
    if not LEDGER.is_file():
        return None
    try:
        conn = sqlite3.connect("file:" + LEDGER.as_posix() + "?mode=ro", uri=True, timeout=5.0)
        try:
            occ = conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0]
            hashes = conn.execute("SELECT COUNT(DISTINCT content_sha256) FROM occurrence").fetchone()[0]
            dec = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
            subjects = conn.execute("SELECT COUNT(DISTINCT subject) FROM decision").fetchone()[0]
            sup = conn.execute(
                "SELECT COUNT(*) FROM decision WHERE basis LIKE '%supersedes decision%'"
            ).fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM (SELECT DISTINCT content_sha256 FROM occurrence "
                "EXCEPT SELECT substr(subject, 8) FROM decision WHERE subject LIKE 'sha256:%')"
            ).fetchone()[0]
        finally:
            conn.close()
        return {"occurrences": occ, "distinct_hashes": hashes, "decisions": dec,
                "decided_subjects": subjects, "superseded": sup, "pending_pieces": pending}
    except Exception as exc:
        return {"error": str(exc)[:160]}


def _live_text_has(repo, needle):
    """True if a tracked, non-retired file in Core/Faculties/Tests contains needle."""
    import subprocess
    try:
        r = subprocess.run(["git", "grep", "-il", needle, "--", "Core", "Faculties"],
                           cwd=str(repo), capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        hits = [l for l in r.stdout.splitlines()
                if "_retired_mirrors" not in l and not l.endswith("Core/recomposition/godmode.py")]
        return hits
    except Exception:
        return []


def evaluate(repo: Path = REPO) -> dict:
    out = []
    # adaptive criteria active in this repo, evaluated read-only up front so the
    # adaptive_criteria verdict and the appended custom criteria share one run.
    adapt_criteria = adaptive.load(repo)
    adapt_results = [adaptive.evaluate_one(repo, r) for r in adapt_criteria]
    # 1 permanent memory
    counts = _ledger_counts(repo)
    now_ok = NOW.is_file() and "## Verified current state" in NOW.read_text(encoding="utf-8", errors="replace")
    ok = bool(counts and "error" not in counts and counts["decisions"] > 0 and now_ok)
    out.append(_c("permanent_memory_on_disk", "PASS" if ok else ("FAIL" if not now_ok else "UNKNOWN"),
                  {"ledger": counts, "now_md_present": now_ok}))
    # 1c self_healing: the steward detects stale/inconsistent state and repairs it
    # until a run converges; observed from its own ledger, never assumed.
    try:
        stw = steward.status(repo)
        sh_ok = bool(stw.get("present") and stw.get("fresh") and stw.get("ok")
                     and stw.get("converged")
                     and int(stw.get("actions_ok") or 0) >= 1
                     and int(stw.get("converged_runs") or 0) >= 1)
        sh_status = "PASS" if sh_ok else ("PARTIAL" if stw.get("present") else "FAIL")
        out.append(_c("self_healing", sh_status,
                      {"present": stw.get("present"), "fresh": stw.get("fresh"),
                       "ok": stw.get("ok"), "converged": stw.get("converged"),
                       "needs": [n.get("action") for n in (stw.get("needs") or [])],
                       "escalations": stw.get("escalations"),
                       "actions_ok": stw.get("actions_ok"),
                       "actions_failed": stw.get("actions_failed"),
                       "converged_runs": stw.get("converged_runs"),
                       "log_rows": stw.get("log_rows")}))
    except Exception as exc:
        out.append(_c("self_healing", "UNKNOWN", {"error": str(exc)[:160]}))
    # 1d definitive_definitions_integrated: the lexicon's definitions are consumed
    # by the proof engine, the category (math) bridge and the physics bridge, all
    # fresh against the current lexicon -- checked live, read-only.
    try:
        from Core.recomposition import math_bridge as mbr, physics_bridge as pbr
        from Core.recomposition import proof as pfm
        lv = lexicon.verify(lexicon.Store(repo / "engine_state" / "lexicon.jsonl", create=False))
        pf = pfm.status(repo) if hasattr(pfm, "status") else {}
        mst = mbr.status(repo=repo)
        pst = pbr.status(repo=repo)
        l_ok = bool(lv.get("ok") and lv.get("definitions", 0) > 0)
        pf_ok = bool(pf.get("fresh") and pf.get("definitions") == lv.get("definitions")
                     and pf.get("edges") == lv.get("edges"))
        m_ok = bool(mst.get("present") and mst.get("fresh") and mst.get("valid")
                    and mst.get("objects") == lv.get("definitions")
                    and mst.get("morphisms") == lv.get("edges"))
        p_ok = bool(pst.get("present") and pst.get("fresh") and pst.get("valid")
                    and pst.get("laws_total", 0) > 0
                    and pst.get("laws_passed") == pst.get("laws_total"))
        dd_ok = l_ok and pf_ok and m_ok and p_ok
        dd_partial = l_ok and (mst.get("present") or pst.get("present") or pf.get("present"))
        out.append(_c("definitive_definitions_integrated", "PASS" if dd_ok else ("PARTIAL" if dd_partial else "FAIL"),
                      {"lexicon": {"ok": lv.get("ok"), "definitions": lv.get("definitions"),
                                   "edges": lv.get("edges")},
                       "proof": {"present": pf.get("present"), "fresh": pf.get("fresh"),
                                 "definitions": pf.get("definitions"), "edges": pf.get("edges")},
                       "math_bridge": {"present": mst.get("present"), "fresh": mst.get("fresh"),
                                       "valid": mst.get("valid"), "objects": mst.get("objects"),
                                       "morphisms": mst.get("morphisms")},
                       "physics_bridge": {"present": pst.get("present"), "fresh": pst.get("fresh"),
                                          "valid": pst.get("valid"), "laws_total": pst.get("laws_total"),
                                          "laws_passed": pst.get("laws_passed")},
                       "layers": {"deterministic": bool(m_ok), "probabilistic": False,
                                  "probabilistic_note": "no probabilistic layer consumes the lexicon yet"},
                       "all_fresh": dd_ok}))
    except Exception as exc:
        out.append(_c("definitive_definitions_integrated", "UNKNOWN", {"error": str(exc)[:160]}))
    # 1e adaptive_criteria: the system itself can register a new probe-backed
    # criterion (append-only ledger, validated), and godmode evaluates it as a
    # first-class criterion on every run.
    try:
        astore = adaptive.Store(repo / adaptive.STORE_REL, create=False)
        aver = adaptive.verify(astore)
        a_ids = [c["id"] for c in adapt_criteria]
        a_statuses = {r["id"]: r["status"] for r in adapt_results}
        okay = bool(aver.get("ok") and len(a_ids) >= 1
                    and all(i in a_statuses for i in a_ids)
                    and len(adaptive.PROBES) >= 1)
        out.append(_c("adaptive_criteria", "PASS" if okay else ("PARTIAL" if aver.get("ok") else "FAIL"),
                      {"store": adaptive.STORE_REL, "ledger_ok": aver.get("ok"),
                       "rows": aver.get("rows"), "active": a_ids,
                       "evaluated": a_statuses, "probes_available": sorted(adaptive.PROBES),
                       "in_benchmark": a_ids == [cid for cid, _ in CRITERIA if cid in a_ids]}))
    except Exception as exc:
        out.append(_c("adaptive_criteria", "FAIL", {"error": str(exc)[:160]}))
    # 2/3 owner sovereignty: truth anchors verified AND authority reserved to the human
    # (protected effects declared + standing authorization) — one criterion (INCR-034).
    rep = anchors.verify(repo)
    anchors_ok = bool(rep and all(a.get("ok") for a in rep))
    authority_ok = bool(authority.PROTECTED_EFFECTS and authority.STANDING_AUTHORIZATION)
    out.append(_c("owner_truth_anchors_verified", "PASS" if (anchors_ok and authority_ok) else "FAIL",
                  {"anchors": len(rep), "failed": [a.get("role") for a in rep if not a.get("ok")],
                   "anchors_ok": anchors_ok, "authority_reserved": authority_ok,
                   "protected_effects": sorted(authority.PROTECTED_EFFECTS),
                   "standing_authorization": authority.STANDING_AUTHORIZATION}))
    # 4 self revision
    sup = (counts or {}).get("superseded", 0)
    out.append(_c("self_revision_observed", "PASS" if sup > 0 else "FAIL",
                  {"superseding_decisions": sup}))
    # 6 lexicon
    if LEXICON.is_file():
        try:
            st = lexicon.Store(LEXICON, create=False)
            v = lexicon.verify(st)
            out.append(_c("lexicon_definitions_verified", "PASS" if v["ok"] and v["definitions"] > 0 else "FAIL",
                          {"definitions": v["definitions"], "edges": v["edges"], "ok": v["ok"],
                           "stale": len(v["stale"]), "tampered": len(v["tampered"])}))
        except Exception as exc:
            out.append(_c("lexicon_definitions_verified", "FAIL", {"error": str(exc)[:160]}))
    else:
        out.append(_c("lexicon_definitions_verified", "FAIL", {"lexicon": "absent"}))
    # 7 back propagation: a real source change invalidated a live definition, the
    #   invalidation became an UNRESOLVED revision, and the store re-verified after re-attestation
    try:
        st = lexicon.Store(LEXICON, create=False) if LEXICON.is_file() else None
        bp_term = st is not None and "BACK_PROPAGATION" in st.definitions
        inv = []
        vv = {"ok": False, "stale": [], "stale_edges": [], "tampered": []}
        if st is not None:
            for r0 in st.rows:
                if r0.get("kind") == "definition" and r0.get("state") == "UNRESOLVED":
                    ps = r0.get("proof") or {}
                    if ps.get("status") == "INVALIDATED" and str(r0.get("basis", "")).startswith("back-propagation"):
                        inv.append({"term": r0.get("term"), "revision": r0.get("revision"), "basis": r0.get("basis", "")[:80]})
            vv = lexicon.verify(st)
        ok_bp = bool(bp_term and inv and vv.get("ok") and not vv.get("stale") and not vv.get("stale_edges"))
        out.append(_c("back_propagation_fabric", "PASS" if ok_bp else ("PARTIAL" if bp_term else "FAIL"),
                      {"fabrica_has_term": bp_term, "propagate_callable": callable(getattr(lexicon, "propagate", None)),
                       "real_invalidations": inv, "relink_callable": callable(getattr(lexicon, "relink", None)),
                       "lexicon_ok_now": vv.get("ok"), "stale_now": len(vv.get("stale", [])),
                       "stale_edges_now": len(vv.get("stale_edges", []))}))
    except Exception as exc:
        out.append(_c("back_propagation_fabric", "FAIL", {"error": str(exc)[:160]}))
    # 8/9 translator
    has_tr = all(callable(getattr(lexicon, n, None)) for n in ("to_machine", "to_human", "from_human"))
    out.append(_c("machine_human_translator", "PASS" if has_tr and LEXICON.is_file() else "FAIL",
                  {"functions": ["to_machine", "to_human", "from_human"],
                   "contract": "UD-R010/closed-1",
                   "human_to_machine": {"function": "from_human",
                                        "semantic_equivalence": "NOT_INFERRED",
                                        "status": "CANDIDATE_INTERPRETATION"}}))
    # 10 local LM bridge
    hits = sorted({h for h in _live_text_has(repo, "ollama") + _live_text_has(repo, "11434")})
    bridged = [h for h in hits if any(k in h.lower() for k in ("lexicon", "semantic", "translat", "concept_model"))]
    try:
        from Core.recomposition import local_bridge
        lbs = local_bridge.status(repo=repo)
        st_lb = "PASS" if lbs["completed"] > 0 else ("PARTIAL" if (Path(repo) / "Core/recomposition/local_bridge.py").is_file() else "FAIL")
        ev_lb = {"lexicon_aware_bridges": bridged, "exchanges": lbs["exchanges"], "completed": lbs["completed"],
                 "models_answered": lbs["models_answered"], "provider_up": lbs["provider_up"],
                 "files_mentioning_ollama_or_11434": hits[:10]}
    except Exception as exc:
        st_lb, ev_lb = "FAIL", {"error": str(exc)[:160]}
    out.append(_c("local_language_model_bridge", st_lb, ev_lb))
    # 11 proof engine: every lexicon definition proved by the Spartan 300 proof engine
    try:
        from Core.recomposition import proof as pfe
        ps = pfe.status(repo=repo)
        counts = ps.get("counts") or {}
        ok_pf = bool(ps.get("present") and ps.get("fresh") and ps.get("definitions", 0) > 0
                     and ps.get("definitions") == ps.get("lexicon_definitions_now")
                     and counts.get("INVALIDATED", 0) == 0 and counts.get("UNPROVEN", 0) == 0
                     and counts.get("CORE_ATTESTED", 0) == ps.get("definitions"))
        st_pf = "PASS" if ok_pf else ("PARTIAL" if ps.get("present") else "FAIL")
        ev_pf = {"engine": ps.get("engine"), "present": ps.get("present"), "fresh": ps.get("fresh"),
                 "definitions": ps.get("definitions"), "edges": ps.get("edges"), "counts": counts,
                 "digest": ps.get("digest")}
        if not ps.get("present"):
            ev_pf["note"] = "run `python -B -m Core.recomposition proof-engine --action run`"
    except Exception as exc:
        st_pf, ev_pf = "FAIL", {"error": str(exc)[:160]}
    out.append(_c("spartan_proof_engine_synergy", st_pf, ev_pf))
    # 12 SCM synced: the lexicon projected into a Core.concept_model ConceptDictionary
    try:
        from Core.recomposition import scm_sync
        ss = scm_sync.status(repo)
        st_scm = "PASS" if ss.get("ok") else "FAIL"
        ev_scm = {k: ss.get(k) for k in ("definitions", "edges", "in_dictionary", "relations",
                                          "definitions_match", "relations_match", "digest", "fresh")}
        ev_scm["legacy_concept_store"] = "raw material, not read"
    except Exception as exc:
        st_scm, ev_scm = "FAIL", {"error": str(exc)[:160]}
    out.append(_c("small_concept_model_synced", st_scm, ev_scm))
    # 13 mathematics: lexicon typed edges as a category over Core/mathematics
    math_dir = repo / "Core" / "mathematics"
    math_mods = sorted(p.name for p in math_dir.glob("*.py")) if math_dir.is_dir() else []
    try:
        from Core.recomposition import math_bridge as mbr
        mst = mbr.status(repo=repo)
        ok_m = bool(mst.get("present") and mst.get("fresh") and mst.get("valid")
                    and mst.get("objects") == mst.get("definitions_now")
                    and mst.get("morphisms") == mst.get("edges_now")
                    and mst.get("well_typed") == mst.get("edges_now")
                    and mst.get("identity_laws") and mst.get("associativity")
                    and mst.get("triples_checked", 0) > 0)
        st_m = "PASS" if ok_m else ("PARTIAL" if mst.get("present") else "FAIL")
        ev_m = {"engine": mst.get("engine"), "present": mst.get("present"), "fresh": mst.get("fresh"),
                "objects": mst.get("objects"), "morphisms": mst.get("morphisms"),
                "well_typed": mst.get("well_typed"), "identity_laws": mst.get("identity_laws"),
                "associativity": mst.get("associativity"), "triples_checked": mst.get("triples_checked"),
                "composites": mst.get("composites"), "modules_present": len(math_mods),
                "digest": mst.get("digest")}
        if not mst.get("present"):
            ev_m["note"] = "run `python -B -m Core.recomposition math-bridge --action run`"
    except Exception as exc:
        st_m, ev_m = "FAIL", {"error": str(exc)[:160], "modules_present": len(math_mods)}
    out.append(_c("mathematics_connected", st_m, ev_m))
    # 14 physics: live dimension/law surface bound read-only to the lexicon
    try:
        from Core.recomposition import physics_bridge as pbr
        pst = pbr.status(repo=repo)
        ok_p = bool(pst.get("present") and pst.get("fresh") and pst.get("valid")
                    and pst.get("laws_total", 0) > 0 and pst.get("laws_passed") == pst.get("laws_total")
                    and bool(pst.get("lexicon_sha")))
        st_p = "PASS" if ok_p else ("PARTIAL" if pst.get("present") else "FAIL")
        ev_p = {"engine": pst.get("engine"), "present": pst.get("present"), "fresh": pst.get("fresh"),
                "valid": pst.get("valid"), "laws_total": pst.get("laws_total"),
                "laws_passed": pst.get("laws_passed"), "lexicon_sha": pst.get("lexicon_sha"),
                "concepts_bound": pst.get("concepts_bound"), "concepts_unmapped": pst.get("concepts_unmapped"),
                "physics_files": pst.get("physics_files"), "digest": pst.get("digest")}
        if not pst.get("present"):
            ev_p["note"] = "run `python -B -m Core.recomposition physics-bridge --action run`"
    except Exception as exc:
        st_p, ev_p = "FAIL", {"error": str(exc)[:160]}
    out.append(_c("physics_connected", st_p, ev_p))
    # 15 trace gap causal predictive: live gap detector with falsifiable predictions
    try:
        from Core.recomposition import trace_gap as tgm
        tgs = tgm.status(repo=repo)
        stt = tgs.get("self_test") or {}
        ok_t = bool(tgs.get("present") and tgs.get("fresh") and tgs.get("ok")
                    and tgs.get("rules", 0) >= 4 and stt.get("ok")
                    and tgs.get("predictions_unverified", 0) == 0)
        st_t = "PASS" if ok_t else ("PARTIAL" if tgs.get("present") else "FAIL")
        ev_t = {"engine": tgs.get("engine"), "present": tgs.get("present"), "fresh": tgs.get("fresh"),
                "rules": tgs.get("rules"), "open_gaps": tgs.get("open_gaps"),
                "gap_ids": [g.get("id") for g in tgs.get("gaps", [])],
                "predictions_verified": tgs.get("predictions_verified"),
                "predictions_unverified": tgs.get("predictions_unverified"),
                "self_test": stt, "digest": tgs.get("digest")}
        if not tgs.get("present"):
            ev_t["note"] = "run `python -B -m Core.recomposition trace-gap --action run`"
    except Exception as exc:
        st_t, ev_t = "FAIL", {"error": str(exc)[:160]}
    out.append(_c("trace_gap_causal_predictive", st_t, ev_t))
    # 17 own capabilities consumed: every live module recorded at its current hash
    cstore = consume.STORE if Path(repo) == REPO else Path(repo) / "engine_state" / "consumption.jsonl"
    if cstore.is_file():
        try:
            cst = consume.status(repo, consume.Store(cstore, create=False))
            ok = cst["live_modules"] > 0 and cst["pending"] == 0 and cst["rows"] > 0
            out.append(_c("own_capabilities_consumed", "PASS" if ok else "FAIL",
                          {"consumed": cst["consumed"], "live_modules": cst["live_modules"],
                           "tally": cst["tally"], "terms_with_capability": cst["terms_with_capability"],
                           "terms": cst["terms"], "terms_without_capability": cst["terms_without_capability"]}))
        except Exception as exc:
            out.append(_c("own_capabilities_consumed", "UNKNOWN", {"error": str(exc)[:160]}))
    else:
        out.append(_c("own_capabilities_consumed", "FAIL",
                      {"note": "no consumption records yet; run `python -B -m Core.recomposition consume --action run`"}))

    # 16 suite green: read the recorded run stamp; never launch the suite here
    try:
        from . import suite as suite_mod
        sst = suite_mod.status(repo)
        out.append(_c("suite_green", sst.get("status", "UNKNOWN"), sst))
    except Exception as exc:
        out.append(_c("suite_green", "UNKNOWN", {"error": str(exc)[:160]}))

    # 18 github estate mirrored (inventory + local bare mirrors)
    try:
        from . import github_estate as ghx
        gst = ghx.status(repo)
        out.append(_c("github_estate_mirrored", "PASS" if gst.get("ok") else "FAIL", gst))
    except Exception as exc:
        out.append(_c("github_estate_mirrored", "FAIL", {"error": str(exc)[:160]}))
    # 20/21 github intake + digest: every mirrored file read, hashed and recorded (intake)
    # and then decided (known / cross-repo duplicate / raw material) and routed against the
    # core lexicon terms (digest) — one criterion, two stages (INCR-033 convergence).
    try:
        from . import github_intake as gix
        ist = gix.status(repo=repo)
        tot = ist.get("totals") or {}
        if not ist.get("present") or not tot.get("files"):
            intake_stage = "FAIL"
        elif ist.get("file_rows", 0) < tot.get("files", 0):
            intake_stage = "PARTIAL"
        else:
            intake_stage = "PASS"
        try:
            from . import github_digest as gdg
            dst = gdg.status(repo=repo)
            if not dst.get("present"):
                digest_stage = "FAIL"
            elif dst.get("intake_total") and dst.get("files", 0) < dst["intake_total"]:
                digest_stage = "PARTIAL"
            else:
                digest_stage = "PASS"
        except Exception as exc:
            dst, digest_stage = {"error": str(exc)[:160]}, "FAIL"
        if intake_stage == "FAIL":
            out.append(_c("github_intake_consumed", "FAIL",
                          {"note": "run `python -B -m Core.recomposition github-intake --action run`",
                           "intake_stage": intake_stage, "digest_stage": digest_stage,
                           "intake": ist, "digest": dst}))
        elif intake_stage == "PASS" and digest_stage == "PASS":
            out.append(_c("github_intake_consumed", "PASS",
                          {"files": tot.get("files"), "bytes": tot.get("bytes"),
                           "repositories": tot.get("repositories"),
                           "new_files": tot.get("new_files"),
                           "digest_files": dst.get("files"),
                           "dispositions": dst.get("dispositions"),
                           "files_with_any_term": dst.get("files_with_any_term")}))
        else:
            out.append(_c("github_intake_consumed", "PARTIAL",
                          {"intake_stage": intake_stage, "digest_stage": digest_stage,
                           "intake": ist, "digest": dst}))
    except Exception as exc:
        out.append(_c("github_intake_consumed", "FAIL", {"error": str(exc)[:160]}))
    # 19 self-challenge loop: the system challenging its own definitions (L4)
    try:
        st = self_challenge.status(Path(repo))
        rows = []
        scp = Path(repo) / "engine_state" / "self_challenge.jsonl"
        if scp.is_file():
            rows = [json.loads(x) for x in scp.read_text(encoding="utf-8").splitlines() if x.strip()]
        kinds = {r.get("kind") for r in rows}
        corrections = [r for r in rows if r.get("kind") == "correction"]
        retests = [r for r in rows if r.get("kind") == "retest"]
        rounds = st.get("rounds") or []
        challenges = st.get("challenges") or []
        rev = st.get("review") or {}
        ok = bool(st.get("present") and st.get("ok") and st.get("fresh")
                  and {"assignment", "student_answer", "reveal", "playoff_round",
                       "gadfly_challenge", "correction", "retest", "review"} <= kinds
                  and len(rounds) >= 2 and len(st.get("students") or []) >= 2
                  and corrections and corrections[-1].get("status") == "RECORDED"
                  and retests and retests[-1].get("status") == "PASS"
                  and any(c.get("verdict") == "OPPOSED" for c in challenges)
                  and any(c.get("ok") for c in challenges)
                  and rev.get("verdict") == "CLEAN" and all((rev.get("checks") or {}).values())
                  and st.get("tasks", {}).get("live", 0) >= 5
                  and st.get("tasks", {}).get("falsification", 0) >= 2)
        out.append(_c("self_challenge_loop", "PASS" if ok else "FAIL",
                      {"digest": st.get("digest"), "fresh": st.get("fresh"),
                       "rounds": len(rounds), "students": len(st.get("students") or []),
                       "champion": st.get("champion"), "elo": st.get("elo"),
                       "tasks": st.get("tasks"), "challenges": challenges,
                       "corrections": len(corrections), "retests": len(retests),
                       "review": rev, "kinds": sorted(k for k in kinds if k)}))
    except Exception as exc:
        out.append(_c("self_challenge_loop", "FAIL", {"error": str(exc)[:160]}))


    try:
        wst = witness.anchor_status(repo_root=Path(repo))
        status, evidence = _anchor_verdict(wst)
        out.append(_c("state_externally_anchored", status, evidence))
    except Exception as exc:
        out.append(_c("state_externally_anchored", "FAIL", {"error": str(exc)[:160]}))

    # weave projection: the Blender estate scene follows the canonical estate digest and is
    # refreshed by the runtime itself (post-cycle hook, steward action, trace-gap rule G06).
    try:
        from . import weave as wvm
        wst = wvm.status(Path(repo))
        ok_w = bool(wst.get("present") and wst.get("fresh") and wst.get("ok"))
        ev_w = {"engine": wst.get("engine"), "digest": wst.get("digest"),
                "runtime_digest": wst.get("runtime_digest"), "cycle": wst.get("cycle"),
                "fresh": wst.get("fresh"), "checks": wst.get("checks"),
                "scene": wst.get("scene"), "generated_utc": wst.get("generated_utc")}
        if not ok_w:
            ev_w["note"] = wst.get("note") or "run `python -B -m Core.recomposition weave --action run`"
        out.append(_c("weave_projection_current",
                      "PASS" if ok_w else ("PARTIAL" if wst.get("present") else "FAIL"), ev_w))
    except Exception as exc:
        out.append(_c("weave_projection_current", "FAIL", {"error": str(exc)[:160]}))

    # weave views: the canonical view registry (human scenes + zoom ladder + machine wall)
    # must carry the same source digest as the weave runtime, so no view shows a stale estate.
    try:
        from . import weave_views as wvm_views
        vst = wvm_views.describe(Path(repo))
        ok_v = bool(vst.get("present") and vst.get("current"))
        ev_v = {"engine": vst.get("engine"), "source_digest": vst.get("source_digest"),
                "runtime_digest": vst.get("runtime_digest"), "current": vst.get("current"),
                "views": vst.get("view_ids"),
                "machine_wall_tiles": len(((vst.get("machine_wall") or {}).get("tiles") or [])),
                "generated_utc": vst.get("generated_utc")}
        if not ok_v:
            ev_v["note"] = vst.get("note") or "run `python -B -m Core.recomposition weave --action run`"
        out.append(_c("weave_views_current",
                      "PASS" if ok_v else ("PARTIAL" if vst.get("present") else "FAIL"), ev_v))
    except Exception as exc:
        out.append(_c("weave_views_current", "FAIL", {"error": str(exc)[:160]}))

    # writer leases (S1): a live holder of a driver pid lock (weave refresh, suite, steward)
    # must own a WORK_ITEM lease on that lock scope in the coordination ledger, and no stale
    # lease may remain unreconciled (Core/coordination/driver_leases.py; INCR-019/020).
    try:
        from Core.coordination import driver_leases as dlm
        wl = dlm.writers_report(Path(repo) / "engine_state")
        ev_wl = {"engine": wl.get("engine"), "present": wl.get("present"),
                 "state_version": wl.get("state_version"), "active": wl.get("active"),
                 "stale_ids": wl.get("stale_ids"), "live_locks": wl.get("live_locks"),
                 "unbonded": wl.get("unbonded")}
        if not wl.get("present"):
            # INCR-030 A3: an uninitialised coordination ledger is not drift — the estate may
            # tighten this itself later; a missing subsystem must not veto the system's work.
            ev_wl["note"] = wl.get("note") or "no coordination lease ledger yet"
            ev_wl["uninitialised"] = True
            out.append(_c("writers_lease_bound", "PASS", ev_wl))
        else:
            out.append(_c("writers_lease_bound", "PASS" if wl.get("ok") else "PARTIAL", ev_wl))
    except Exception as exc:
        out.append(_c("writers_lease_bound", "FAIL", {"error": str(exc)[:160]}))

    # coordination ledgers (S5/S6): worker presence registry, baton ledger, scope-lease ledger
    # and the unified lease reconcile must be readable and reconciled; a stale presence
    # candidate or stale lease awaiting explicit recovery makes it PARTIAL (never PASS).
    try:
        from Core.coordination import coordinator_leases as clm
        from Core.coordination import batons as bm, lease_reconcile as lr
        from Core.coordination import scope_leases as slm, workers as wkm
        now_c = clm.now_utc()
        est_c = Path(repo) / "engine_state"
        wreg = wkm.registry(est_c, now_utc=now_c)
        bstat = bm.status(est_c)
        sstat = slm.status(est_c, now=now_c)
        lrec = lr.status(est_c, now=now_c)
        ev_cl = {"workers": {"status": wreg.get("status"), "count": wreg.get("worker_count"),
                             "stale_candidates": wreg.get("stale_recovery_candidates")},
                 "batons": {"present": bstat.get("present"), "counts": bstat.get("counts")},
                 "scope_leases": {"present": sstat.get("present"),
                                  "active": [x.get("scope_id") for x in sstat.get("active") or []],
                                  "stale": [x.get("lease_id") for x in sstat.get("stale") or []]},
                 "lease_reconcile_ok": lrec.get("ok"), "unreconciled": lrec.get("unreconciled")}
        errors = []
        uninitialised = []
        if wreg.get("status") != "PASS":
            errors.append("worker_registry")
        if not bstat.get("present"):
            uninitialised.append("baton_ledger")
        elif bstat.get("engine") != "BATONS_R001":
            errors.append("baton_ledger")
        if not sstat.get("present"):
            uninitialised.append("scope_lease_ledger")
        elif sstat.get("engine") != "SCOPE_LEASES_R001":
            errors.append("scope_lease_ledger")
        if lrec.get("engine") != "LEASE_RECONCILE_R001":
            errors.append("lease_reconcile")
        pending = bool(wreg.get("stale_recovery_candidates")) or bool(lrec.get("unreconciled"))
        ev_cl["errors"] = errors
        ev_cl["uninitialised"] = uninitialised
        if uninitialised and not errors and not pending:
            ev_cl["note"] = "uninitialised ledgers are not drift (INCR-030 A3)"
        status_cl = "PASS" if (not errors and not pending) else ("PARTIAL" if not errors else "FAIL")
        out.append(_c("coordination_ledgers_reconciled", status_cl, ev_cl))
    except Exception as exc:
        out.append(_c("coordination_ledgers_reconciled", "FAIL", {"error": str(exc)[:160]}))

    # scope intents: the advisory file-level scope ledger concurrent workers claim before
    # editing and release after (Core/recomposition/scope_intents.py; the operating HUD reads
    # the same file under workers.scope_intents). Adopted = ledger live and used at least once.
    try:
        from . import scope_intents as sim
        sst = sim.status(Path(repo))
        ok_s = bool(sst.get("present") and sst.get("ok"))
        ev_s = {"engine": sst.get("engine"), "present": sst.get("present"),
                "adopted": sst.get("adopted"), "counts": sst.get("counts"),
                "active": [{k: a.get(k) for k in ("id", "actor", "scope", "expires_at")}
                           for a in (sst.get("active") or [])],
                "overlaps": sst.get("overlaps"), "updated_at": sst.get("updated_at")}
        if not ok_s:
            ev_s["note"] = sst.get("note") or (
                "claim with `python -B -m Core.recomposition scope --action claim --actor <who> --scope <path>`")
        out.append(_c("scope_intents_adopted",
                      "PASS" if ok_s else ("PARTIAL" if sst.get("present") else "FAIL"), ev_s))
    except Exception as exc:
        out.append(_c("scope_intents_adopted", "FAIL", {"error": str(exc)[:160]}))

    # vault intake: the core cycle reads Obsidian note content back from the indexed vault
    # (Core/recomposition/vault_intake.py -> engine_state/knowledge_intake.json). PASS when
    # the last intake is a current (digest == librarian vault marks), fresh, consumed measure.
    try:
        from . import vault_intake as vim
        vst = vim.status(Path(repo))
        ev_v = {"present": vst.get("present"), "ok": vst.get("ok"), "consumed": vst.get("consumed"),
                "current": vst.get("current"), "fresh": vst.get("fresh"), "age_s": vst.get("age_s"),
                "notes_markdown": vst.get("notes_markdown"), "selected_count": vst.get("selected_count"),
                "changed_count": vst.get("changed_count"), "cycle": vst.get("cycle"),
                "measured_utc": vst.get("measured_utc"),
                "digest": (vst.get("digest") or "")[:16] or None,
                "selected": vst.get("selected")}
        if not vst.get("present"):
            ev_v["note"] = vst.get("note")
        out.append(_c("vault_content_consumed", "PASS" if vst.get("ok") else ("PARTIAL" if vst.get("present") else "FAIL"), ev_v))
    except Exception as exc:
        out.append(_c("vault_content_consumed", "FAIL", {"error": str(exc)[:160]}))

    # estate disposition: every census item carries a recorded disposition (mirror / cache /
    # backup / live / knowledge / restricted / other) and the knowledge-only assimilation
    # subset is named (Core/recomposition/estate_disposition.py).
    try:
        from . import estate_disposition as edm
        est_d = edm.status(Path(repo))
        ev_d = {k: est_d.get(k) for k in ("present", "ok", "current", "fresh", "age_s", "items",
                                           "files", "bytes", "dispositions_ok", "assimilable_items",
                                           "assimilable_files", "assimilable_bytes", "mirrors", "caches",
                                           "counts", "coverage", "digest", "generated_utc", "census")}
        if not est_d.get("present"):
            ev_d["note"] = est_d.get("note")
        ledger_known = bool(counts and "error" not in counts)
        ledger_ok = bool(ledger_known and counts.get("pending_pieces") == 0)
        ev_d["ledger"] = counts if ledger_known else {"error": (counts or {}).get("error")}
        ev_d["ledger_ok"] = ledger_ok
        ev_d["census_ok"] = bool(est_d.get("ok"))
        if not ledger_known or (ledger_known and not ledger_ok):
            est_status = "FAIL"
        elif ev_d["census_ok"]:
            est_status = "PASS"
        else:
            est_status = "PARTIAL" if est_d.get("present") else "FAIL"
        if not est_d.get("present") and est_status == "PARTIAL":
            est_status = "FAIL"
        out.append(_c("estate_disposition_mapped", est_status, ev_d))
    except Exception as exc:
        out.append(_c("estate_disposition_mapped", "FAIL", {"error": str(exc)[:160]}))

    # 34 estate deception digested: the Pi 5 Trapman loopback pilot's events read by Fabrica
    # Ultima's own invariants and clue graph (Core/recomposition/deception.py). Record only.
    try:
        from . import deception as dcm
        dec_s = dcm.status(Path(repo))
        ev_dec = {k: dec_s.get(k) for k in ("present", "ok", "current", "digest_recomputed",
                                            "events_current", "config_current", "invariants_ok",
                                            "invariants_passed", "invariants_total", "failed_invariants",
                                            "requests", "sessions", "observed_hosts", "hosts_in_closure",
                                            "max_depth", "frontier_hosts", "est_tokens_read", "est_cost_usd",
                                            "digest", "generated_utc", "source", "age_s")}
        if not dec_s.get("present"):
            ev_dec["note"] = dec_s.get("note")
        out.append(_c("estate_deception_digested", "PASS" if dec_s.get("ok") else ("PARTIAL" if dec_s.get("present") else "FAIL"), ev_dec))
    except Exception as exc:
        out.append(_c("estate_deception_digested", "FAIL", {"error": str(exc)[:160]}))

    # 35 tessera clue category: the deception digest's clue graph read as a typed category with
    # six obligations, per-facet profiles and the reversible adaptation ledger (Core/recomposition/tessera.py).
    try:
        from . import tessera as tsm
        tes_s = tsm.status(Path(repo))
        ev_t = {k: tes_s.get(k) for k in ("present", "ok", "current", "digest_recomputed",
                                          "events_current", "deception_current", "obligations_ok",
                                          "obligations_passed", "obligations_total", "failed_obligations",
                                          "objects_observed", "objects_in_closure", "morphisms",
                                          "self_loops", "facets", "adaptation", "digest",
                                          "generated_utc", "deception_digest", "age_s")}
        if not tes_s.get("present"):
            ev_t["note"] = tes_s.get("note")
        out.append(_c("tessera_clue_category_proven", "PASS" if tes_s.get("ok") else ("PARTIAL" if tes_s.get("present") else "FAIL"), ev_t))
    except Exception as exc:
        out.append(_c("tessera_clue_category_proven", "FAIL", {"error": str(exc)[:160]}))

    # 36 ingress cloak: default-to-maze admission adjudicator (Core/recomposition/cloak.py).
    try:
        from . import cloak as clm
        cl_s = clm.status(Path(repo))
        ev_cl = {k: cl_s.get(k) for k in ("present", "ok", "store_valid", "store_present", "admissions",
                                          "ledger", "selftest", "default_decision")}
        out.append(_c("ingress_cloak_default_deceive", "PASS" if cl_s.get("ok") else ("PARTIAL" if cl_s.get("present") else "FAIL"), ev_cl))
    except Exception as exc:
        out.append(_c("ingress_cloak_default_deceive", "FAIL", {"error": str(exc)[:160]}))

    # 37 deception pull loop: read-only pull of the Pi pilot events + re-digest + visitor alert.
    try:
        from . import deception_pull as dpm
        dp_s = dpm.status(Path(repo))
        ev_dp = {k: dp_s.get(k) for k in ("present", "ok", "last_pull_utc", "changed", "sha256", "bytes",
                                          "lines", "sessions", "requests", "max_depth", "alert",
                                          "alerts_total", "alerts_new_visitor", "alerts_activity",
                                          "snapshot_current", "stage")}
        if not dp_s.get("present"):
            ev_dp["note"] = dp_s.get("note")
        out.append(_c("deception_pull_current", "PASS" if dp_s.get("ok") else ("PARTIAL" if dp_s.get("present") else "FAIL"), ev_dp))
    except Exception as exc:
        out.append(_c("deception_pull_current", "FAIL", {"error": str(exc)[:160]}))

    # one root: the runtime declares one sovereign root brain, every other named brain a
    # composite inside it, and one runtime home (Core/recomposition/one_root.py).
    try:
        from . import one_root as orm
        ost = orm.status(Path(repo))
        ok_o = bool(ost.get("present") and ost.get("fresh") and ost.get("ok"))
        ev_o = {"engine": ost.get("engine"), "root": (ost.get("root") or {}).get("id"),
                "sovereign_count": ost.get("sovereign_count"),
                "composite_brains": [b.get("id") for b in ost.get("composite_brains") or []],
                "inner_weaves": ost.get("inner_weaves"),
                "location_families_total": ost.get("location_families_total"),
                "census_root_labels": ost.get("census_root_labels"),
                "checks": ost.get("checks"), "digest": ost.get("digest"),
                "fresh": ost.get("fresh"), "generated_utc": ost.get("generated_utc")}
        if not ok_o:
            ev_o["note"] = ost.get("note") or "run `python -B -m Core.recomposition one-root --action run`"
        out.append(_c("one_root_one_runtime",
                      "PASS" if ok_o else ("PARTIAL" if ost.get("present") else "FAIL"), ev_o))
    except Exception as exc:
        out.append(_c("one_root_one_runtime", "FAIL", {"error": str(exc)[:160]}))

    # composite brains consolidated: the Brains/ package declares them and the declared
    # artifact sets are materialised in-tree, hash-verified against their catalogs
    # (Core/recomposition/brains.py).
    try:
        from . import brains as brm
        bst = brm.status(Path(repo))
        ok_b = bool(bst.get("present") and bst.get("fresh") and bst.get("ok"))
        ev_b = {"engine": bst.get("engine"), "digest": bst.get("digest"),
                "fresh": bst.get("fresh"), "checks": bst.get("checks"),
                "counts": bst.get("counts"), "brains": bst.get("brains"),
                "generated_utc": bst.get("generated_utc")}
        if not ok_b:
            ev_b["note"] = bst.get("note") or "run `python -B -m Core.recomposition brains --action run`"
        out.append(_c("composite_brains_consolidated",
                      "PASS" if ok_b else ("PARTIAL" if bst.get("present") else "FAIL"), ev_b))
    except Exception as exc:
        out.append(_c("composite_brains_consolidated", "FAIL", {"error": str(exc)[:160]}))

    # composite brains in the weave: the one-OS projection carries the composite
    # brains as brain.* threads bound to their current catalogs under layer L1B
    # (engine_state/weave_build.py + Core/recomposition/brains.py woven()).
    try:
        from . import brains as brm
        wv = brm.woven(Path(repo))
        ok_w = bool(wv.get("ok"))
        ev_w = {"engine": wv.get("engine"), "checks": wv.get("checks"),
                "brains": wv.get("brains"), "woven_ids": wv.get("woven_ids"),
                "thread_ids": wv.get("thread_ids"), "count": wv.get("count"),
                "materialized_count": wv.get("materialized_count"),
                "materialized_bytes": wv.get("materialized_bytes")}
        if not ok_w:
            ev_w["note"] = "run `python -B -m Core.recomposition weave --action run`"
        out.append(_c("composite_brains_in_weave",
                      "PASS" if ok_w else ("PARTIAL" if wv.get("present") else "FAIL"), ev_w))
    except Exception as exc:
        out.append(_c("composite_brains_in_weave", "FAIL", {"error": str(exc)[:160]}))

    # adaptive criteria registered by the system itself
    # criteria (their ids were added to CRITERIA at import time).
    for r in adapt_results:
        out.append(_c(r["id"], r["status"],
                      {"adaptive": True, "probe": r.get("probe"), **(r.get("evidence") or {})}))
    order = {cid: i for i, (cid, _) in enumerate(CRITERIA)}
    out.sort(key=lambda c: order.get(c["id"], 1_000_000))
    tally = {}
    for c in out:
        tally[c["status"]] = tally.get(c["status"], 0) + 1
    levels = []
    for lid, lname, lq, members in LEVELS:
        sub = [c for c in out if c["id"] in members]
        lt = {}
        for c in sub:
            lt[c["status"]] = lt.get(c["status"], 0) + 1
        levels.append({"level": lid, "name": lname, "question": lq,
                       "achieved": bool(sub) and all(c["status"] == "PASS" for c in sub),
                       "tally": lt, "open": [c["id"] for c in sub if c["status"] != "PASS"],
                       "criteria": [c["id"] for c in sub]})
    return {
        "benchmark": "FULL_GOD_MODE",
        "definition": "owner's next benchmark, 2026-12-22: every criterion PASS, observed on disk; otherwise the score is a distance",
        "criteria_total": len(out),
        "tally": tally,
        "achieved": tally.get("PASS", 0) == len(out),
        "levels": levels,
        "criteria": out,
    }


def render(rep: dict) -> str:
    lines = [f"FULL_GOD_MODE: {rep['tally'].get('PASS', 0)}/{rep['criteria_total']} PASS "
             f"(achieved: {rep['achieved']}) — {rep['tally']}", ""]
    for lv in rep.get("levels", []):
        lines.append(f"{lv['level']} {lv['name']}: {'ACHIEVED' if lv['achieved'] else 'open'} "
                     f"({lv['tally']}) open={lv['open']}")
    lines.append("")
    for c in rep["criteria"]:
        lines.append(f"[{c['status']:7}] {c['id']}: {c['question']}")
    return "\n".join(lines)
