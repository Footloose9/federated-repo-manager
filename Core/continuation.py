"""Native continuation note: regenerate ``Knowledge/NOW.md`` from observed state.

The point of this module is that a fresh session — Hermes, OpenClaw, or any
other worker — reads the native setup, not a conversation, to learn where the
work stands:

    python -B -m Core.continuation

The *verified* section of NOW.md is derived only from what can be observed on
disk right now (git HEAD, cycle counter, archaeology ledger counts, newest
Knowledge reports). Nothing in it is remembered or asserted from chat history.
The *active increment* section is owner-directed prose carried forward verbatim
between HTML comment markers; it is the one part a worker maintains by hand and
this generator never invents.

Read-only with respect to every observed surface except NOW.md itself.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NOW_PATH = REPO / "Knowledge" / "NOW.md"

BEGIN = "<!-- ACTIVE_INCREMENT_BEGIN -->"
END = "<!-- ACTIVE_INCREMENT_END -->"

_DEFAULT_ACTIVE = (
    "No active increment is recorded in this native note. Read the newest "
    "report in `Knowledge/` and the outstanding items it lists, then ask the "
    "Human Principal which increment to run."
)


def _git(repo: Path, *args: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover
        return f"<git unavailable: {exc}>"
    if out.returncode != 0:
        return f"<git error: {out.stderr.strip()[:200]}>"
    return out.stdout.strip()


def read_active_block(path: Path) -> str | None:
    """Return the prose between the active-increment markers, or None."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(
        re.escape(BEGIN) + r"\n?(.*?)\n?" + re.escape(END), text, re.DOTALL
    )
    return m.group(1).strip() if m else None


