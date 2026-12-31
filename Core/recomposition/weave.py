"""WEAVE_PROJECTION_RUNTIME_R001 — deterministic live weave of the estate into runtime + Blender.

The Blender estate scene (engine_state/estate_weave.blend) is a read-only projection of on-disk
estate state. This module makes that projection a first-class runtime object:

  * a canonical, content-addressed source digest over the weave's deterministic inputs
    (volatile build stamps ``generated_utc`` / ``source_mtime`` are excluded, so an identical
    estate state always yields an identical digest — rebuilds are no-ops when nothing changed);
  * ``refresh()``: rebuild the weave from estate state (weave_build.py), then *only if the
    canonical digest changed* refresh the live layer (weave_live.py), the viewer bundle
    (bundle.py) and the Blender scene (blender_weave_scene.py, headless), and publish
    ``engine_state/estate_weave_manifest.json`` + ``engine_state/weave_runtime.json`` +
    an append-only ``engine_state/weave_runtime_log.jsonl`` row;
  * ``status()``: whether the projection on disk is current with the estate state, whether the
    ``.blend`` matches the manifest hash, and whether the live layer is healthy.

Consumers: ``Core.recomposition godmode`` (criterion ``weave_projection_current``),
``Core.recomposition trace-gap`` (rule G06), ``Core.recomposition steward`` (auto-repair action
``weave``), the engine post-cycle hook (``Core.autonomous_integration``) and the scheduled
``FabricaUltima-WeaveFollow`` task. ``authority_effect``: NONE — read-only projection;
SPARTAN_300_AGENTS.md governs.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ENGINE = "WEAVE_PROJECTION_RUNTIME_R001"
RUNTIME_SCHEMA = "fu_weave_runtime_v1"
MANIFEST_SCHEMA = "fu_estate_weave_manifest_v1"
AUTHORITY = "NONE — read-only projection; SPARTAN_300_AGENTS.md governs"
GOVERNING = "SPARTAN_300_AGENTS.md"

REPO = Path(__file__).resolve().parents[2]

# Deterministic inputs of the projection. Order is part of the digest contract.
INPUT_FILES = (
    "engine_state/components.json",
    "engine_state/morphisms.json",
    "engine_state/duplicate_report.json",
    "engine_state/weave_hierarchy.json",
    "engine_state/weave_lenses.json",
    "launch_pad_mapping.json",
    "engine_state/fabrica_ultima_weave.json",
    "engine_state/priority_scores.json",
    "engine_state/conservation_ledger.json",
    # The composite brains' deterministic catalogs are weave inputs: the weave embeds
    # them (layer L1B, brain.* threads), so a changed catalog must move the weave digest.
    "Brains/catalogs/project_brain.json",
    "Brains/catalogs/blueprint_genesis.json",
    "Brains/catalogs/root_brain_work.json",
)

# Build stamps that change on every regeneration without any semantic change.
VOLATILE_KEYS = frozenset({"generated_utc", "source_mtime"})


def _canon_input(rel: str, doc):
    """Canonical form of one input document.

    ``conservation_ledger.json`` carries live per-cycle counters in ``observations``
    (engine ``cycles`` advances on every cycle with no change to the weave); those are
    bookkeeping, not weave state, and are excluded so an idle estate yields a stable digest.
    """
    canon = _canon(doc)
    if isinstance(canon, dict):
        if rel == "engine_state/conservation_ledger.json":
            # live per-cycle counters (engine ``cycles``, high-water marks) are bookkeeping;
            # only the reconciliation record is semantic (it explains a metric redefinition)
            canon.pop("observations", None)
            canon.pop("high_water", None)
        elif rel == "engine_state/fabrica_ultima_weave.json":
            # the weave embeds a conservation summary whose high-water counters grow with
            # live engine activity (e.g. treasure_lineage_entries); the ledger above already
            # carries the reconciliations, so this derived summary is not weave structure.
            canon.pop("conservation", None)
    return canon

DEFAULT_BLENDER = (
    "C:/Users/iamhu/AppData/Local/Programs/Blender/5.2.5-verified-portable/"
    "blender-5.2.5-windows-x64/blender.exe"
)

PY_FLAGS = ["-B", "-X", "utf8"]


# --------------------------------------------------------------------------- small helpers
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon(obj):
    """Drop volatile build stamps and normalise ordering (deterministic serialisation)."""
    if isinstance(obj, dict):
        return {k: _canon(v) for k, v in sorted(obj.items()) if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_canon(x) for x in obj]
    return obj


def _sha256_file(path: Path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path: Path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _atomic_write_json(path: Path, obj) -> str:
    tmp = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(obj, indent=1, ensure_ascii=False)
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data + "\n")
    os.replace(tmp, path)
    return hashlib.sha256((data + "\n").encode("utf-8")).hexdigest()


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _run(cmd, cwd: Path, timeout: int, env=None):
    kwargs = dict(cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
                  env=env, encoding="utf-8", errors="replace")
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return subprocess.run(cmd, **kwargs)


def _py_env():
    env = dict(os.environ)
    # keep downstream scripts from shelling back into the runtime; weave.py drives the order
    env["FU_SKIP_BUNDLE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return env


# --------------------------------------------------------------------------- digest
def source_digest(base=None) -> str:
    """Canonical sha256 of the projection's semantic inputs (timestamp-free, order-stable)."""
    base = Path(base) if base else REPO
    h = hashlib.sha256()
    for rel in INPUT_FILES:
        p = base / rel
        if not p.is_file():
            h.update(rel.encode("utf-8") + b"\0MISSING\0")
            continue
        try:
            canon = json.dumps(_canon_input(rel, _load(p)), sort_keys=True,
                               separators=(",", ":"), ensure_ascii=False)
        except Exception:
            canon = p.read_text(encoding="utf-8", errors="replace")
        h.update(rel.encode("utf-8") + b"\0" + canon.encode("utf-8") + b"\0")
    return h.hexdigest()


