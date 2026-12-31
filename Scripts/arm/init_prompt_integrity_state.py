"""R322.4 — initialise the live prompt-integrity state (owner-approved).

prompt_integrity.load_state() fails closed: with no engine_state/prompt_integrity_state.json every
protected tool call is denied (prompt_integrity_kill_switch).  This script writes the clean default
state (tripped False, no alerts) ONCE, atomically; refuses to overwrite an existing state (use --force
to reset after a tripped alarm, with a backup kept beside it).  Does not touch canaries, taint, rate.
CLI: python -B Scripts/arm/init_prompt_integrity_state.py [--force]
"""
import json, os, shutil, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
if str(ROOT / "engine_state") not in sys.path: sys.path.insert(0, str(ROOT / "engine_state"))
import prompt_integrity as pi

def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    force = "--force" in argv
    path = Path(pi._state_path())
    before = pi.gate_blocked()
    if path.exists() and not force:
        print(json.dumps({"ok": False, "reason": "state_already_exists", "path": str(path), "gate_before": before})); return 2
    if path.exists():
        bak = path.with_name(path.name + ".bak_" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
        shutil.copyfile(path, bak)
    st = pi._default_state()
    st["updated_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = path.with_name(path.name + ".tmp_init")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8"); os.replace(tmp, path)
    after = pi.gate_blocked()
    probe = pi.authorize_tool_call("terminal", {"command": "git push origin main"}, check_rate_limit=False)
    ordn = pi.authorize_tool_call("read_file", {"path": "SPARTAN_300_AGENTS.md"}, check_rate_limit=False)
    out = {"ok": after == (False, ""), "path": str(path), "gate_before": list(before), "gate_after": list(after),
           "protected_probe": {"allow": probe.get("allow"), "reason": probe.get("reason"), "effect": probe.get("effect")},
           "ordinary_probe": {"allow": ordn.get("allow"), "reason": ordn.get("reason")}}
    print(json.dumps(out)); return 0 if out["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