def observe_state(repo: Path = REPO) -> dict:
    """Collect only what is observable right now. Never raises on a missing surface."""
    state: dict = {}
    state["repo"] = str(repo)
    state["git_head"] = _git(repo, "rev-parse", "HEAD")
    state["git_subject"] = _git(repo, "log", "-1", "--format=%h %ad %s",
                                 "--date=short")
    porcelain = _git(repo, "status", "--porcelain")
    state["git_dirty_files"] = len([l for l in porcelain.splitlines() if l.strip()]) \
        if not porcelain.startswith("<git") else None
    state["git_branch"] = _git(repo, "branch", "--show-current")

    cc = repo / "engine_state" / "cycle_count.json"
    try:
        state["cycle_count"] = int(json.loads(cc.read_text(encoding="utf-8"))["cycle_count"])
    except (OSError, ValueError, KeyError, TypeError):
        state["cycle_count"] = None

    ledger = repo / "engine_state" / "archaeology_ledger.db"
    state["ledger"] = None
    if ledger.is_file():
        try:
            import sqlite3
            conn = sqlite3.connect(
                "file:" + ledger.as_posix() + "?mode=ro", uri=True, timeout=5.0
            )
            try:
                occ = conn.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0]
                hashes = conn.execute(
                    "SELECT COUNT(DISTINCT content_sha256) FROM occurrence"
                ).fetchone()[0]
                events = conn.execute("SELECT COUNT(*) FROM event").fetchone()[0]
                decisions = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
            finally:
                conn.close()
            state["ledger"] = {
                "path": ledger.relative_to(repo).as_posix(),
                "occurrences": occ, "distinct_hashes": hashes,
                "events": events, "decisions": decisions,
            }
        except Exception as exc:  # observed surface, report honestly
            state["ledger"] = {"path": str(ledger), "error": str(exc)[:200]}

    reports = []
    kdir = repo / "Knowledge"
    if kdir.is_dir():
        for p in kdir.glob("R*.md"):
            if not re.match(r"^R\d", p.name):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            reports.append((st.st_mtime, p))
    reports.sort(reverse=True)
    latest = []
    for mtime, p in reports[:5]:
        title = ""
        try:
            with p.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.startswith("#"):
                        title = line.lstrip("#").strip()
                        break
        except OSError:
            pass
        latest.append({
            "file": "Knowledge/" + p.name,
            "title": title,
            "modified": _dt.datetime.fromtimestamp(mtime).isoformat(timespec="seconds"),
        })
    state["lexicon"] = None
    lex = repo / "engine_state" / "lexicon.jsonl"
    if lex.is_file():
        try:
            from Core.recomposition import lexicon as _lex
            store = _lex.Store(lex, create=False)
            rep = _lex.verify(store)
            state["lexicon"] = {
                "path": lex.relative_to(repo).as_posix(),
                "definitions": rep["definitions"], "edges": rep["edges"],
                "ok": rep["ok"], "stale": len(rep["stale"]),
                "stale_edges": len(rep["stale_edges"]),
                "terms": sorted(store.definitions),
            }
        except Exception as exc:  # observed surface, report honestly
            state["lexicon"] = {"path": str(lex), "error": str(exc)[:200]}
    try:
        from Core.recomposition import consume
        cs = consume.STORE if repo == consume.REPO else repo / "engine_state" / "consumption.jsonl"
        if cs.is_file():
            cst = consume.status(repo, consume.Store(cs, create=False))
            state["consumption"] = {"consumed": cst["consumed"], "live_modules": cst["live_modules"],
                                    "pending": cst["pending"], "tally": cst["tally"],
                                    "terms_with_capability": cst["terms_with_capability"], "terms": cst["terms"]}
        else:
            state["consumption"] = {"consumed": 0, "live_modules": 0, "pending": 0,
                                    "note": "consumption has not started"}
    except Exception as exc:
        state["consumption"] = {"error": str(exc)[:200]}
    try:
        from Core.recomposition import local_bridge
        ls = local_bridge.STORE if repo == local_bridge.REPO else repo / "engine_state" / "local_lm_exchanges.jsonl"
        lbst = local_bridge.status(repo=repo, store_path=ls)
        state["local_bridge"] = {"exchanges": lbst["exchanges"], "completed": lbst["completed"],
                                 "models_answered": lbst["models_answered"],
                                 "order": "authority_effect NONE; responses are HYPOTHESIS"}
    except Exception as exc:
        state["local_bridge"] = {"error": str(exc)[:200]}
    try:
        from Core.recomposition import scm_sync
        sc = scm_sync.status(repo)
        state["scm_sync"] = {"ok": bool(sc.get("ok")), "definitions": sc.get("definitions", 0),
                             "edges": sc.get("edges", 0), "relations": sc.get("relations", 0),
                             "in_dictionary": sc.get("in_dictionary", 0)}
    except Exception as exc:
        state["scm_sync"] = {"error": str(exc)[:200]}
    try:
        from Core.recomposition import github_estate
        gs = github_estate.status(repo)
        state["github_estate"] = {"ok": bool(gs.get("ok")), "repositories": gs.get("repositories", 0),
                                  "mirrored": gs.get("mirrored", 0), "private": gs.get("private", 0),
                                  "missing": gs.get("missing", []), "mirror_root": gs.get("mirror_root")}
    except Exception as exc:
        state["github_estate"] = {"error": str(exc)[:200]}
    try:
        from Core.recomposition import github_intake
        gi = github_intake.status(repo=repo)
        state["github_intake"] = {"present": gi.get("present", False),
                                  "files": (gi.get("totals") or {}).get("files", 0),
                                  "new_files": (gi.get("totals") or {}).get("new_files", 0),
                                  "repositories": len(gi.get("repositories", []))}
    except Exception as exc:
        state["github_intake"] = {"error": str(exc)[:200]}
    try:
        from Core.recomposition import godmode
        g = godmode.evaluate(repo)
        state["godmode"] = {"pass": g["tally"].get("PASS", 0), "total": g["criteria_total"],
                            "achieved": g["achieved"],
                            "not_pass": [c["id"] for c in g["criteria"] if c["status"] != "PASS"]}
    except Exception as exc:
        state["godmode"] = {"error": str(exc)[:200]}
    state["latest_reports"] = latest
    return state


