"""Journalist canary-document kit (R316): per-recipient watermarked documents whose token tells you
WHO leaked a document when the token resurfaces (in decoy paths/ledgers, or anywhere you scan).

Registry: engine_state/canary_docs/registry.json  {"docs":[{id,token,label,note,created_utc}]}
Detections: engine_state/canary_docs/detections.jsonl (token found in a ledger/events/text scan)
Commands:
  python -B Scripts/arm/canary_kit.py issue --label "embargo draft" [--note who]
  python -B Scripts/arm/canary_kit.py embed --id doc-xxxx --text "..."   (prints watermarked text)
  python -B Scripts/arm/canary_kit.py scan [--path FILE ...]            (default: cloak ledger + maze events)
  python -B Scripts/arm/canary_kit.py list
"""
import argparse, glob, json, os, secrets, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
BASE = ROOT / "engine_state" / "canary_docs"
REG = BASE / "registry.json"
DET = BASE / "detections.jsonl"
PREFIX = "FU-DOC-"

def _load(base=None):
    b = Path(base) if base else BASE
    p = b / "registry.json"
    if not p.is_file(): return {"schema": "fu/canary-docs/v1", "docs": []}
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except ValueError: return {"schema": "fu/canary-docs/v1", "docs": []}
    if not isinstance(d.get("docs"), list): d["docs"] = []
    return d

def _save(d, base=None):
    b = Path(base) if base else BASE
    b.mkdir(parents=True, exist_ok=True)
    (b / "registry.json").write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")

def issue(label, note="", base=None):
    if not label or not str(label).strip(): raise ValueError("label required")
    d = _load(base); tok = PREFIX + secrets.token_hex(8); did = "doc-" + tok[-8:]
    while any(x.get("id") == did for x in d["docs"]): tok = PREFIX + secrets.token_hex(8); did = "doc-" + tok[-8:]
    row = {"id": did, "token": tok, "label": str(label)[:80], "note": str(note)[:200],
           "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    d["docs"].append(row); _save(d, base); return row

def list_docs(base=None):
    return _load(base)["docs"]

def embed(text, token, hidden=True):
    """Append a per-copy reference line (visible footer) and optionally a zero-width binary code."""
    suffix = f"\n\n—\nRef: {token}\n"
    if hidden:
        bits = "".join(f"{ord(c):08b}" for c in token[4:12])
        zw = "".join("\u200b" if b == "0" else "\u200c" for b in bits)
        suffix += zw + "\n"
    return text.rstrip("\n") + suffix

def scan_text(text, base=None):
    txt = str(text or "")
    return [{"id": x["id"], "label": x.get("label")} for x in _load(base)["docs"] if x.get("token") and x["token"] in txt]

def scan_paths(paths, base=None, record=True):
    hits = []
    for p in paths:
        p = Path(p)
        if not p.is_file(): continue
        try: txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError: continue
        for m in scan_text(txt, base):
            hits.append({"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": "token_in_file",
                         "id": m["id"], "label": m["label"], "path": str(p)[:220]})
    if hits and record:
        (Path(base) if base else BASE).mkdir(parents=True, exist_ok=True)
        with (Path(base) if base else BASE).joinpath("detections.jsonl").open("a", encoding="utf-8", newline="\n") as f:
            for h in hits: f.write(json.dumps(h, sort_keys=True) + "\n")
    return hits

def default_scan_paths():
    ps = [ROOT / "engine_state" / "cloak_ledger.jsonl"]
    ps += [Path(p) for p in glob.glob(str(ROOT / "engine_state" / "decoy_maze" / "data*" / "events.jsonl"))]
    return ps

def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("issue"); a.add_argument("--label", required=True); a.add_argument("--note", default="")
    b = sub.add_parser("embed"); b.add_argument("--id", required=True); b.add_argument("--text", default=""); b.add_argument("--file")
    c = sub.add_parser("scan"); c.add_argument("--path", action="append"); c.add_argument("--no-record", action="store_true")
    sub.add_parser("list")
    n = ap.parse_args(argv)
    if n.cmd == "issue": print(json.dumps(issue(n.label, n.note), ensure_ascii=False))
    elif n.cmd == "embed":
        docs = {d["id"]: d for d in list_docs()}
        if n.id not in docs: print("unknown id", file=sys.stderr); return 2
        txt = open(n.file, encoding="utf-8").read() if n.file else n.text
        print(embed(txt, docs[n.id]["token"]))
    elif n.cmd == "scan":
        hits = scan_paths(n.path or default_scan_paths(), record=not n.no_record)
        print(json.dumps({"hits": hits, "n": len(hits)})); return 1 if hits else 0
    else:
        print(json.dumps({"docs": [{k: d.get(k) for k in ("id", "label", "note", "created_utc")} for d in list_docs()]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
