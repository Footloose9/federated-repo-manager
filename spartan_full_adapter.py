"""Hermes facade for the incumbent Spartan/Brain Code route.

The facade exposes ALL Brain Code routes (read + write) with Hermes bridge
integration. The observational handshake invokes only READ_ONLY_ROUTES and
never calls a write-classified route.
"""

from __future__ import annotations
import datetime
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Optional

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover
    FastMCP = None  # type: ignore

CMD_EXE = Path(r"C:\Windows\System32\cmd.exe")
BRAIN_CODE = Path(r"C:\Users\iamhu\.local\bin\brain-code.cmd")
GIT_DIRS = [r"C:\Program Files\Git\cmd", r"C:\Program Files\Git\bin"]

# ALL routes - organized by module
ALL_ROUTES = {
    "models": {"status", "selftest"},
    "source": {"selftest", "scan", "impact", "lookup"},
    "worktree": {"selftest", "status", "pilot"},
    "custody": {"status", "selftest"},
    "reviewed": {"status", "selftest"},
    "qa": {"run", "status", "selftest"},
    "worker": {"status", "selftest", "draft", "impact"},
}

# Routes that are write/mutating operations
WRITE_ROUTES = {
    ("worktree", "pilot"),      # Creates pilot worktrees
    ("worker", "draft"),        # Creates worker drafts
    ("worker", "impact"),       # Generates impact analysis
    ("qa", "run"),              # Runs QA (can have side effects)
    ("source", "scan"),         # Scans source (may update indexes)
    ("source", "impact"),       # Impact analysis
    ("source", "lookup"),       # Symbol lookup
    ("source", "selftest"),     # Source selftest
    ("models", "selftest"),     # Model selftest
    ("worktree", "selftest"),   # Worktree selftest
    ("custody", "selftest"),    # Custody selftest
    ("reviewed", "selftest"),   # Reviewed selftest
    ("qa", "selftest"),         # QA selftest
    ("worker", "selftest"),     # Worker selftest
}

# Read-only routes (safe, no side effects)
READ_ONLY_ROUTES = {
    ("models", "status"),
    ("worktree", "status"),
    ("custody", "status"),
    ("reviewed", "status"),
    ("qa", "status"),
    ("worker", "status"),
}

HANDSHAKE_SCHEMA = "BG_ROOT_M001_HERMES_SPARTAN_READONLY_HANDSHAKE_V2"
HANDSHAKE_ROUTES = (
    ("models", "status"),
    ("worktree", "status"),
    ("custody", "status"),
    ("reviewed", "status"),
    ("qa", "status"),
    ("worker", "status"),
)


def build_command(module: str, action: str, **kwargs) -> list[str]:
    """Build brain-code command with arguments."""
    if module not in ALL_ROUTES or action not in ALL_ROUTES[module]:
        raise ValueError(f"INVALID_SPARTAN_ROUTE: {module} {action}")
    
    if not CMD_EXE.is_file() or not BRAIN_CODE.is_file():
        raise FileNotFoundError("SPARTAN_ENTRYPOINT_UNAVAILABLE")
    
    cmd = [str(CMD_EXE), "/d", "/c", "call", str(BRAIN_CODE), module, action]
    
    # Add optional arguments
    if kwargs.get("expected_head"):
        cmd.extend(["--expected-head", kwargs["expected_head"]])
    if kwargs.get("symbol"):
        cmd.extend(["--symbol", kwargs["symbol"]])
    if kwargs.get("indexed_commit"):
        cmd.extend(["--indexed-commit", kwargs["indexed_commit"]])
    if kwargs.get("snapshot"):
        cmd.append("--snapshot")
    if kwargs.get("changed"):
        cmd.extend(["--changed", kwargs["changed"]])
    if kwargs.get("plan"):
        cmd.extend(["--plan", kwargs["plan"]])
    
    return cmd


def parse_result(stdout: str, stderr: str = "") -> dict[str, Any]:
    """Parse structured JSON result from brain-code output without injecting defaults."""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise RuntimeError("SPARTAN_STRUCTURED_RESULT_MISSING:" + stderr[-400:])


