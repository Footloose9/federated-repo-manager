"""Cold owner-local tests for the Root project's execution-surface menu.

Tests do not register a native provider, modify ProjectBrainStore or dispatch work.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(__file__).resolve().parent
PB = Path(r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
ORIGINAL = WORK / "ROOT_AGENTS_PRE_EXECUTION_SURFACE_MENU_R001.md"
AGENTS = ROOT / "AGENTS.md"
MENU = WORK / "ROOT_EXECUTION_SURFACE_MENU_R001.md"
CATALOG = WORK / "ROOT_EXECUTION_SURFACE_MENU_R001.json"
OLD_HASH = "931B06EB93010209906949C2A3CAA05A241B74591E7578755859A07EE7EA3E39"


def test_original_instructions_exactly_preserved_as_rollback_copy():
    assert hashlib.sha256(ORIGINAL.read_bytes()).hexdigest().upper() == OLD_HASH
    assert AGENTS.read_text(encoding="utf-8").startswith(ORIGINAL.read_text(encoding="utf-8").rstrip("\n"))


def test_project_instructions_link_one_authoritative_recipe():
    text = AGENTS.read_text(encoding="utf-8")
    assert text.count("## Execution surface selection and fix-in-place") == 1
    assert "work/ROOT_EXECUTION_SURFACE_MENU_R001.md" in text
    assert "work/ROOT_EXECUTION_SURFACE_MENU_R001.json" in text
    assert "offer is never a grant" in text


def test_menu_has_all_six_surfaces_and_explicit_non_authority():
    cfg = json.loads(CATALOG.read_text(encoding="utf-8"))
    assert cfg["schema"] == "BG_EXECUTION_SURFACE_MENU_R001"
    assert cfg["status"] == "OWNER_LOCAL_PROJECT_INSTRUCTION_ADOPTED_NOT_ROOT_NATIVE"
    ids = [row["id"] for row in cfg["surfaces"]]
    assert len(ids) == len(set(ids)) == 6
    assert set(ids) == {
        "CHAT_DIRECT", "WORK_QUARTERBACK", "CODEX_EXISTING_THREAD",
        "CODEX_LOCAL_CLI", "PB_NATIVE_HIVE", "DIRECT_CONNECTOR",
    }
    assert cfg["authority"]["no_task_created"] is True
    assert cfg["authority"]["no_lease_created"] is True
    assert cfg["authority"]["no_process_launched_by_menu"] is True
    assert cfg["authority"]["no_effect_granted"] is True
    assert "R040_CALLER_DEVICE_SESSION_AUTHENTICATION" in cfg["outstanding_native_adoption"]


def test_menu_prefers_reuse_and_does_not_claim_dispatch():
    cfg = json.loads(CATALOG.read_text(encoding="utf-8"))
    priorities = cfg["precedence"]
    assert priorities.index("REUSE_ACCEPTED_WORK") < priorities.index("SELECT_EXISTING_QUALIFIED_WORKER")
    assert priorities.index("PRESERVE_OCCUPIED_WORK") < priorities.index("HANDOFF_ONLY_THROUGH_SUPPORTED_ROUTE")
    assert cfg["dedupe"]["active"] == "DO_NOT_RACE_OWNER"
    assert cfg["dedupe"]["accepted"] == "REUSE_RECEIPT_AND_NEXT_DEPENDENCY"


def test_human_recipe_mentions_capability_risks():
    text = MENU.read_text(encoding="utf-8")
    for phrase in (
        "CHECK_IN_AND_WORK", "BEFORE_DURABLE_WRITE", "R040",
        "Work mode", "Codex CLI", "source-bound", "No fabricated claims",
    ):
        assert phrase in text


def test_existing_native_session_intent_router_reused():
    sys.path.insert(0, str(PB))
    from src.core.session_intent_router import route_session_intent

    res = route_session_intent({
        "schema": "PB_MINIMAL_SESSION_INTENT_V1",
        "request_id": "MENU_TEST:CHECK_IN",
        "intent": "CHECK_IN_AND_WORK",
    })
    assert res["status"] == "PASS"
    assert res["interaction_mode"] == "CHECK_IN_AND_WORK"
    assert res["authority_effect"] == "NONE"


def test_existing_native_worker_selection_never_claims_fallback_authority():
    sys.path.insert(0, str(PB))
    from src.core.root_first_worker_selection import select_worker_offer

    res = select_worker_offer(
        local_child_offer={"status": "NO_COMPATIBLE_CHILD_TASK"},
        portfolio_dispatch=None,
    )
    assert res["status"] == "ROOT_PORTFOLIO_REQUIRED_BEFORE_PARK"
    assert res["selection_creates_claim"] is False
    assert res["selection_creates_lease"] is False
    assert res["selection_grants_authority"] is False


def test_local_codex_preflight_is_part_of_reuse_first_menu():
    script = WORK / "ROOT_CODEX_LOCAL_CAPABILITY_PREFLIGHT_R001.ps1"
    assert script.is_file()
    source = script.read_text(encoding="utf-8")
    assert "--version" in source
    assert "--help" in source
    assert "Get-CimInstance Win32_OperatingSystem" in source
    assert "CODEX_CLI_AVAILABLE_REQUIRES_EXACT_TASK_AND_MONITORING" in source
    assert "advisory_only_not_a_launch_floor = $true" in source
    assert "DEFER_NEW_CODEX_WORKER" not in source
    assert "MinAvailableMiB = 2048" not in source
    assert "UNCLASSIFIED_CODEX_PROCESS_CHECK_OWNERSHIP" in source
    assert "cli_started = $false" in source
    assert "qualified_execution_authority = $false" in source
    assert "ROOT_CODEX_LOCAL_CAPABILITY_PREFLIGHT_R001.ps1" in MENU.read_text(encoding="utf-8")
    assert "--no-daemon" in MENU.read_text(encoding="utf-8")


def test_codex_preflight_does_not_embed_unsafe_launch_permissions():
    source = (WORK / "ROOT_CODEX_LOCAL_CAPABILITY_PREFLIGHT_R001.ps1").read_text(encoding="utf-8")
    assert "dangerously-bypass-approvals-and-sandbox" in source
    assert "& $selected.FullName exec" not in source
    assert "Start-Process" not in source
    assert "Stop-Process" not in source
    assert "Kill-Process" not in source