# --------------------------------------------------------------------------- builder tools
def blender_exe():
    env = os.environ.get("FU_BLENDER_EXE", "").strip()
    if env and Path(env).is_file():
        return env
    if Path(DEFAULT_BLENDER).is_file():
        return DEFAULT_BLENDER
    return shutil.which("blender")


def build_scene(base=None, render: bool = False, digest: str = "", timeout: int = 1200):
    """Headless rebuild of engine_state/estate_weave.blend, written atomically."""
    base = Path(base) if base else REPO
    es = base / "engine_state"
    exe = blender_exe()
    if not exe:
        return {"ok": False, "stage": "blender", "error": "blender executable not found"}
    tmp = es / "estate_weave.build.tmp.blend"
    if tmp.exists():
        try:
            tmp.unlink()
        except OSError:
            pass
    cmd = [exe, "-b", "--factory-startup", "-noaudio",
           "--python", str(es / "blender_weave_scene.py"), "--",
           "--weave", str(es / "fabrica_ultima_weave.json"),
           "--priority", str(es / "priority_scores.json"),
           "--blend", str(tmp),
           "--render", str(es / "estate_weave_overview.png"),
           "--render-top", str(es / "estate_weave_top.png"),
           "--digest", digest or ""]
    if not render:
        cmd.append("--no-render")
    try:
        r = _run(cmd, cwd=es, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "stage": "blender", "error": f"timeout after {timeout}s"}
    if r.returncode != 0 or not tmp.is_file():
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return {"ok": False, "stage": "blender", "rc": r.returncode,
                "error": (r.stderr or r.stdout or "")[-400:]}
    os.replace(tmp, es / "estate_weave.blend")
    counts = {}
    for line in (r.stdout or "").splitlines():
        if line.startswith("DONE "):
            try:
                counts = json.loads(line[5:])
            except Exception:
                counts = {}
    return {"ok": True, **counts}


def _artifact(es: Path, path: Path, **extra):
    if not path.is_file():
        return None
    out = {"bytes": path.stat().st_size, "sha256": _sha256_file(path)}
    out.update(extra)
    return out


