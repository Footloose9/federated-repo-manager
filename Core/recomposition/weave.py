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


def _weave_views_module():
    """The view registry module (Core.recomposition.weave_views), also when this file is
    executed as a plain script with no package context.

    A long-lived cycle process can keep an older imported copy across a code update; when the
    cached copy lacks the current registry features (``build_focus``), reload it so the
    registry never regresses to the focus-less shape.
    """
    import importlib
    try:
        from . import weave_views as m
    except ImportError:
        import importlib.util
        path = Path(__file__).with_name("weave_views.py")
        spec = importlib.util.spec_from_file_location("weave_views", str(path))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    if not hasattr(m, "build_focus"):
        try:
            m = importlib.reload(m)
        except Exception:
            pass
    return m


# --------------------------------------------------------------------------- digest
# The builder's own outputs: they are digest inputs because the published projection is
# part of the estate state, but they say nothing about whether a rebuild is needed.
BUILDER_OUTPUTS = (
    "engine_state/fabrica_ultima_weave.json",
    "engine_state/priority_scores.json",
    "engine_state/conservation_ledger.json",
)
SOURCE_INPUTS = tuple(f for f in INPUT_FILES if f not in BUILDER_OUTPUTS)


def _digest_over(base: Path, files) -> str:
    h = hashlib.sha256()
    for rel in files:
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


def source_digest(base=None) -> str:
    """Canonical sha256 of the projection's semantic inputs (timestamp-free, order-stable)."""
    base = Path(base) if base else REPO
    return _digest_over(base, INPUT_FILES)


def inputs_digest(base=None) -> str:
    """Digest of everything a weave_build pass reads (the builder outputs excluded).

    A refresh whose inputs_digest, published digest and artifacts all match the last
    published runtime needs no weave_build pass at all; that turns an idle refresh from a
    full rebuild into a read-only check.
    """
    base = Path(base) if base else REPO
    return _digest_over(base, SOURCE_INPUTS)


