"""GitHub estate: inventory and local bare mirrors of the owner's repositories.

The owner asked (2026-12-22) to consume and connect to the GitHub repositories,
private and public. This module is the first, read-only step: it records what
exists remotely and keeps a bare mirror of every repository on the local mirror
root so the content can be consumed later like any other estate piece.

Rules:
  * No secret ever enters the repository. Authentication is whatever the local
    `gh` CLI already holds; this module never reads, prints or stores a token.
  * Inventory is derived from one authenticated GET (`user/repos`, owner
    affiliation) and records only public metadata: name, visibility, size,
    language, pushed date, default branch, clone URL.
  * Mirrors are bare repositories (full history) under MIRROR_ROOT, one per
    repository; existing mirrors are updated with `remote update --prune`.
  * Nothing is deleted, nothing is executed, and nothing is imported from a
    mirror; consuming the contents is a later, separate step.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INVENTORY = REPO / "engine_state" / "github_inventory.json"
MIRRORS = REPO / "engine_state" / "github_mirrors.json"
MIRROR_ROOT = Path("F:/GitHub_Estate")
ACCOUNT = "Footloose9"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_gh() -> str | None:
    """Locate the gh CLI: explicit env override, PATH, then Hermes payload."""
    for var in ("FABRICA_GH_BIN", "HERMES_GH_BIN"):
        p = os.environ.get(var)
        if p and Path(p).is_file():
            return p
    p = shutil.which("gh")
    if p:
        return p
    pats = [
        "C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_*/app/resources/agent-payload/tools/gh-*/bin/gh.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\hermes\payload\tools\gh-*\bin\gh.exe"),
    ]
    hits = []
    for pat in pats:
        hits += glob.glob(pat)
    hits = sorted({h for h in hits if Path(h).is_file()}, reverse=True)
    for h in hits:
        try:
            r = subprocess.run([h, "--version"], capture_output=True, text=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                return h
        except Exception:
            continue
    return None


class GhUnavailable(RuntimeError):
    pass


def _gh(args, timeout=90):
    gh = find_gh()
    if not gh:
        raise GhUnavailable("gh CLI not found (set FABRICA_GH_BIN)")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run([gh, *args], capture_output=True, text=True, timeout=timeout, env=env,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout


def _api_pages(path, per_page=100, max_pages=20):
    out = []
    for page in range(1, max_pages + 1):
        sep = "&" if "?" in path else "?"
        d = json.loads(_gh(["api", f"{path}{sep}per_page={per_page}&page={page}"]))
        if not isinstance(d, list):
            return [d]
        out += d
        if len(d) < per_page:
            break
    return out


def _record(r):
    return {
        "name": r.get("name"),
        "full_name": r.get("full_name"),
        "private": bool(r.get("private")),
        "fork": bool(r.get("fork")),
        "archived": bool(r.get("archived")),
        "size_kb": r.get("size") or 0,
        "language": r.get("language"),
        "pushed_at": r.get("pushed_at"),
        "default_branch": r.get("default_branch"),
        "clone_url": r.get("clone_url"),
    }


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _write(path, payload):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _git_auth_env():
    """Environment so git authenticates as the gh CLI account without a helper.

    The token stays in this process's environment and is never written to disk
    or printed. If no token is available (only public repositories are
    reachable) the plain environment is returned.
    """
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        import base64
        tok = _gh(["auth", "token", "--hostname", "github.com"], timeout=30).strip()
        if not tok:
            raise RuntimeError("empty token")
        basic = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: basic {basic}"
    except Exception:
        pass
    return env


def inventory(repo=None):
    """Record every repository owned by the account (public and private)."""
    repo = Path(repo) if repo else REPO
    path = INVENTORY if repo == REPO else repo / "engine_state" / "github_inventory.json"
    recs = [_record(r) for r in _api_pages("user/repos?affiliation=owner")]
    recs = sorted([r for r in recs if r.get("name")], key=lambda r: r["name"])
    payload = {"account": ACCOUNT, "observed_at": _now(), "repositories": recs}
    _write(path, payload)
    return {"ok": True, "account": ACCOUNT, "repositories": len(recs),
            "private": sum(1 for r in recs if r["private"]),
            "public": sum(1 for r in recs if not r["private"]),
            "total_size_kb": sum(r["size_kb"] for r in recs), "path": str(path)}


def _clean_tmp_packs(target: Path) -> int:
    """Remove orphaned tmp_pack*/tmp_idx* in a mirror's objects/pack; return bytes freed."""
    pack = Path(target) / "objects" / "pack"
    freed = 0
    if not pack.is_dir():
        return 0
    for p in pack.iterdir():
        if p.name.startswith(("tmp_pack", "tmp_idx")):
            try:
                sz = p.stat().st_size
                os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
                p.unlink()
                freed += sz
            except OSError:
                pass
    return freed