def _manifest_artifacts(es: Path):
    arts = {}
    def _add(key, name, **extra):
        meta = _artifact(es, es / name, **extra)
        if meta:
            arts[key] = meta
    _add("weave", "fabrica_ultima_weave.json")
    _add("priority", "priority_scores.json")
    _add("conservation", "conservation_ledger.json")
    _add("blender_scene", "estate_weave.blend")
    _add("preview_overview", "estate_weave_overview.png")
    _add("preview_top", "estate_weave_top.png")
    _add("preview_components", "estate_weave_components.png", view="components")
    _add("preview_estate", "estate_weave_estate.png", view="estate")
    _add("preview_frontier", "estate_weave_frontier.png", view="frontier")
    _add("bundle", "weave_bundle.json")
    _add("live_status", "weave_live_status.json")
    return arts


def _priority_top10(es: Path):
    scores = (_load(es / "priority_scores.json") or {}).get("scores") or {}
    rows = []
    for cid, meta in scores.items():
        if not isinstance(meta, dict):
            continue
        rows.append({"component_id": cid,
                     "priority_score": meta.get("priority_score"),
                     "priority_tier": meta.get("priority_tier"),
                     "why": (meta.get("why") or [])[:4]})
    rows.sort(key=lambda r: (-(r.get("priority_score") or 0), r["component_id"]))
    for i, row in enumerate(rows[:10], 1):
        row["rank"] = i
    return rows[:10]


def _scene_matches_manifest(manifest: dict, es: Path) -> bool:
    bm = ((manifest.get("artifacts") or {}).get("blender_scene") or {}).get("sha256")
    actual = _sha256_file(es / "estate_weave.blend")
    return bool(bm and actual and bm == actual)


# --------------------------------------------------------------------------- status
def status(base=None) -> dict:
    """Read-only: is the weave projection current with the estate state?"""
    base = Path(base) if base else REPO
    es = base / "engine_state"
    rt = _load(es / "weave_runtime.json")
    manifest = _load(es / "estate_weave_manifest.json")
    live = _load(es / "weave_live_status.json")
    if not rt:
        return {"engine": ENGINE, "present": False, "fresh": False, "ok": False,
                "digest": source_digest(base),
                "note": "no weave_runtime.json yet; run `python -B -m Core.recomposition weave --action run`"}
    cur = source_digest(base)
    views = _load(es / "weave_views.json")
    # When a view registry exists it must describe the same digest as the runtime, so no
    # scene / machine wall / consumer can show a stale view of the estate.
    views_current = (not views) or (views.get("source_digest") == rt.get("digest"))
    live_health = bool((live.get("health") or {}).get("ok")) if isinstance(live.get("health"), dict) else bool(live.get("health"))
    checks = {
        "digest_current": cur == rt.get("digest"),
        "manifest_digest": manifest.get("source_digest") == rt.get("digest"),
        "scene_matches_manifest": _scene_matches_manifest(manifest, es),
        "views_registry_current": views_current,
        "live_health_ok": live_health,
        "live_cycle_match": int(live.get("cycle", -1)) == int(rt.get("cycle", -2)),
        "runtime_health_ok": bool(rt.get("health_ok")),
    }
    fresh = (checks["digest_current"] and checks["manifest_digest"]
             and checks["scene_matches_manifest"] and checks["views_registry_current"])
    ok = fresh and checks["live_health_ok"] and checks["live_cycle_match"] and checks["runtime_health_ok"]
    return {
        "engine": ENGINE,
        "present": True,
        "fresh": fresh,
        "ok": ok,
        "digest": cur,
        "runtime_digest": rt.get("digest"),
        "cycle": rt.get("cycle"),
        "live_cycle": live.get("cycle"),
        "generated_utc": rt.get("generated_utc"),
        "scene": rt.get("scene") or {},
        "counts": rt.get("counts") or {},
        "checks": checks,
        "authority_effect": AUTHORITY,
    }


# --------------------------------------------------------------------------- refresh
def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil  # noqa: PLC0415
        return psutil.pid_exists(pid)
    except ImportError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        # Windows raises OSError for a live pid, so it cannot separate "gone" from
        # "unsupported": assume the holder is alive rather than stealing its lock.
        return True
    return True