def render(state: dict, active: str | None, *, generated_at: str | None = None) -> str:
    generated_at = generated_at or _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    L: list[str] = []
    L.append("# NOW — Fabrica Ultima state of play (native continuation entry)")
    L.append("")
    L.append(f"Generated {generated_at} by `python -B -m Core.continuation` from state "
             "observed on disk. The verified block below is never remembered from a "
             "conversation; the active increment is owner-directed prose carried forward "
             "between markers. This note is a projection, not an authority: "
             "`SPARTAN_300_AGENTS.md` governs.")
    L.append("")
    L.append("A fresh session continues by reading, in this order: "
             "`SPARTAN_300_AGENTS.md` -> this file -> the latest report it names.")
    L.append("")
    L.append("## Active increment (owner-directed, in progress)")
    L.append("")
    L.append(BEGIN)
    L.append((active if active is not None else _DEFAULT_ACTIVE).strip())
    L.append(END)
    L.append("")
    L.append("## Verified current state (observed on disk)")
    L.append("")
    L.append(f"- Repository: `{state['repo']}` (branch `{state.get('git_branch') or '(detached)'}`)")
    L.append(f"- Git HEAD: `{state['git_subject']}` (`{state['git_head']}`)")
    dirty = state.get("git_dirty_files")
    L.append(f"- Working tree: {'clean' if dirty == 0 else (str(dirty) + ' changed path(s)') if dirty is not None else 'unknown'}")
    L.append(f"- Runtime cycle: {state['cycle_count'] if state['cycle_count'] is not None else 'unknown'}")
    led = state.get("ledger")
    if led and "error" not in led:
        L.append(f"- Archaeology ledger `{led['path']}`: {led['occurrences']} occurrences, "
                 f"{led['distinct_hashes']} distinct hashes, {led['events']} events, "
                 f"{led['decisions']} decisions")
    elif led:
        L.append(f"- Archaeology ledger: unavailable ({led['error']})")
    else:
        L.append(f"- Archaeology ledger: not present")
    lex = state.get("lexicon")
    if lex and "error" not in lex:
        L.append(f"- Core-attested lexicon `{lex['path']}`: {lex['definitions']} terms, "
                 f"{lex['edges']} typed edges, verify {'ok' if lex['ok'] else 'FAILED'} "
                 f"({lex['stale']} stale source(s), {lex['stale_edges']} stale edge(s))")
        L.append("  Terms: " + ", ".join(f"`{t}`" for t in lex["terms"]))
        L.append("- Semantics commands: `python -B -m Core.recomposition lexicon "
                 "--action verify|list|show --term <T>|translate --term <T>|"
                 "from-human --text <S>|propagate`")
    elif lex:
        L.append(f"- Core-attested lexicon: unavailable ({lex['error']})")
    cn = state.get("consumption")
    if cn and "error" not in cn and "note" not in cn:
        L.append(f"- Own-capability self-consumption: {cn['consumed']}/{cn['live_modules']} live modules recorded "
                 f"({cn['pending']} pending); dispositions {cn['tally']}; anchored terms named by code: "
                 f"{cn['terms_with_capability']}/{cn['terms']}")
        L.append("- Self-consumption command: `python -B -m Core.recomposition consume --action status|step|run`")
    elif cn and "error" not in cn:
        L.append(f"- Own-capability self-consumption: {cn['note']}")
    elif cn:
        L.append(f"- Own-capability self-consumption: unavailable ({cn['error']})")
    gm = state.get("godmode")
    if gm and "error" not in gm:
        L.append(f"- Full-god-mode benchmark: {gm['pass']}/{gm['total']} criteria PASS "
                 f"(achieved: {gm['achieved']}); not yet PASS: " + ", ".join(f"`{i}`" for i in gm["not_pass"]))
        L.append("- Benchmark monitor: `python -B -m Core.recomposition godmode`")
    elif gm:
        L.append(f"- Full-god-mode benchmark: unavailable ({gm['error']})")
    lbx = state.get("local_bridge")
    if lbx and "error" not in lbx:
        L.append(f"- Local language-model bridge: {lbx['completed']}/{lbx['exchanges']} recorded exchanges "
                 f"answered by {lbx['models_answered'] or 'no model yet'} ({lbx['order']})")
        L.append("- Local-model command: `python -B -m Core.recomposition local-bridge --action status|ask [--model M] [--term T]`")
    elif lbx:
        L.append(f"- Local language-model bridge: unavailable ({lbx['error']})")
    scx = state.get("scm_sync")
    if scx and "error" not in scx:
        L.append(f"- SCM concept layer: {'in sync' if scx['ok'] else 'OUT OF SYNC'} "
                 f"({scx['in_dictionary']} concepts, {scx['relations']}/{scx['edges']} relations; legacy concept_store not read)")
        L.append("- SCM sync command: `python -B -m Core.recomposition scm-sync --action status|sync`")
    elif scx:
        L.append(f"- SCM concept layer: unavailable ({scx['error']})")
    ghx = state.get("github_estate")
    if ghx and "error" not in ghx:
        L.append(f"- GitHub estate: {ghx['mirrored']}/{ghx['repositories']} repositories mirrored locally "
                 f"({ghx['private']} private) at `{ghx['mirror_root']}`; missing: {', '.join(ghx['missing']) or 'none'}")
        L.append("- GitHub estate command: `python -B -m Core.recomposition github-estate --action status|inventory|mirror`")
    elif ghx:
        L.append(f"- GitHub estate: unavailable ({ghx['error']})")
    gix = state.get("github_intake")
    if gix and "error" not in gix:
        if gix.get("present"):
            L.append(f"- GitHub intake: {gix['files']} files across {gix['repositories']} repos read and hashed; "
                     f"{gix['new_files']} files are new to the estate ledger; record in `engine_state/github_intake_files.jsonl`")
        else:
            L.append("- GitHub intake: not yet run (`python -B -m Core.recomposition github-intake --action run`)")
    elif gix:
        L.append(f"- GitHub intake: unavailable ({gix['error']})")
    L.append("")
    if state.get("latest_reports"):
        L.append("### Newest reports in `Knowledge/`")
        L.append("")
        for r in state["latest_reports"]:
            L.append(f"- `{r['file']}` — {r['title']} (modified {r['modified']})")
        L.append("")
    L.append("## Where to look next")
    L.append("")
    L.append("- Governing entrypoint: `SPARTAN_300_AGENTS.md`")
    L.append("- Accumulated knowledge log: `Knowledge/START_HERE.md`")
    contract = Path(state["repo"]) / "docs" / "RESTORATION_CONTRACT.md"
    if contract.is_file():
        L.append("- Contract for any restoration/historical work: `docs/RESTORATION_CONTRACT.md`")
    else:
        L.append("- Restoration/historical rules as implemented (no docs/RESTORATION_CONTRACT.md "
                 "in this checkout): disposition planner `Core/archaeology/planner.py`, "
                 "piece loop `Core/recomposition/loop.py`")
    L.append("- Archaeology fabric CLI: `python -B -m Core.archaeology status`")
    L.append("")
    return "\n".join(L).rstrip("\n") + "\n"


