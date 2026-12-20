"""Read-only verifier for the quarantined R086 cockpit snapshot.

The R086 producer intentionally preserved its first capture under a quarantine
directory after refusing the canonical output path.  This verifier does not
move, rewrite, select, publish, or activate that capture.  It proves only that
the preserved JSON/HTML pair is intact, source-bound to the selected QB commit,
and still non-authoritative.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain")
CAPTURE = (
    ROOT
    / "work"
    / "ROOT_R086_CURRENT_R085_C01_TRANSPORT_COCKPIT_REBASE_20261108_A4N6"
    / "R086_FIRST_WRONG_DESTINATION_CAPTURE_PRESERVED"
)
SNAPSHOT_JSON = CAPTURE / "R086_EXISTING_R078_COCKPIT_CURRENT_R075_R078_ROOT_PB_SOURCE_SNAPSHOT.json"
SNAPSHOT_HTML = CAPTURE / "R086_EXISTING_R078_COCKPIT_CURRENT_R075_R078_ROOT_PB_SOURCE_SNAPSHOT.html"
SNAPSHOT_JSON_SHA256 = "D1DB82E1CFBF80E0B3059C1A94E4361E0FA0F169D13A9AB7AFFBC6FF4193EFBD"
SNAPSHOT_HTML_SHA256 = "659D141A057173DE6A0486E2A9CAF919C180C8314B440C89DCAB1A32E6E58DB8"
SELECTED_COMMIT = "79b32a9da0ae7f503a752eb59b56009f6e342b66"
SCHEMA = "BG_ROOT_R087_R086_QUARANTINED_COCKPIT_SNAPSHOT_VERIFICATION_V1"


class SnapshotRefused(RuntimeError):
    pass


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _read_exact(path: Path, expected: str, label: str, limit: int) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise SnapshotRefused(f"R087_{label}_MISSING_OR_REPARSE")
    if path.stat().st_size > limit:
        raise SnapshotRefused(f"R087_{label}_OVERSIZE")
    observed = _sha(path)
    if observed != expected:
        raise SnapshotRefused(f"R087_{label}_HASH_DRIFT")
    return path.read_bytes()


def verify() -> dict[str, Any]:
    raw_json = _read_exact(SNAPSHOT_JSON, SNAPSHOT_JSON_SHA256, "JSON", 300_000)
    raw_html = _read_exact(SNAPSHOT_HTML, SNAPSHOT_HTML_SHA256, "HTML", 500_000)
    try:
        snapshot = json.loads(raw_json.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise SnapshotRefused("R087_JSON_INVALID") from exc
    if not isinstance(snapshot, dict):
        raise SnapshotRefused("R087_JSON_OBJECT_REQUIRED")

    if snapshot.get("schema") != "BG_ROOT_R086_REUSED_EXISTING_R078_COCKPIT_SELECTED_ROOT_SOURCE_V1":
        raise SnapshotRefused("R087_SOURCE_SCHEMA_UNEXPECTED")
    if snapshot.get("status") != "PASS_R086_REUSED_EXISTING_R078_HUD_CURRENT_R075_GRAPH_R078_PB_L0":
        raise SnapshotRefused("R087_SOURCE_STATUS_UNEXPECTED")
    if snapshot.get("classification") != "OWNER_LOCAL_SOURCE_BOUND_CANDIDATE_VIEW_NOT_SELECTED":
        raise SnapshotRefused("R087_AUTHORITY_CLASSIFICATION_UNEXPECTED")
    if snapshot.get("selected_source_commit") != SELECTED_COMMIT:
        raise SnapshotRefused("R087_SELECTED_COMMIT_MISMATCH")
    if snapshot.get("root_native_accepted") is not False:
        raise SnapshotRefused("R087_ROOT_NATIVE_CLAIM_REFUSED")
    if snapshot.get("native_librarian_ack") is not False:
        raise SnapshotRefused("R087_LIBRARIAN_ACK_CLAIM_REFUSED")
    if snapshot.get("authority_effect") != "NONE":
        raise SnapshotRefused("R087_AUTHORITY_EFFECT_REFUSED")
    if snapshot.get("live_R043_transport_restarted") is not False:
        raise SnapshotRefused("R087_LIVE_TRANSPORT_CHANGE_REFUSED")
    if snapshot.get("selected_owner_launcher_modified") is not False:
        raise SnapshotRefused("R087_LAUNCHER_CHANGE_REFUSED")

    c01 = snapshot.get("C01_transport_source_provenance")
    if not isinstance(c01, dict):
        raise SnapshotRefused("R087_C01_PROVENANCE_MISSING")
    if (
        c01.get("status") != "PASS_ROOT_C01_READ_ONLY_TRANSPORT_SOURCE_PROVENANCE"
        or c01.get("source_candidate_hashes") != 10
        or c01.get("process_to_release_source_binding") != "NOT_ESTABLISHED"
        or c01.get("native_accepted") is not False
    ):
        raise SnapshotRefused("R087_C01_PROVENANCE_CLAIM_UNQUALIFIED")

    graph = snapshot.get("current_graph")
    if not isinstance(graph, dict) or graph.get("source_integrity_counts") != {
        "DRIFT": 0,
        "MATCH": 24,
        "MISSING": 0,
        "SUCCESSOR_BOUND": 5,
        "UNHASHED": 0,
        "UNRESOLVED": 0,
    }:
        raise SnapshotRefused("R087_GRAPH_INTEGRITY_NOT_SOURCE_CLOSED")

    pb_reads = snapshot.get("PB_L0_reads")
    if not isinstance(pb_reads, list) or len(pb_reads) != 5:
        raise SnapshotRefused("R087_PB_L0_READ_COUNT_UNEXPECTED")
    if any(
        not isinstance(row, dict)
        or row.get("read_status") != "PASS"
        or row.get("pb_controls_root") is not False
        or row.get("root_native_accepted") is not False
        for row in pb_reads
    ):
        raise SnapshotRefused("R087_PB_L0_BOUNDARY_UNQUALIFIED")

    effects = snapshot.get("disposable_Root_local_effect_counts")
    if not isinstance(effects, dict) or any(value != 0 for value in effects.values()):
        raise SnapshotRefused("R087_DISPOSABLE_EFFECT_ROWS_NONZERO")

    html = raw_html.decode("utf-8")
    required_markers = (
        'id="r085-current-source"',
        'id="r085-historical-notice"',
        'id="root-roadmap"',
        "CURRENT CAPTURE — SOURCE-BOUND, NONAUTHORITATIVE",
        "HISTORICAL R078 VIEW BELOW",
    )
    if any(marker not in html for marker in required_markers):
        raise SnapshotRefused("R087_COCKPIT_STRUCTURE_UNEXPECTED")
    if html.count('<iframe') != 1 or html.count('<script') != 0:
        raise SnapshotRefused("R087_COCKPIT_ACTIVE_CONTENT_UNEXPECTED")

    return {
        "schema": SCHEMA,
        "status": "PASS_R087_R086_QUARANTINED_COCKPIT_COLD_VERIFIED",
        "snapshot_json_sha256": SNAPSHOT_JSON_SHA256,
        "snapshot_html_sha256": SNAPSHOT_HTML_SHA256,
        "selected_source_commit": SELECTED_COMMIT,
        "c01_source_candidate_hashes": 10,
        "c01_process_to_release_source_binding": "NOT_ESTABLISHED",
        "root_native_accepted": False,
        "native_librarian_ack": False,
        "authority_effect": "NONE",
        "live_R043_transport_restarted": False,
        "selected_owner_launcher_modified": False,
        "disposable_effect_rows": effects,
    }