class _RefreshLock:
    """Single-flight guard: several drivers (steward, self-drive, scheduled tasks) call
    refresh() and overlap; concurrent rebuilds race each other's digest, so the loser
    reports digest_current=false. The lock file holds the holder's pid so a crashed
    driver cannot wedge the projection."""

    def __init__(self, es: Path, wait_s: float = 900.0):
        self.path = es / "weave_refresh.lock"
        self.wait_s = wait_s
        self.held = False

    def acquire(self) -> bool:
        deadline = time.time() + self.wait_s
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}\n".encode())
                os.close(fd)
                self.held = True
                return True
            except FileExistsError:
                if not self._holder_alive():
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                if time.time() >= deadline:
                    return False
                time.sleep(0.5)

    def _holder_alive(self) -> bool:
        try:
            pid = int(self.path.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            return False
        return _pid_alive(pid)

    def release(self) -> None:
        if self.held:
            self.held = False
            try:
                self.path.unlink()
            except OSError:
                pass


def refresh(base=None, *, render: bool = False, scene: bool = True, force: bool = False,
            cycle=None) -> dict:
    """Single-flight wrapper around _refresh_body(); a busy lock waits, never races."""
    b = Path(base) if base else REPO
    lock = _RefreshLock(b / "engine_state")
    if not lock.acquire():
        return {"ok": False, "changed": False, "stage": "lock_busy",
                "error": "another weave refresh is still running"}
    try:
        return _refresh_body(base, render=render, scene=scene, force=force, cycle=cycle)
    finally:
        lock.release()


def _refresh_body(base=None, *, render: bool = False, scene: bool = True, force: bool = False,
                  cycle=None) -> dict:
    """Deterministically bring the weave projection up to the estate state.

    Idempotent: when the canonical source digest is unchanged (and the artifacts are intact)
    nothing is rewritten. ``scene=False`` refreshes the data/live layers only.
    """
    base = Path(base) if base else REPO
    es = base / "engine_state"
    log = es / "weave_runtime_log.jsonl"
    t0 = time.time()

    def _fail(stage, **extra):
        row = {"kind": "weave_refresh_failed", "ts": _now(), "stage": stage,
               "engine": ENGINE, **extra}
        try:
            _append_jsonl(log, row)
        except Exception:
            pass
        return {"ok": False, "changed": False, "stage": stage, **extra}

    builder = es / "weave_build.py"
    live_py = es / "weave_live.py"
    bundle_py = es / "bundle.py"
    if not builder.is_file() or not live_py.is_file():
        return _fail("missing_inputs", error="weave_build.py or weave_live.py missing")

    # 1. rebuild the weave from estate state (never touches estate stores)
    r = _run([sys.executable, *PY_FLAGS, str(builder)], cwd=es, timeout=600, env=_py_env())
    if r.returncode != 0:
        return _fail("weave_build", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])

    digest = source_digest(base)
    prev = _load(es / "weave_runtime.json")
    # 1b. fixed point: when the estate state moved (or there is no published digest yet),
    # re-derive until the canonical digest is stable across a rebuild (the conservation
    # ledger records deltas, so a moved state may need one more pass to converge).
    if prev.get("digest") != digest:
        for _ in range(3):
            r = _run([sys.executable, *PY_FLAGS, str(builder)], cwd=es, timeout=600, env=_py_env())
            if r.returncode != 0:
                return _fail("weave_build", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
            again = source_digest(base)
            if again == digest:
                break
            digest = again
    # Stamp the canonical view registry with the same digest so every view (human scenes,
    # machine wall, downstream readers) describes exactly this estate state.
    try:
        from . import weave_views as _weave_views
    except ImportError:
        import weave_views as _weave_views
    try:
        _weave_views.write_registry(base, digest)
    except OSError:
        pass
    manifest = _load(es / "estate_weave_manifest.json")
    live = _load(es / "weave_live_status.json")
    live_health = bool((live.get("health") or {}).get("ok")) if isinstance(live.get("health"), dict) else bool(live.get("health"))

    unchanged = (
        not force
        and prev.get("digest") == digest
        and bool(prev.get("health_ok"))
        and manifest.get("source_digest") == digest
        and _scene_matches_manifest(manifest, es)
        and live_health
        and int(live.get("cycle", -1)) == int(prev.get("cycle", -2))
        and ((not scene) or bool(prev.get("scene")))
    )
    if unchanged:
        return {"ok": True, "changed": False, "digest": digest, "cycle": prev.get("cycle"),
                "scene": prev.get("scene") or {}, "counts": prev.get("counts") or {},
                "prev_digest": prev.get("digest")}

    # 2. live layer (delta/cycle/status). FU_SKIP_BUNDLE keeps the bundle step ordered here.
    r = _run([sys.executable, *PY_FLAGS, str(live_py)], cwd=es, timeout=600, env=_py_env())
    if r.returncode != 0:
        return _fail("weave_live", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
    live = _load(es / "weave_live_status.json")
    health = live.get("health") or {}
    if isinstance(health, dict) and not health.get("ok"):
        return _fail("weave_live_health", health=health, cycle=live.get("cycle"))

    # 3. viewer bundle
    if bundle_py.is_file():
        r = _run([sys.executable, *PY_FLAGS, str(bundle_py)], cwd=es, timeout=600, env=_py_env())
        if r.returncode != 0:
            return _fail("bundle", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])

    # 4. Blender scene (atomic replace)
    scene_counts = prev.get("scene") or {}
    if scene:
        built = build_scene(base, render=render, digest=digest)
        if not built.get("ok"):
            return _fail("blender_scene", **{k: v for k, v in built.items() if k not in ("ok", "stage")})
        scene_counts = {k: v for k, v in built.items() if k not in ("ok", "stage", "rc", "error")}

    # 5. manifest + runtime state + log
    ts = _now()
    live_counts = live.get("counts") or {}
    artifacts = _manifest_artifacts(es)
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_utc": ts,
        "source_digest": digest,
        "generator": ["engine_state/weave_build.py", "engine_state/blender_weave_scene.py",
                      "Core/recomposition/weave.py"],
        "governing_entrypoint": GOVERNING,
        "authority_effect": AUTHORITY,
        "artifacts": artifacts,
        "counts": dict(live_counts, **({"scene": scene_counts} if scene_counts else {})),
        "priority_top10": _priority_top10(es),
    }
    manifest_sha = _atomic_write_json(es / "estate_weave_manifest.json", manifest)

    rt = {
        "schema": RUNTIME_SCHEMA,
        "engine": ENGINE,
        "digest": digest,
        "cycle": live.get("cycle"),
        "generated_utc": ts,
        "health_ok": True,
        "counts": live_counts,
        "scene": scene_counts,
        "scene_rendered": bool(render),
        "manifest_sha256": manifest_sha,
        "artifacts": {k: {"sha256": v.get("sha256"), "bytes": v.get("bytes")}
                      for k, v in artifacts.items()},
        "governing_entrypoint": GOVERNING,
        "authority_effect": AUTHORITY,
    }
    _atomic_write_json(es / "weave_runtime.json", rt)

    row = {
        "kind": "weave_refresh",
        "ts": ts,
        "engine": ENGINE,
        "digest": digest,
        "prev_digest": prev.get("digest"),
        "cycle": live.get("cycle"),
        "changed": True,
        "scene_rebuilt": bool(scene),
        "render": bool(render),
        "scene": scene_counts,
        "counts": live_counts,
        "manifest_sha256": manifest_sha,
        "elapsed_seconds": round(time.time() - t0, 2),
        "caller_cycle": cycle,
    }
    _append_jsonl(log, row)
    return {"ok": True, "changed": True, "digest": digest, "cycle": live.get("cycle"),
            "scene": scene_counts, "counts": live_counts, "manifest_sha256": manifest_sha,
            "elapsed_seconds": row["elapsed_seconds"]}


def _cli_print(payload: dict):
    print(json.dumps(payload, indent=1))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "status"
    if mode == "status":
        _cli_print(status())
    elif mode == "run":
        _cli_print(refresh())
    else:
        print("usage: python -B Core/recomposition/weave.py [status|run]")
        sys.exit(2)