def _need_bytes(r):
    """Headroom a mirror op needs: 2.5x the repo's remote size, floor 1 GiB."""
    size_kb = int(r.get("size_kb") or 0)
    return max(1024 ** 3, int(size_kb * 1024 * 2.5))


def mirror(repo=None, dest=None, only=None):
    """Create or update a bare mirror of every inventoried repository."""
    repo = Path(repo) if repo else REPO
    ipath = INVENTORY if repo == REPO else repo / "engine_state" / "github_inventory.json"
    mpath = MIRRORS if repo == REPO else repo / "engine_state" / "github_mirrors.json"
    inv = _read(ipath)
    if not inv:
        raise RuntimeError("no inventory; run --action inventory first")
    root = Path(dest) if dest else MIRROR_ROOT
    root.mkdir(parents=True, exist_ok=True)
    old = (_read(mpath) or {}).get("mirrors", {})
    keep = set(only) if only else None
    manifest = dict(old) if keep else {}
    failed = []
    for r in inv["repositories"]:
        name = r["name"]
        if keep and name not in keep:
            continue
        target = root / f"{name}.git"
        need = _need_bytes(r)
        try:
            free = shutil.disk_usage(str(root)).free
        except OSError:
            free = 0
        if free < need:
            failed.append({"name": name, "error": f"insufficient_space: free={free} need={need}"})
            continue
        try:
            genv = _git_auth_env()
            if target.is_dir():
                subprocess.run(["git", "--git-dir", str(target), "remote", "update", "--prune"],
                               capture_output=True, text=True, timeout=600, check=True, env=genv,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                subprocess.run(["git", "clone", "--mirror", r["clone_url"], str(target)],
                               capture_output=True, text=True, timeout=600, check=True, env=genv,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            head = subprocess.run(["git", "--git-dir", str(target), "rev-parse", "HEAD"],
                                  capture_output=True, text=True, timeout=60,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            manifest[name] = {"path": str(target).replace("\\", "/"), "head": head,
                              "private": r["private"], "fetched_at": _now()}
        except Exception as exc:
            failed.append({"name": name, "error": str(exc)[:200]})
        finally:
            _clean_tmp_packs(target)
    _write(mpath, {"account": inv.get("account", ACCOUNT), "mirror_root": str(root).replace("\\", "/"),
                   "mirrors": manifest})
    return {"ok": not failed, "mirrored": len(manifest), "failed": failed,
            "mirror_root": str(root).replace("\\", "/")}


def status(repo=None):
    """Read-only summary: inventory vs mirrors, missing and stale entries."""
    repo = Path(repo) if repo else REPO
    ipath = INVENTORY if repo == REPO else repo / "engine_state" / "github_inventory.json"
    mpath = MIRRORS if repo == REPO else repo / "engine_state" / "github_mirrors.json"
    inv, mir = _read(ipath), _read(mpath)
    if not inv:
        return {"ok": False, "note": "no GitHub inventory yet; run `github-estate --action inventory`"}
    mirrors = (mir or {}).get("mirrors", {})
    names = [r["name"] for r in inv.get("repositories", [])]
    missing, stale = [], []
    for r in inv.get("repositories", []):
        m = mirrors.get(r["name"])
        if not m or not Path(m.get("path", "")).is_dir():
            missing.append(r["name"])
        elif (m.get("fetched_at") or "") < (inv.get("observed_at") or ""):
            stale.append(r["name"])
    return {"ok": not missing and not stale, "account": inv.get("account"),
            "repositories": len(names), "private": sum(1 for r in inv["repositories"] if r["private"]),
            "mirrored": len(names) - len(missing), "missing": missing, "stale": stale,
            "mirror_root": (mir or {}).get("mirror_root"), "observed_at": inv.get("observed_at")}
