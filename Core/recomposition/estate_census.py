"""Estate coverage census (read-only).

Answers a question the store could not: what exists on the machine, and how
much of it the assimilation store actually covers.  Walks the top-level
children of the declared drive roots (F:, R:, the owner home), expands the
estate root and Documents into their children, counts files/bytes per folder
and joins every folder against ``engine_state/assimilation_store.json``
source paths.

Each item gets a disposition from a closed set:

  * candidate   — not assimilated (or only partly); the assimilation frontier
  * covered     — every file is already represented in the assimilation store
  * partial     — some records exist but files are still uncovered
  * cache       — regenerable cache / dependency tree
  * models      — model weights (binary; not knowledge)
  * custody     — keys / founder custody — never assimilated
  * skip        — OS / profile directories excluded (AppData, $RECYCLE.BIN …)

``sensitive_files`` counts file names that look like secrets in a folder; it
is a warning signal only (paths are reported, content is never read).

Authority effect: NONE.  The census is read-only: it writes only its own
report ``engine_state/estate_census.json`` (and a markdown summary beside it).
No file is moved, executed, or written by the census, and nothing is
assimilated here — that is the owner-gated next step.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ENGINE = "ESTATE_CENSUS_R001"
SCHEMA = "fu_estate_census_v1"
REPO = Path(__file__).resolve().parents[2]
DEFAULT_STORE = REPO / "engine_state" / "assimilation_store.json"
DEFAULT_OUT = REPO / "engine_state" / "estate_census.json"
DEFAULT_MD = REPO / "engine_state" / "estate_census.md"
AUTHORITY = "NONE — read-only census; writes only the census report"

# Top-level parents whose children are scanned.  Children of EXPAND parents
# are listed individually instead of the parent itself, so coverage inside the
# estate root and Documents is visible.
DEFAULT_PARENTS = ("F:/", "R:/", "C:/Users/iamhu")
DEFAULT_EXPAND = ("C:/Users/iamhu/FabricaUltima", "C:/Users/iamhu/Documents")

SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information", "AppData", "Application Data",
             "anaconda3", "node_modules", "__pycache__", ".git", ".venv", "venv",
             ".gradle", ".pytest_cache", ".m2", ".npm", ".idea"}

CUSTODY_HINTS = ("laptop-recovery-keys", "founder_key_custody", "private_founder_key")
CACHE_HINTS = ("cache", "node_modules", "tmp")
MODEL_HINTS = ("localmodels", "ollama", "gguf", "huggingface")

SENSITIVE_FILE = re.compile(
    r"(?i)(secret|password|passwd|credential|private[_-]?key|recovery[_-]?key|\.env$|\.pem$|\.key$)")

MAX_FILES_PER_DIR = 60000


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").rstrip("/").lower()


def load_store_paths(store_path=DEFAULT_STORE) -> list[str]:
    """Source paths recorded in the assimilation store (regex, no full parse)."""
    p = Path(store_path)
    if not p.is_file():
        return []
    text = p.read_text(encoding="utf-8", errors="ignore")
    raw = re.findall(r'"source_path"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    out = []
    for s in raw:
        try:
            out.append(_norm(json.loads('"' + s + '"')))
        except Exception:
            out.append(_norm(s))
    return out


def classify(name: str, assimilated: int, files: int) -> str:
    low = name.lower()
    if any(h in low for h in CUSTODY_HINTS):
        return "custody"
    if any(h in low for h in CACHE_HINTS):
        return "cache"
    if any(h in low for h in MODEL_HINTS):
        return "models"
    if assimilated and files and assimilated >= files:
        return "covered"
    if assimilated:
        return "partial"
    return "candidate"


def count_dir(root: Path, budget: float = 6.0, cap: int = MAX_FILES_PER_DIR) -> dict:
    """Count files/size/extensions under one folder, time- and count-bounded.

    scandir entries carry their stat from the directory listing (no per-file
    stat call) and the budget is checked inside the file loop — a single folder
    holding 100k+ entries (F:/FabricaUltima/canonical does) must not run the
    clock past the budget.
    """
    t0 = time.time()
    files = 0
    size = 0
    sensitive = 0
    ext: dict[str, int] = {}
    truncated = False
    stack = [str(root)]
    while stack and not truncated:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in SKIP_DIRS:
                                stack.append(entry.path)
                            continue
                        files += 1
                        size += entry.stat(follow_symlinks=False).st_size
                        e = os.path.splitext(entry.name)[1].lower() or "(none)"
                        ext[e] = ext.get(e, 0) + 1
                        if SENSITIVE_FILE.search(entry.name):
                            sensitive += 1
                    except OSError:
                        pass
                    if files >= cap:
                        truncated = True
                        break
                    if (files & 255) == 0 and (time.time() - t0) > budget:
                        truncated = True
                        break
        except OSError:
            continue
        if (time.time() - t0) > budget:
            truncated = True
    top = sorted(ext.items(), key=lambda kv: -kv[1])[:5]
    return {"files": files, "bytes": size, "truncated": truncated,
            "sensitive_files": sensitive, "ext_top": [[k, v] for k, v in top]}


def scan(parents=None, expand=None, store_path=DEFAULT_STORE, out_path=DEFAULT_OUT,
         md_path=DEFAULT_MD, total_budget: float = 90.0, per_dir_budget: float = 6.0) -> dict:
    parents = [Path(p) for p in (parents or DEFAULT_PARENTS)]
    exp = {_norm(p) for p in (expand or DEFAULT_EXPAND)}
    store_paths = load_store_paths(store_path)
    started = time.time()
    items = []
    skipped = []
    scanned = 0

    for parent in parents:
        if not parent.is_dir():
            skipped.append({"path": str(parent), "reason": "not_a_directory"})
            continue
        try:
            children = sorted(os.scandir(parent), key=lambda e: e.name.lower())
        except OSError as exc:
            skipped.append({"path": str(parent), "reason": f"error:{exc}"})
            continue
        candidates = []
        for ch in children:
            if not ch.is_dir(follow_symlinks=False):
                continue
            if ch.name in SKIP_DIRS:
                skipped.append({"path": ch.path, "reason": "skip_dir"})
                continue
            if _norm(ch.path) in exp:
                try:
                    for sub in sorted(os.scandir(ch.path), key=lambda e: e.name.lower()):
                        if sub.is_dir(follow_symlinks=False) and sub.name not in SKIP_DIRS:
                            candidates.append(sub)
                        elif sub.is_dir(follow_symlinks=False):
                            skipped.append({"path": sub.path, "reason": "skip_dir"})
                except OSError as exc:
                    skipped.append({"path": ch.path, "reason": f"error:{exc}"})
                continue
            candidates.append(ch)

        for ch in candidates:
            if time.time() - started > total_budget:
                skipped.append({"path": ch.path, "reason": "budget_exhausted"})
                continue
            c = count_dir(Path(ch.path), budget=per_dir_budget)
            n_assimilated = 0
            prefix = _norm(ch.path) + "/"
            for sp in store_paths:
                if sp.startswith(prefix):
                    n_assimilated += 1
            item = {
                "path": ch.path,
                "name": ch.name,
                "parent": str(parent),
                "disposition": classify(ch.name, n_assimilated, c["files"]),
                "files": c["files"],
                "bytes": c["bytes"],
                "truncated": c["truncated"],
                "assimilated_records": n_assimilated,
                "gap_files": max(c["files"] - n_assimilated, 0),
                "sensitive_files": c["sensitive_files"],
                "ext_top": c["ext_top"],
            }
            items.append(item)
            scanned += 1

    totals = {
        "items": len(items),
        "files": sum(i["files"] for i in items),
        "bytes": sum(i["bytes"] for i in items),
        "assimilated_records": sum(i["assimilated_records"] for i in items),
        "gap_files": sum(i["gap_files"] for i in items),
        "by_disposition": {},
    }
    for i in items:
        d = i["disposition"]
        totals["by_disposition"][d] = totals["by_disposition"].get(d, 0) + 1

    report = {
        "schema": SCHEMA,
        "engine": ENGINE,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "authority_effect": "NONE",
        "store": {"path": str(store_path), "records": len(store_paths)},
        "parents": [str(p) for p in parents],
        "seconds": round(time.time() - started, 1),
        "totals": totals,
        "items": items,
        "skipped": skipped,
    }
    outp = Path(out_path)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    if md_path:
        try:
            Path(md_path).write_text(render_md(report), encoding="utf-8")
        except OSError:
            pass
    return report


def render_md(report: dict) -> str:
    lines = ["# Estate coverage census", "",
             f"Generated {report['generated_utc']} · store {report['store']['records']} records · "
             f"authority_effect NONE", "",
             f"Scanned {report['totals']['items']} folders, {report['totals']['files']} files, "
             f"{report['totals']['bytes'] / 1e9:.1f} GB; assimilated records "
             f"{report['totals']['assimilated_records']}; gap {report['totals']['gap_files']} files.", "",
             "| disposition | folders |", "|---|---|"]
    for k, v in sorted(report["totals"]["by_disposition"].items()):
        lines.append(f"| {k} | {v} |")
    lines += ["", "| path | disposition | files | GB | assimilated | gap | sensitive |",
              "|---|---|---|---|---|---|---|"]
    for i in sorted(report["items"], key=lambda x: (x["disposition"] != "candidate", -x["files"])):
        lines.append("| {path} | {disp} | {files}{trunc} | {gb:.2f} | {ass} | {gap} | {sens} |".format(
            path=i["path"], disp=i["disposition"], files=i["files"],
            trunc="+" if i["truncated"] else "", gb=i["bytes"] / 1e9,
            ass=i["assimilated_records"], gap=i["gap_files"], sens=i["sensitive_files"]))
    return "\n".join(lines) + "\n"


def status(repo=None) -> dict:
    base = Path(repo) if repo else REPO
    p = base / "engine_state" / "estate_census.json"
    if not p.is_file():
        return {"present": False, "note": "no census yet; run `estate-census --action scan`"}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"present": False, "note": str(exc)[:200]}
    return {"present": True, "generated_utc": d.get("generated_utc"),
            "totals": d.get("totals"), "seconds": d.get("seconds"),
            "store": d.get("store")}