def _inputs_stamp(base: Path):
    """Cheap stat fingerprint of the weave inputs: [[rel, mtime_ns, size], ...].

    The engine hook calls refresh() every cycle; re-reading and parsing ~60 MB of JSON just
    to learn nothing changed costs seconds per cycle. Identical stat stamps (same size and
    nanosecond mtime) let an idle refresh answer from the stat data alone.
    """
    out = []
    for rel in INPUT_FILES:
        try:
            st = (base / rel).stat()
            out.append([rel, st.st_mtime_ns, st.st_size])
        except OSError:
            out.append([rel, None, None])
    return out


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
    _add("preview_views_wall", "estate_weave_views_wall.png", view="machine_wall")
    _add("views_registry", "weave_views.json")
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
    driver cannot wedge the projection.

    S1 lease binding: the pid file stays the immediate gate and the same scope is leased
    in the coordination ledger (Core.coordination.driver_leases) — the lease records the
    holder, its TTL, a real conflict answer and the dead-holder/expired recovery path.
    """

    def __init__(self, es: Path, wait_s: float = 2.0, name: str = "weave_refresh.lock",
                 lease_ttl_s: float = 900.0):
        self.path = es / name
        self.wait_s = wait_s
        self.held = False
        self.lease_ttl_s = lease_ttl_s
        self.lease_id = None
        self._heartbeat = None

    def _take_pidfile(self) -> bool:
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if not self._holder_alive():
                try:
                    self.path.unlink()
                except OSError:
                    pass
            return False
        try:
            os.write(fd, f"{os.getpid()}\n".encode())
        finally:
            os.close(fd)
        return True

    def _take_lease(self) -> bool:
        """True = lease held (or ledger unavailable → pid file alone gates);
        False = a live lease holder owns this scope."""
        try:
            from ..coordination import driver_leases
            res = driver_leases.acquire(self.path.parent, scope_id=self.path.name,
                                        holder_role=self.path.stem, ttl_s=self.lease_ttl_s)
        except Exception:
            return True
        status = res.get("status")
        if status == "ACTIVE":
            self.lease_id = res.get("lease_id")
            try:
                from ..coordination.driver_leases import start_heartbeat
                self._heartbeat = start_heartbeat(self.path.parent, self.lease_id,
                                                  f"pid:{os.getpid()}", ttl_s=self.lease_ttl_s)
            except Exception:
                self._heartbeat = None
            return True
        if status in ("CONFLICT", "READ_RECONCILE_ONLY"):
            return False
        return True  # FAIL_CLOSED → degrade to the pid gate

    def _drop_pidfile(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass

    def acquire(self) -> bool:
        deadline = time.time() + self.wait_s
        while True:
            if self._take_pidfile():
                if self._take_lease():
                    self.held = True
                    return True
                self._drop_pidfile()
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
            if self._heartbeat is not None:
                try:
                    self._heartbeat.stop()
                except Exception:
                    pass
                self._heartbeat = None
            if self.lease_id:
                try:
                    from ..coordination import driver_leases
                    driver_leases.release(self.path.parent, lease_id=self.lease_id,
                                          holder_instance_id=f"pid:{os.getpid()}")
                except Exception:
                    pass
                self.lease_id = None
            self._drop_pidfile()


def refresh(base=None, *, render: bool = False, scene: bool = True, force: bool = False,
            cycle=None, wait_s: float = 2.0) -> dict:
    """Single-flight wrapper around _refresh_body(); a busy lock waits, never races.

    The engine's own cycle hook (Core.autonomous_integration) runs this on every cycle and
    must not block for the minutes a full rebuild takes, so a busy lock yields a benign
    skipped result: the holder publishes the same projection. The CLI (steward) waits
    longer because it has no cycle to hold up.
    """
    b = Path(base) if base else REPO
    lock = _RefreshLock(b / "engine_state", wait_s=wait_s)
    if not lock.acquire():
        return {"ok": True, "changed": False, "skipped": True, "stage": "lock_busy",
                "digest": source_digest(b),
                "note": "another weave refresh holds the lock; deferred to it"}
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

    stage_s = {}
    prev = _load(es / "weave_runtime.json")
    manifest = _load(es / "estate_weave_manifest.json")
    live = _load(es / "weave_live_status.json")
    live_health = bool((live.get("health") or {}).get("ok")) if isinstance(live.get("health"), dict) else bool(live.get("health"))
    views_doc = _load(es / "weave_views.json")
    cur_stamp = _inputs_stamp(base)
    if (not force and prev.get("inputs_stamp") == cur_stamp
            and prev.get("digest") and prev.get("inputs_digest")):
        # stat says every input is byte-for-byte the file the published runtime was built
        # from: answer from the published values without parsing the big JSON inputs.
        cur_inputs = prev.get("inputs_digest")
        digest = prev.get("digest")
        stat_agrees = True
    else:
        cur_inputs = inputs_digest(base)
        digest = source_digest(base)
        stat_agrees = False

    # 0. fast no-op: the builder inputs, the published digest, manifest, scene and live
    # layer all agree with the last published runtime, so no builder pass is needed.
    # weave_build reads the largest estate files (capabilities/components), so skipping it
    # keeps an idle refresh a read-only check of a second or two. A views registry that
    # lags the published digest is restamped here without rebuilding the projection.
    base_agrees = (
        not force
        and prev.get("inputs_digest") == cur_inputs
        and prev.get("digest") == digest
        and bool(prev.get("health_ok"))
        and manifest.get("source_digest") == digest
        and _scene_matches_manifest(manifest, es)
        and live_health
        and int(live.get("cycle", -1)) == int(prev.get("cycle", -2))
        and ((not scene) or bool(prev.get("scene")))
    )
    if base_agrees:
        out = {"ok": True, "changed": False, "digest": digest, "cycle": prev.get("cycle"),
               "scene": prev.get("scene") or {}, "counts": prev.get("counts") or {},
               "prev_digest": prev.get("digest"), "skipped_build": True,
               "stat_fast_path": stat_agrees}
        if prev.get("inputs_digest") != cur_inputs or prev.get("inputs_stamp") != cur_stamp:
            try:
                prev["inputs_digest"] = cur_inputs
                prev["inputs_stamp"] = cur_stamp
                _atomic_write_json(es / "weave_runtime.json", prev)
            except OSError:
                pass
        if (not views_doc) or views_doc.get("source_digest") != digest:
            try:
                _weave_views_module().write_registry(base, digest)
            except OSError:
                pass
            out["views_registry_restamped"] = True
        return out

    # 1. rebuild the weave from estate state (never touches estate stores)
    tb = time.time()
    r = _run([sys.executable, *PY_FLAGS, str(builder)], cwd=es, timeout=600, env=_py_env())
    if r.returncode != 0:
        return _fail("weave_build", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
    builds = 1
    digest = source_digest(base)
    # 1b. one fixed-point pass when the state moved while the builder ran. Bounded to a
    # single extra pass: the engine's live churn (morphisms grow and prune each cycle) can
    # move the digest faster than a pass reads it, and a longer loop cannot converge — the
    # next refresh catches residual drift.
    if prev.get("digest") != digest:
        r = _run([sys.executable, *PY_FLAGS, str(builder)], cwd=es, timeout=600, env=_py_env())
        if r.returncode != 0:
            return _fail("weave_build", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
        builds += 1
        digest = source_digest(base)
    stage_s["build"] = round(time.time() - tb, 2)
    stage_s["builds"] = builds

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
        # The projection is current; still record the builder-input digest (so the next
        # idle refresh takes the fast path) and restamp a lagging views registry.
        if prev.get("inputs_digest") != cur_inputs or prev.get("inputs_stamp") != cur_stamp:
            try:
                prev["inputs_digest"] = cur_inputs
                prev["inputs_stamp"] = cur_stamp
                _atomic_write_json(es / "weave_runtime.json", prev)
            except OSError:
                pass
        if (not views_doc) or views_doc.get("source_digest") != digest:
            try:
                _weave_views_module().write_registry(base, digest)
            except OSError:
                pass
        return {"ok": True, "changed": False, "digest": digest, "cycle": prev.get("cycle"),
                "scene": prev.get("scene") or {}, "counts": prev.get("counts") or {},
                "prev_digest": prev.get("digest")}

    # 2. live layer (delta/cycle/status). FU_SKIP_BUNDLE keeps the bundle step ordered here.
    tl = time.time()
    r = _run([sys.executable, *PY_FLAGS, str(live_py)], cwd=es, timeout=600, env=_py_env())
    if r.returncode != 0:
        return _fail("weave_live", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
    live = _load(es / "weave_live_status.json")
    health = live.get("health") or {}
    if isinstance(health, dict) and not health.get("ok"):
        return _fail("weave_live_health", health=health, cycle=live.get("cycle"))
    stage_s["live"] = round(time.time() - tl, 2)

    # 3. viewer bundle
    tbl = time.time()
    if bundle_py.is_file():
        r = _run([sys.executable, *PY_FLAGS, str(bundle_py)], cwd=es, timeout=600, env=_py_env())
        if r.returncode != 0:
            return _fail("bundle", rc=r.returncode, error=(r.stderr or r.stdout or "")[-400:])
    stage_s["bundle"] = round(time.time() - tbl, 2)

    # 4. Blender scene (atomic replace)
    tsn = time.time()
    scene_counts = prev.get("scene") or {}
    if scene:
        built = build_scene(base, render=render, digest=digest)
        if not built.get("ok"):
            return _fail("blender_scene", **{k: v for k, v in built.items() if k not in ("ok", "stage")})
        scene_counts = {k: v for k, v in built.items() if k not in ("ok", "stage", "rc", "error")}
    stage_s["scene"] = round(time.time() - tsn, 2)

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
        "inputs_digest": cur_inputs,
        "inputs_stamp": cur_stamp,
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
    # Stamp the canonical view registry immediately before the runtime publish, so no
    # reader observes a registry digest ahead of the runtime digest it describes.
    try:
        _weave_views_module().write_registry(base, digest)
    except OSError:
        pass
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
        "stage_seconds": stage_s,
        "elapsed_seconds": round(time.time() - t0, 2),
        "caller_cycle": cycle,
    }
    _append_jsonl(log, row)
    return {"ok": True, "changed": True, "digest": digest, "cycle": live.get("cycle"),
            "scene": scene_counts, "counts": live_counts, "manifest_sha256": manifest_sha,
            "stage_seconds": stage_s, "elapsed_seconds": row["elapsed_seconds"]}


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
