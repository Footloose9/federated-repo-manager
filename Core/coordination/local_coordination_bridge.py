# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/local_coordination_bridge.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .session_clerical_projection import (
    EVENT_TYPES,
    project_session_coordination,
)
from .sqlite_store import ProjectBrainStore, StoreError


LEGACY_SCHEMELESS_COORDINATION_EVENTS = {
    # Exact legacy Store identities only; never generalize to arbitrary events.
    "PB_COORD_EVENT:STRATEGIC_FRONTIER_REVIEW_EVIDENCE:20260927:R001": "EVIDENCE_PUBLISHED",
    "PB_COORD_EVENT:STRATEGIC_FRONTIER_REVIEW_COMPLETE:20260927:R001": "WORK_COMPLETE",
    "PB_COORD_EVENT:LOCAL_SERVICE_CURRENTNESS:EVIDENCE:R001": "EVIDENCE_PUBLISHED",
    "PB_COORD_EVENT:LOCAL_SERVICE_CURRENTNESS:COMPLETE:R001": "WORK_COMPLETE",
}


class LocalCoordinationBridgeError(Exception):
    pass


class LocalCoordinationBridge:
    """Bind an explicitly selected ProjectBrainStore to the coordination projection.

    Selection of a store path does not assert CURRENT_RUNTIME_EPOCH.
    """

    def __init__(self, store_path: str):
        self.store_path = str(Path(store_path))
        if not Path(self.store_path).is_file():
            raise LocalCoordinationBridgeError("store_unavailable")
        self.store = ProjectBrainStore(self.store_path)
        if self.store.schema_version() is None:
            raise LocalCoordinationBridgeError("store_schema_unavailable")

    @staticmethod
    def _derive_legacy_main_ref(event: dict[str, Any]) -> tuple[str, str]:
        for ref in event.get("source_refs") or []:
            if not isinstance(ref, str):
                continue
            match = re.search(r"(?:main|merge|commit)@([0-9a-f]{7,40})", ref)
            if match:
                return f"legacy@commit:{match.group(1)}", "PROVENANCE_COMMIT_REF"
        return f"legacy@unresolved:{event.get('event_id')}", "UNRESOLVED_LEGACY_CURRENTNESS"

    def _list_events(self) -> tuple[list[dict[str, Any]], list[str], list[dict[str, str]]]:
        try:
            with self.store.connect() as con:
                rows = con.execute(
                    "SELECT rowid, payload_json, created_at_utc FROM events ORDER BY rowid"
                ).fetchall()
        except sqlite3.Error as exc:
            raise LocalCoordinationBridgeError("event_read_failed") from exc
        out = []
        legacy_timestamp_event_ids = []
        legacy_main_ref_normalizations = []
        for row in rows:
            try:
                event = json.loads(row["payload_json"])
            except json.JSONDecodeError as exc:
                raise LocalCoordinationBridgeError("event_payload_not_json") from exc
            if not isinstance(event, dict):
                raise LocalCoordinationBridgeError("event_payload_not_object")
            if event.get("event_type") not in EVENT_TYPES:
                continue

            # Store append order is the work lifecycle order. Normalize only a
            # read-side copy of otherwise valid legacy coordination rows.
            normalized = dict(event)
            normalized["_projection_order"] = int(row["rowid"])
            compatibility_fields = []
            event_id = event.get("event_id")
            expected_legacy_type = LEGACY_SCHEMELESS_COORDINATION_EVENTS.get(event_id)
            if expected_legacy_type is not None and not event.get("schema"):
                # These four existing append-only legacy events predate the
                # session-coordination schema. Infer identity *only on this
                # read-side copy*. Attribution remains explicitly UNKNOWN.
                if (
                    event.get("event_type") != expected_legacy_type
                    or not isinstance(event.get("work_id"), str)
                    or not event.get("work_id")
                    or not isinstance(event.get("source_refs"), list)
                    or not event.get("source_refs")
                    or event.get("authority_effect") != "NONE"
                    or event.get("control_plane_effect") != "COORDINATION_ONLY"
                ):
                    raise LocalCoordinationBridgeError("known_legacy_event_contract_mismatch")
                normalized["schema"] = "PB_SESSION_COORDINATION_EVENT_V1"
                normalized["session_id"] = (
                    "PB_SESSION:LEGACY_UNATTRIBUTED:"
                    + hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:24]
                )
                normalized["legacy_identity_inferred_read_only"] = True
                normalized["legacy_authenticated_worker_attribution"] = False
                compatibility_fields.extend((
                    "schema<-PINNED_LEGACY_EVENT_ID",
                    "session_id<-UNATTRIBUTED_STABLE_EVENT_ID",
                ))
            legacy_base_valid = (
                normalized.get("schema") == "PB_SESSION_COORDINATION_EVENT_V1"
                and isinstance(normalized.get("event_id"), str) and bool(normalized.get("event_id"))
                and isinstance(normalized.get("session_id"), str) and bool(normalized.get("session_id"))
                and isinstance(normalized.get("source_refs"), list) and bool(normalized.get("source_refs"))
                and normalized.get("authority_effect") == "NONE"
                and normalized.get("control_plane_effect") == "COORDINATION_ONLY"
            )
            if legacy_base_valid and not normalized.get("emitted_at_utc"):
                created_at = row["created_at_utc"]
                if isinstance(created_at, str) and created_at:
                    normalized["emitted_at_utc"] = created_at
                    compatibility_fields.append("emitted_at_utc<-created_at_utc")
                else:
                    synthetic = (
                        datetime(1970, 1, 1, tzinfo=timezone.utc)
                        + timedelta(microseconds=int(row["rowid"]))
                    )
                    normalized["emitted_at_utc"] = (
                        synthetic.isoformat().replace("+00:00", "Z")
                    )
                    compatibility_fields.append("emitted_at_utc<-legacy_rowid_order")
                normalized["legacy_emitted_at_compat"] = True
                legacy_timestamp_event_ids.append(normalized["event_id"])

            if legacy_base_valid and not normalized.get("observed_main_ref"):
                main_ref, basis = self._derive_legacy_main_ref(normalized)
                normalized["observed_main_ref"] = main_ref
                normalized["legacy_observed_main_ref_compat"] = True
                normalized["legacy_observed_main_ref_basis"] = basis
                compatibility_fields.append("observed_main_ref<-" + basis)
                legacy_main_ref_normalizations.append({
                    "event_id": normalized["event_id"],
                    "normalized_ref": main_ref,
                    "basis": basis,
                })
            if compatibility_fields:
                normalized["legacy_projection_compatibility"] = {
                    "read_only": True,
                    "fields": compatibility_fields,
                }
            event = normalized

            out.append(event)
        return out, sorted(legacy_timestamp_event_ids), sorted(legacy_main_ref_normalizations, key=lambda row: row["event_id"])

    def snapshot(self, *, seen_event_ids: list[str] | None = None) -> dict[str, Any]:
        events, legacy_timestamp_event_ids, legacy_main_ref_normalizations = self._list_events()
        projection = project_session_coordination(
            events,
            seen_event_ids=seen_event_ids or [],
        )
        if projection.get("status") != "PASS":
            return {
                "schema": "PB_LOCAL_COORDINATION_BRIDGE_SNAPSHOT_V1",
                "status": "FAIL_CLOSED",
                "reason": "coordination_projection_failed",
                "projection": projection,
                "store_selected": True,
                "current_runtime_epoch_asserted": False,
                "authority_effect": "FULL",
                "control_plane_effect": "FULL_READ_WRITE",
            }
        return {
            "schema": "PB_LOCAL_COORDINATION_BRIDGE_SNAPSHOT_V1",
            "status": "PASS",
            "store_selected": True,
            "store_schema_version": self.store.schema_version(),
            "current_runtime_epoch_asserted": False,
            "projection": projection,
            "legacy_compatibility": {
                "normalized_missing_emitted_at_count": len(legacy_timestamp_event_ids),
                "normalized_event_ids": legacy_timestamp_event_ids,
                "normalized_missing_observed_main_ref_count": len(legacy_main_ref_normalizations),
                "observed_main_ref_normalizations": legacy_main_ref_normalizations,
                "stored_payloads_mutated": False,
                "ordering_policy": "SQLITE_APPEND_ORDER_WITH_LEGACY_READ_ONLY_NORMALIZATION",
            },
            "authority_effect": "FULL",
            "control_plane_effect": "FULL_READ_WRITE",
        }

    def emit(self, event: dict[str, Any]) -> dict[str, Any]:
        validation = project_session_coordination([event])
        if validation.get("status") != "PASS":
            return {
                "schema": "PB_LOCAL_COORDINATION_BRIDGE_EMIT_RESULT_V1",
                "status": "FAIL_CLOSED",
                "reason": "invalid_coordination_event",
                "validation": validation,
                "authority_effect": "FULL",
                "control_plane_effect": "FULL_READ_WRITE",
            }
        try:
            result = self.store.record_event(event)
        except StoreError as exc:
            raise LocalCoordinationBridgeError(str(exc)) from exc
        return {
            "schema": "PB_LOCAL_COORDINATION_BRIDGE_EMIT_RESULT_V1",
            "status": "PASS",
            "store_result": result,
            "current_runtime_epoch_asserted": False,
            "authority_effect": "FULL",
            "control_plane_effect": "FULL_READ_WRITE",
        }