def result_digest(result: dict[str, Any]) -> str:
    """Canonical digest binding the adapter's parsed route result."""
    payload = {k: v for k, v in result.items() if k != "adapter_result_sha256"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _source_observation(path: Path) -> dict[str, Any]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        return {"sha256": None, "bytes": None, "error": type(exc).__name__ + ":" + str(exc)}
    return {"sha256": hashlib.sha256(data).hexdigest().upper(), "bytes": len(data)}


def _qualify_handshake_result(module: str, action: str, result: dict[str, Any]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    key = f"{module} {action}"
    if result.get("route") != key:
        reasons.append("ROUTE_IDENTITY_MISMATCH")
    if (module, action) in WRITE_ROUTES or result.get("is_write_operation") is not False:
        reasons.append("WRITE_ROUTE_IN_HANDSHAKE")
    if result.get("process_returncode") != 0:
        reasons.append("PROCESS_RETURNCODE_NONZERO")
    if result.get("adapter_status") == "SPARTAN_ROUTE_REFUSED":
        reasons.append("SPARTAN_ROUTE_REFUSED")
    if result.get("adapter_status") != "SPARTAN_ROUTE_READ_RESULT":
        reasons.append("ADAPTER_STATUS_NOT_READ_RESULT")
    if not isinstance(result.get("status"), str) or not result.get("status"):
        reasons.append("RESULT_STATUS_MISSING")
    digest = result.get("adapter_result_sha256")
    if not isinstance(digest, str) or digest != result_digest(result):
        reasons.append("RESULT_DIGEST_MISMATCH")
    if result.get("authority_effect") not in (None, "NONE"):
        reasons.append("ROUTE_AUTHORITY_EFFECT_CLAIMED")
    if result.get("native_root_accepted") not in (None, False):
        reasons.append("ROUTE_NATIVE_ROOT_ACCEPTANCE_CLAIMED")
    if result.get("protected_effects") not in (None, 0):
        reasons.append("ROUTE_REPORTED_PROTECTED_EFFECTS")
    return ("OBSERVED" if not reasons else "UNQUALIFIED"), reasons


def _reported_protected_effects(result: dict[str, Any]) -> int:
    value = result.get("protected_effects")
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    return 0


def run_route(module: str, action: str, timeout=None, **kwargs) -> dict[str, Any]:
    """Execute a Spartan route and return structured result."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in {"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"}}
    env["PATH"] = ";".join(GIT_DIRS + [env.get("PATH", "")])
    
    is_write = (module, action) in WRITE_ROUTES
    
    proc = subprocess.run(
        build_command(module, action, **kwargs),
        capture_output=True, text=True,
        errors="replace", timeout=timeout, env=env,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    
    result = parse_result(proc.stdout, proc.stderr)
    result.update({
        "route": f"{module} {action}",
        "process_returncode": proc.returncode,
        "is_write_operation": is_write,
    })
    
    if proc.returncode != 0:
        result["adapter_status"] = "SPARTAN_ROUTE_REFUSED"
    elif is_write:
        result["adapter_status"] = "SPARTAN_ROUTE_WRITE_COMPLETE"
    else:
        result["adapter_status"] = "SPARTAN_ROUTE_READ_RESULT"
    result["adapter_result_sha256"] = result_digest(result)
    
    return result


# Hermes bridge integration
class HermesBridge:
    """Bridge to Hermes Agent for continuous synthesis."""
    
    def __init__(self):
        self.hermes_available = False
        self._check_hermes()
    
    def _check_hermes(self):
        try:
            import hermes_agent
            self.hermes_available = True
        except ImportError:
            pass
    
    def send_to_hermes(self, prompt: str) -> dict[str, Any]:
        """Send a prompt to Hermes for synthesis."""
        if not self.hermes_available:
            return {"status": "HERMES_UNAVAILABLE", "prompt": prompt}
        
        # This would integrate with Hermes' internal API
        # For now, return a structured response
        return {
            "status": "HERMES_BRIDGE_READY",
            "prompt": prompt,
            "note": "Hermes integration endpoint - requires Hermes runtime"
        }
    
    def request_synthesis(self, spartan_result: dict, context: str = "") -> dict:
        """Request Hermes to synthesize Spartan output."""
        prompt = f"""Spartan route result: {json.dumps(spartan_result, default=str)}
Context: {context}
Synthesize this into actionable insights for the Fabrica Ultima estate."""
        return self.send_to_hermes(prompt)


# Global bridge instance
_hermes_bridge = HermesBridge()


def collect_handshake(root: Optional[Path] = None) -> dict[str, Any]:
    """Observe read-only route integrity and current owner source without authority claims.

    Write-classified routes are never invoked. The historical bootstrap gate is
    not a prerequisite for the clean successor's owner-source observation.
    """
    observed_at = _utc_now()
    root_path = Path(root) if root is not None else Path(__file__).resolve().parent
    owner = root_path / "SPARTAN_300_AGENTS.md"
    adapter_path = Path(__file__).resolve()
    selected_paths = [owner, adapter_path]

    def snapshot_sources() -> dict[str, dict[str, Any]]:
        return {str(path): _source_observation(path) for path in selected_paths}

    before_sources = snapshot_sources()
    owner_before = before_sources[str(owner)]
    adapter_before = before_sources[str(adapter_path)]

    owner_observation: dict[str, Any] = {
        "path": str(owner),
        "sha256": owner_before.get("sha256"),
        "bytes": owner_before.get("bytes"),
        "basis": "DIRECT_OWNER_DOCUMENT_DIGEST_READBACK",
        "historical_gate_dependency": "NONE",
        "loaded_worker_generation": "NOT_ESTABLISHED",
    }
    if owner_before.get("sha256"):
        owner_observation["status"] = "VERIFIED_OWNER_LOCAL_SOURCE"
    else:
        owner_observation["status"] = "NOT_VERIFIED"
        owner_observation["reason"] = "OWNER_SOURCE_UNREADABLE:" + owner_before.get("error", "missing")

    results: list[dict[str, Any]] = []
    dispositions: dict[str, str] = {}
    qualifications: dict[str, dict[str, Any]] = {}
    route_statuses: dict[str, str] = {}
    write_routes_invoked = 0
    reported_protected_effects = 0

    for module, action in HANDSHAKE_ROUTES:
        key = f"{module} {action}"
        try:
            result = run_route(module, action)
        except Exception as exc:
            reason = type(exc).__name__ + ":" + str(exc)
            dispositions[key] = "UNAVAILABLE"
            qualifications[key] = {
                "disposition": "UNAVAILABLE",
                "reasons": ["ROUTE_EXCEPTION"],
                "error": reason,
            }
            route_statuses[key] = "UNAVAILABLE"
            results.append({"route": key, "status": "UNAVAILABLE", "reason": reason})
            continue
        if not isinstance(result, dict):
            dispositions[key] = "UNAVAILABLE"
            qualifications[key] = {
                "disposition": "UNAVAILABLE",
                "reasons": ["RESULT_NOT_STRUCTURED"],
            }
            route_statuses[key] = "UNAVAILABLE"
            results.append({"route": key, "status": "UNAVAILABLE", "reason": "RESULT_NOT_STRUCTURED"})
            continue

        disposition, reasons = _qualify_handshake_result(module, action, result)
        dispositions[key] = disposition
        qualifications[key] = {
            "disposition": disposition,
            "reasons": reasons,
            "process_returncode": result.get("process_returncode"),
            "adapter_status": result.get("adapter_status"),
            "adapter_result_sha256": result.get("adapter_result_sha256"),
        }
        status_value = result.get("status")
        route_statuses[key] = status_value if isinstance(status_value, str) and status_value else "MISSING"
        if (module, action) in WRITE_ROUTES or result.get("is_write_operation") is True:
            write_routes_invoked += 1
        reported_protected_effects += _reported_protected_effects(result)
        results.append(result)

    after_sources = snapshot_sources()
    selected_sources: list[dict[str, Any]] = []
    measured = True
    changed = False
    for path in selected_paths:
        key = str(path)
        before = before_sources[key]
        after = after_sources[key]
        before_sha = before.get("sha256")
        after_sha = after.get("sha256")
        if before_sha is None or after_sha is None:
            measured = False
            unchanged = False
        else:
            unchanged = before_sha == after_sha
        if not unchanged:
            changed = True
        selected_sources.append({
            "path": key,
            "before_sha256": before_sha,
            "after_sha256": after_sha,
            "unchanged": unchanged,
        })

    owner_after = after_sources[str(owner)]
    if owner_before.get("sha256"):
        if owner_after.get("sha256") != owner_before.get("sha256"):
            owner_observation["status"] = "SOURCE_CHANGED_DURING_HANDSHAKE"
            owner_observation["after_sha256"] = owner_after.get("sha256")
            owner_observation["stable_during_verification"] = False
        else:
            owner_observation["stable_during_verification"] = True

    selected_source_measurement = "MEASURED" if measured else "UNMEASURED"
    selected_source_modified = changed if measured else None

    historical = results[0] if results and isinstance(results[0], dict) else {}
    complete = (
        all(dispositions.get(f"{module} {action}") == "OBSERVED" for module, action in HANDSHAKE_ROUTES)
        and owner_observation.get("status") == "VERIFIED_OWNER_LOCAL_SOURCE"
        and selected_source_measurement == "MEASURED"
        and selected_source_modified is False
        and write_routes_invoked == 0
        and reported_protected_effects == 0
    )

    return {
        "schema": HANDSHAKE_SCHEMA,
        "status": "PASS" if complete else "PARTIAL",
        "scope": "READ_ONLY_OBSERVATION_NOT_WORK_ADMISSION",
        "authority_effect": "NONE",
        "native_root_accepted": False,
        "protected_effects": reported_protected_effects,
        "protected_effects_basis": "SUM_OF_ROUTE_REPORTED_PROTECTED_EFFECTS",
        "selected_source_modified": selected_source_modified,
        "selected_source_measurement": selected_source_measurement,
        "selected_sources": selected_sources,
        "observed_at_utc": observed_at,
        "completed_at_utc": _utc_now(),
        "source_sha256": owner_observation.get("sha256"),
        "adapter_sha256": adapter_before.get("sha256"),
        "results": results,
        "route_dispositions": dispositions,
        "route_qualifications": qualifications,
        "route_statuses": route_statuses,
        "routes_invoked": [f"{module} {action}" for module, action in HANDSHAKE_ROUTES],
        "current_owner_source": owner_observation,
        "historical_worker_source": {
            "scope": "COMMITTED_WORKTREE_PROJECTION_NOT_CURRENT_OWNER_DOCUMENT",
            "project_AGENTS_git_blob_sha256": historical.get("project_AGENTS_git_blob_sha256"),
            "source_commit": historical.get("source_commit"),
            "source_tree": historical.get("source_tree"),
        },
        "loaded_worker_adoption": "NOT_ESTABLISHED",
        "root_native_currentness": "NOT_ESTABLISHED",
        "unrelated_work_eligibility": "NOT_DETERMINED_BY_HANDSHAKE",
        "hermes_bridge": "AVAILABLE" if _hermes_bridge.hermes_available else "UNAVAILABLE",
        "write_routes_exposed": len(WRITE_ROUTES),
        "read_routes_exposed": len(READ_ONLY_ROUTES),
        "handshake_routes_inspected": len(HANDSHAKE_ROUTES),
        "write_routes_invoked": write_routes_invoked,
    }


if FastMCP is not None:
    mcp = FastMCP("spartan-full")

    @mcp.tool()
    def spartan_models_status() -> dict[str, Any]:
        """Get status of pinned Ollama model portfolio."""
        return run_route("models", "status")

    @mcp.tool()
    def spartan_models_selftest() -> dict[str, Any]:
        """Run model portfolio self-test."""
        return run_route("models", "selftest")

    @mcp.tool()
    def spartan_source_selftest() -> dict[str, Any]:
        """Run source-map read-only self-test."""
        return run_route("source", "selftest")

    @mcp.tool()
    def spartan_source_scan(expected_head: str = None, snapshot: bool = False) -> dict[str, Any]:
        """Scan Root Git source and update AST indexes."""
        return run_route("source", "scan", expected_head=expected_head, snapshot=snapshot)

    @mcp.tool()
    def spartan_source_impact(symbol: str, expected_head: str = None) -> dict[str, Any]:
        """Project AST impact for a symbol change."""
        return run_route("source", "impact", symbol=symbol, expected_head=expected_head)

    @mcp.tool()
    def spartan_source_lookup(symbol: str, indexed_commit: str = None) -> dict[str, Any]:
        """Look up symbol definition in indexed source."""
        return run_route("source", "lookup", symbol=symbol, indexed_commit=indexed_commit)

    @mcp.tool()
    def spartan_worktree_selftest(expected_head: str = None) -> dict[str, Any]:
        """Run worktree engine self-test."""
        return run_route("worktree", "selftest", expected_head=expected_head)

    @mcp.tool()
    def spartan_worktree_status(expected_head: str = None) -> dict[str, Any]:
        """Get worktree engine status."""
        return run_route("worktree", "status", expected_head=expected_head)

    @mcp.tool()
    def spartan_worktree_pilot(expected_head: str = None, changed: str = None, plan: str = None) -> dict[str, Any]:
        """Create pilot worktree for isolated testing (WRITE OPERATION)."""
        return run_route("worktree", "pilot", expected_head=expected_head, changed=changed, plan=plan)

    @mcp.tool()
    def spartan_custody_selftest() -> dict[str, Any]:
        """Run cold custody self-test."""
        return run_route("custody", "selftest")

    @mcp.tool()
    def spartan_custody_status() -> dict[str, Any]:
        """Get cold custody status."""
        return run_route("custody", "status")

    @mcp.tool()
    def spartan_reviewed_selftest() -> dict[str, Any]:
        """Run reviewed-source custody self-test."""
        return run_route("reviewed", "selftest")

    @mcp.tool()
    def spartan_reviewed_status() -> dict[str, Any]:
        """Get reviewed-source custody status."""
        return run_route("reviewed", "status")

    @mcp.tool()
    def spartan_qa_selftest() -> dict[str, Any]:
        """Run QA engine self-test."""
        return run_route("qa", "selftest")

    @mcp.tool()
    def spartan_qa_status() -> dict[str, Any]:
        """Get QA engine status."""
        return run_route("qa", "status")

    @mcp.tool()
    def spartan_qa_run() -> dict[str, Any]:
        """Run full QA cycle (may have side effects)."""
        return run_route("qa", "run")

    @mcp.tool()
    def spartan_worker_selftest(changed: str = None) -> dict[str, Any]:
        """Run worker causal preflight self-test."""
        return run_route("worker", "selftest", changed=changed)

    @mcp.tool()
    def spartan_worker_status(changed: str = None) -> dict[str, Any]:
        """Get worker orientation."""
        return run_route("worker", "status", changed=changed)

    @mcp.tool()
    def spartan_worker_draft(plan: str) -> dict[str, Any]:
        """Create worker draft from plan (WRITE OPERATION)."""
        return run_route("worker", "draft", plan=plan)

    @mcp.tool()
    def spartan_worker_impact(changed: str) -> dict[str, Any]:
        """Generate impact analysis for changes (WRITE OPERATION)."""
        return run_route("worker", "impact", changed=changed)

    @mcp.tool()
    def spartan_handshake() -> dict[str, Any]:
        """Perform the read-only observational handshake with Hermes bridge status."""
        return collect_handshake()

    @mcp.tool()
    def spartan_hermes_synthesize(prompt: str, spartan_route: str = None) -> dict[str, Any]:
        """Request Hermes synthesis of Spartan output (Hermes bridge)."""
        context = f"Spartan route: {spartan_route}" if spartan_route else ""
        return _hermes_bridge.request_synthesis({}, context)


def main() -> None:
    if FastMCP is None:
        raise RuntimeError("MCP_SDK_UNAVAILABLE")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
