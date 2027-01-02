"""Read-only intake of the local GitHub mirrors into the estate record.

The owner asked that the private and public GitHub repositories be consumed and
synergized with everything already local.  This module only *reads* the bare
mirrors under ``R:/GitHub_Estate`` (created by ``github_estate.mirror``):

  * for each mirror it walks the default-branch tree (``HEAD``) with git,
  * streams each blob through git and computes its SHA-256 (the ledger's
    content identity), without checking anything out or executing anything,
  * classifies every file (code / test / docs / config / data / binary ...),
  * marks whether those exact bytes were already recorded in the archaeology
    ledger (``already_known``) or are new to the estate (``new_to_estate``),
  * records cross-repository byte overlap (same content in several repos).

Outputs (append-only for files, snapshot for summary):
  ``engine_state/github_intake_files.jsonl``  one line per file, with repo,
      commit, path, git blob, sha256, size, class, language, known flag.
  ``engine_state/github_intake.json``         per-repo and total summary.
  ``engine_state/github_intake_index.json``   repo -> commit already scanned,
      so re-running skips unchanged mirrors.

Nothing is deleted, moved, overwritten, imported as authority, or executed.
Repository contents remain raw material until a later, separate step judges
them against the core vocabulary.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STATE = REPO / "engine_state"
LEDGER = Path(os.environ.get("FABRICA_ARCHAEOLOGY_LEDGER") or STATE / "archaeology_ledger.db")
MIRROR_ROOT = Path("R:/GitHub_Estate")
SUMMARY = STATE / "github_intake.json"
FILES = STATE / "github_intake_files.jsonl"
INDEX = STATE / "github_intake_index.json"

LANG = {
    ".py": "python", ".md": "markdown", ".txt": "text", ".json": "json", ".jsonl": "jsonl",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".ini": "ini", ".cfg": "config",
    ".js": "javascript", ".ts": "typescript", ".tsx": "typescript", ".jsx": "javascript",
    ".html": "html", ".css": "css", ".sh": "shell", ".bat": "batch", ".cmd": "batch",
    ".ps1": "powershell", ".sql": "sql", ".rs": "rust", ".go": "go", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".java": "java", ".rb": "ruby", ".swift": "swift", ".ipynb": "notebook",
    ".csv": "csv", ".xml": "xml", ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".gif": "image", ".svg": "image", ".ico": "image", ".pdf": "pdf", ".zip": "archive",
    ".whl": "archive", ".exe": "binary", ".dll": "binary", ".so": "binary", ".bin": "binary",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def classify(path: str) -> str:
    low = path.lower()
    base = low.rsplit("/", 1)[-1]
    ext = "." + base.rsplit(".", 1)[-1] if "." in base else ""
    if base in ("license", "licence", "notice", "copying", "authors", "changelog"):
        return "docs"
    if low.startswith(".github/") or base in (".gitignore", ".gitattributes", ".editorconfig"):
        return "config"
    if "/tests/" in "/" + low or base.startswith("test_") or base.endswith("_test.py") or low.startswith("tests/"):
        return "test" if ext in (".py", ".js", ".ts", ".go", ".rs", ".sh", ".ps1") else classify_nontest(ext)
    return classify_nontest(ext)


def classify_nontest(ext: str) -> str:
    if ext in (".md", ".txt", ".rst", ".adoc"):
        return "docs"
    if ext in (".json", ".jsonl", ".csv", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg"):
        return "data"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf", ".zip", ".whl", ".exe", ".dll", ".so", ".bin", ".mp4", ".mp3"):
        return "binary"
    if ext in (".sh", ".bat", ".cmd", ".ps1"):
        return "script"
    if ext in LANG:
        return "code"
    return "other"


def _git(gitdir: Path, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "--git-dir", str(gitdir), *args], capture_output=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _git_stream(gitdir: Path, *args: str, stdin_bytes: bytes | None = None,
                idle_timeout: float = 300.0):
    """Run git streaming stdout/stderr; timeout is per-idle, never a total wall clock.

    A repo is allowed to take as long as it takes while bytes keep flowing; only a
    stall (no output for ``idle_timeout`` seconds) kills the child.  This replaces
    fixed total-time caps that failed legitimate large repos (e.g. openclaw ls-tree)
    and would equally have killed a half-done repack.
    """
    p = subprocess.Popen(
        ["git", "--git-dir", str(gitdir), *args],
        stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out_chunks: list = []
    err_chunks: list = []
    last = [time.monotonic()]

    def _drain(stream, sink):
        try:
            while True:
                b = stream.read1(1 << 20)
                if not b:
                    break
                sink.append(b)
                last[0] = time.monotonic()
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _write():
        try:
            if stdin_bytes:
                p.stdin.write(stdin_bytes)
        except Exception:
            pass
        finally:
            try:
                p.stdin.close()
            except Exception:
                pass

    t_out = threading.Thread(target=_drain, args=(p.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(p.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()
    t_in = None
    if stdin_bytes is not None:
        t_in = threading.Thread(target=_write, daemon=True)
        t_in.start()
    try:
        while p.poll() is None:
            if time.monotonic() - last[0] > idle_timeout:
                p.kill()
                p.wait()
                raise TimeoutError(
                    f"git {args[0] if args else ''} stalled >{idle_timeout:.0f}s with no output")
            time.sleep(0.25)
        t_out.join(timeout=60)
        t_in.join(timeout=60) if t_in else None
    finally:
        if p.poll() is None:
            p.kill()
    return p.returncode, b"".join(out_chunks), b"".join(err_chunks)


def _ls_tree(gitdir: Path):
    # streaming ls-tree: long over slow mirrors is fine while output keeps flowing
    rc, stdout, stderr = _git_stream(gitdir, "ls-tree", "-r", "-l", "--full-tree", "HEAD",
                                     idle_timeout=300.0)
    if rc != 0:
        raise RuntimeError("git ls-tree failed: " + stderr.decode("utf-8", "replace")[:200])
    out = []
    for line in stdout.decode("utf-8", "replace").splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) < 4 or parts[1] != "blob" or not parts[3].isdigit():
            continue
        out.append({"mode": parts[0], "blob": parts[2], "size": int(parts[3]), "path": path})
    return out


def _hash_blobs(gitdir: Path, entries, chunk_bytes: int = 8_000_000) -> dict:
    """Return {git_blob: sha256} for the given entries, streaming via git cat-file."""
    result = {}
    by_sha = {e["blob"]: e["size"] for e in entries}
    items = list(by_sha.items())
    chunk, acc = [], 0
    chunks = []
    for blob, size in items:
        if chunk and acc + size > chunk_bytes:
            chunks.append(chunk); chunk, acc = [], 0
        chunk.append((blob, size)); acc += size
    if chunk:
        chunks.append(chunk)
    for chunk in chunks:
        shas = [b for b, _ in chunk]
        inp = ("\n".join(shas) + "\n").encode("ascii")
        rc, stdout, stderr = _git_stream(gitdir, "cat-file", "--batch",
                                         stdin_bytes=inp, idle_timeout=300.0)
        if rc != 0:
            raise RuntimeError("git cat-file failed: " + stderr.decode("utf-8", "replace")[:200])
        data, pos = stdout, 0
        for blob, _size in chunk:
            nl = data.find(b"\n", pos)
            if nl < 0:
                raise RuntimeError("cat-file stream ended early")
            header = data[pos:nl].split()
            pos = nl + 1
            if len(header) < 3 or header[1] != b"blob":
                raise RuntimeError("unexpected cat-file header")
            size = int(header[2])
            content = data[pos:pos + size]
            pos += size + 1
            result[blob] = hashlib.sha256(content).hexdigest()
    return result


def _ledger_hashes(ledger_path) -> set:
    p = Path(ledger_path or LEDGER)
    if not p.is_file():
        return set()
    con = sqlite3.connect("file:%s?mode=ro" % str(p).replace("\\", "/"), uri=True)
    try:
        return {str(r[0]) for r in con.execute("SELECT DISTINCT content_sha256 FROM occurrence")}
    finally:
        con.close()


def _mirrors(mirror_root: Path):
    out = []
    if mirror_root.is_dir():
        for d in sorted(mirror_root.iterdir()):
            if d.is_dir() and d.name.endswith(".git"):
                out.append((d.name[:-4], d))
    return out


def run(mirror_root=None, only=None, *, ledger_path=None, summary_path=None, files_path=None,
        index_path=None, force: bool = False) -> dict:
    root = Path(mirror_root) if mirror_root else MIRROR_ROOT
    summ_p = Path(summary_path) if summary_path else SUMMARY
    files_p = Path(files_path) if files_path else FILES
    idx_p = Path(index_path) if index_path else INDEX
    index = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.is_file() else {"repos": {}}
    known_hashes = _ledger_hashes(ledger_path)
    prev = {}
    if summ_p.is_file():
        try:
            prev = {r["repo"]: r for r in json.loads(summ_p.read_text(encoding="utf-8")).get("repositories", [])}
        except (ValueError, KeyError):
            prev = {}
    scanned, skipped_unchanged = [], []
    new_rows, changed = [], False
    for name, gitdir in _mirrors(root):
        if only and name not in only:
            continue
        head = _git(gitdir, "rev-parse", "HEAD").stdout.decode().strip()
        if not head:
            skipped_unchanged.append({"repo": name, "reason": "no_head"})
            continue
        if not force and index["repos"].get(name) == head and name in prev:
            scanned.append(prev[name]); skipped_unchanged.append({"repo": name, "commit": head, "reason": "unchanged"})
            continue
        commit_ts = _git(gitdir, "show", "-s", "--format=%cI", "HEAD").stdout.decode().strip()
        entries = _ls_tree(gitdir)
        hashes = _hash_blobs(gitdir, entries)
        by_class, by_lang, roots = {}, {}, {}
        new_files = new_bytes = 0
        rows = []
        for e in entries:
            sha = hashes[e["blob"]]
            cls = classify(e["path"])
            ext = "." + e["path"].rsplit(".", 1)[-1].lower() if "." in e["path"].rsplit("/", 1)[-1] else ""
            lang = LANG.get(ext, "other")
            known = sha in known_hashes
            top = e["path"].split("/", 1)[0] if "/" in e["path"] else "(root)"
            roots[top] = roots.get(top, 0) + 1
            c = by_class.setdefault(cls, {"files": 0, "bytes": 0})
            c["files"] += 1; c["bytes"] += e["size"]
            by_lang[lang] = by_lang.get(lang, 0) + 1
            if not known:
                new_files += 1; new_bytes += e["size"]
            rows.append({"repo": name, "commit": head, "path": e["path"], "git_blob": e["blob"],
                         "sha256": sha, "size": e["size"], "class": cls, "language": lang,
                         "already_in_ledger": known, "mode": e["mode"]})
        rec = {
            "repo": name, "commit": head, "commit_time": commit_ts, "intaken_at": _now(),
            "mirror": str(gitdir).replace("\\", "/"),
            "files": len(entries), "bytes": sum(e["size"] for e in entries),
            "by_class": dict(sorted(by_class.items())),
            "top_languages": dict(sorted(by_lang.items(), key=lambda kv: -kv[1])[:8]),
            "top_level_dirs": dict(sorted(roots.items(), key=lambda kv: -kv[1])[:10]),
            "new_to_estate": {"files": new_files, "bytes": new_bytes},
            "already_in_ledger": {"files": len(entries) - new_files, "bytes": sum(e["size"] for e in entries) - new_bytes},
            "file_rows_written": len(rows),
        }
        scanned.append(rec); changed = True
        new_rows.extend(rows)
        index["repos"][name] = head
        # incremental: each finished repo is durable at once (rows appended, index saved),
        # so an interrupted run resumes at the next repo instead of starting over.
        files_p.parent.mkdir(parents=True, exist_ok=True)
        with open(files_p, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, sort_keys=True) + "\n")
        idx_p.parent.mkdir(parents=True, exist_ok=True)
        idx_p.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
        print(f"intake {name}: {len(entries)} files {rec['bytes']} bytes commit {head[:10]}", flush=True)
    new_rows = []
    # cross-repo byte overlap from all rows for scanned repos
    names = {r["repo"] for r in scanned}
    holders = {}
    if files_p.is_file():
        for line in files_p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("repo") in names:
                holders.setdefault(r["sha256"], set()).add(r["repo"])
    shared = [{"sha256": h, "repos": sorted(rs)} for h, rs in holders.items() if len(rs) > 1]
    summary = {
        "kind": "github_intake",
        "account": "Footloose9",
        "mirror_root": str(root).replace("\\", "/"),
        "intaken_at": _now(),
        "repositories": sorted(scanned, key=lambda r: r["repo"]),
        "totals": {
            "repositories": len(scanned),
            "files": sum(r["files"] for r in scanned),
            "bytes": sum(r["bytes"] for r in scanned),
            "new_files": sum(r["new_to_estate"]["files"] for r in scanned),
            "new_bytes": sum(r["new_to_estate"]["bytes"] for r in scanned),
            "already_in_ledger_files": sum(r["already_in_ledger"]["files"] for r in scanned),
        },
        "cross_repo_same_bytes": {"count": len(shared), "sample": shared[:30]},
        "skipped": skipped_unchanged,
        "authority_effect": "NONE",
    }
    summ_p.parent.mkdir(parents=True, exist_ok=True)
    summ_p.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    idx_p.parent.mkdir(parents=True, exist_ok=True)
    idx_p.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
    return summary


def status(summary_path=None, files_path=None, repo=None) -> dict:
    base = Path(repo) / "engine_state" if repo else STATE
    sp = Path(summary_path) if summary_path else base / "github_intake.json"
    fp = Path(files_path) if files_path else base / "github_intake_files.jsonl"
    if not sp.is_file():
        return {"kind": "github_intake_status", "present": False, "command": "github-intake --action run"}
    s = json.loads(sp.read_text(encoding="utf-8"))
    rows = 0
    if fp.is_file():
        with open(fp, encoding="utf-8") as fh:
            rows = sum(1 for line in fh if line.strip())
    return {"kind": "github_intake_status", "present": True, "intaken_at": s.get("intaken_at"),
            "totals": s.get("totals"), "file_rows": rows,
            "repositories": [{"repo": r["repo"], "commit": r["commit"][:10], "files": r["files"],
                              "bytes": r["bytes"], "new_files": r["new_to_estate"]["files"]}
                             for r in s.get("repositories", [])]}