def write_now(path: Path = NOW_PATH, repo: Path = REPO, *,
              active: str | None = None) -> dict:
    """Regenerate NOW.md, preserving the active-increment block unless one is passed."""
    previous = read_active_block(path)
    if active is None:
        active = previous
    state = observe_state(repo)
    text = render(state, active)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text.replace("\n", "\r\n"), encoding="utf-8", newline="")
    tmp.replace(path)
    return {"path": str(path), "active_preserved": previous is not None and active == previous,
            "bytes": len(text), "state": state}


ANCHOR_NOTE = "continuation: Knowledge/NOW.md regenerated"


def _owner_key_path() -> Path | None:
    """Owner signing key used to keep the anchor chain current after NOW.md is
    regenerated.

    ``FABRICA_WITNESS_KEY`` wins; otherwise the first key file under the
    witness state dir's ``keys/`` whose key_id is pinned in the owner keystore
    (``owner_keys.json``) is used.  A key that is not pinned is never chosen.
    """
    env = os.environ.get("FABRICA_WITNESS_KEY")
    if env:
        p = Path(env)
        return p if p.is_file() else None
    try:
        from Core.recomposition import witness
        state = witness.default_state_path()
        store = witness.load_owner_keys(state) or {}
        keys_dir = state.parent / "keys"
        if not store or not keys_dir.is_dir():
            return None
        for cand in sorted(keys_dir.glob("*.pem")):
            try:
                signer = witness.load_owner_signer(str(cand))
            except Exception:
                continue
            if getattr(signer, "key_id", None) in store:
                return cand
    except Exception:
        return None
    return None


def _anchor_now_md(note: str = ANCHOR_NOTE) -> dict | None:
    """Record a signed owner anchor after NOW.md changes, so the pinned note
    (anchor material field ``now_md_sha256``) never leaves the chain DRIFTED.

    Returns None when no pinned owner key is available; an anchor refusal
    (e.g. REGRESSION, KEY_UNREADABLE) is reported as ``{"error": ...}`` and
    never blocks the note itself.
    """
    key = _owner_key_path()
    if key is None:
        return None
    from Core.recomposition import witness
    try:
        return witness.record_anchor(note=note, key_path=str(key))
    except Exception as exc:
        return {"error": str(exc)[:200]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Regenerate Knowledge/NOW.md from observed state")
    ap.add_argument("--print", dest="to_stdout", action="store_true",
                    help="print the note to stdout and do not write")
    ap.add_argument("--path", default=str(NOW_PATH))
    args = ap.parse_args(argv)
    target = Path(args.path)
    if args.to_stdout:
        sys.stdout.write(render(observe_state(REPO), read_active_block(target)))
        return 0
    res = write_now(target)
    out = {"path": res["path"], "active_preserved": res["active_preserved"],
           "bytes": res["bytes"]}
    # NOW.md is pinned in the witness anchor material (now_md_sha256): refresh
    # the signed anchor as part of the same regeneration so the chain does not
    # sit DRIFTED until someone remembers to anchor by hand.  Only the real
    # repository note is anchored, never a --path scratch copy.
    if target.resolve() == NOW_PATH.resolve():
        anchor = _anchor_now_md()
        if anchor is not None:
            out["anchor"] = anchor
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
