"""R155: compose EXISTING R078 PB L0 and R026 C04 in one Root-facing consumer.

Owner-local noncanonical source integration. This does not install an MCP endpoint,
grant a PB lease or Root authority, select a native Librarian, or change a service.
A PB outage does not veto Root/C04 operations and never becomes a false zero.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import root_facing_consumer_adapter as selected_root
from root_facing_c04_candidate_consumer import (
    BASE_SOURCE_SHA256,
    CANDIDATE_METHODS,
    RootFacingC04CandidateConsumer,
)
from root_pb_l0_jsonl_binding_r077 import (
    RootFirstPBJsonlConsumer,
    source_currentness_check,
)
import root_pb_constituent_reuse_r012 as pb_donor

SCHEMA = "BG_ROOT_R155_CONVERGED_PB_C04_LOCAL_JSONL_V1"
DONOR_SHA256 = {
    "root_facing_c04_candidate_consumer.py":
        "AB8BD8BC39341A7DC63D408704FE751CD9B5271FE5DD28461B913568F3C5975A",
    "root_pb_l0_jsonl_binding_r077.py":
        "738580FE9A032AA39E23902DE776400210166F71A20F0FBC23B531797BE6AD59",
}


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise selected_root.ConsumerRefused(reason)


def pinned_donors() -> None:
    # Verify actual local source, not caller paths, metadata or an advertised tool list.
    for filename, expected in DONOR_SHA256.items():
        candidate = HERE / filename
        require(candidate.is_file() and not candidate.is_symlink(),
                "R155_DONOR_MISSING_OR_LINK:" + filename)
        observed = hashlib.sha256(candidate.read_bytes()).hexdigest().upper()
        require(observed == expected, "R155_DONOR_SOURCE_DRIFT:" + filename)
    base = Path(selected_root.__file__).resolve()
    require(
        base == (HERE / "root_facing_consumer_adapter.py").resolve()
        and hashlib.sha256(base.read_bytes()).hexdigest().upper() == BASE_SOURCE_SHA256,
        "R155_SELECTED_ROOT_BASE_MISMATCH",
    )
    # The incumbent R077 source gate already checks the PB router, Root
    # consumer, local source policy, ledger and its other exact dependencies.
    source_currentness_check()


class RootPBC04ConvergedConsumer(RootFacingC04CandidateConsumer):
    """One Root runtime instance; preserve both incumbent method sets.

    The C04 candidate's submit/execute and cold readback delegate to the SAME
    RootFirstPBJsonlConsumer. PB reads remain separately source-fenced and
    can fail closed without suppressing the Root/C04 receiver.
    """
    def __init__(self, state_dir: Path) -> None:
        pinned_donors()
        self.base = RootFirstPBJsonlConsumer(state_dir)

    def _initialize(self) -> dict[str, Any]:
        initialized = super()._initialize()
        methods = list(initialized.get("methods") or [])
        require(len(methods) == len(set(methods)),
                "R155_DUPLICATE_OR_INVALID_METHOD_SET")
        require("root_pb_constituent_read" not in methods,
                "R155_FULL_PB_DUPLICATE_METHOD")
        methods.append("root_pb_constituent_read")
        require("root_local_historical_pb_graph_custody" not in methods,
                "R065_S11_DUPLICATE_GRAPH_CUSTODY_METHOD")
        methods.append("root_local_historical_pb_graph_custody")
        for method in ("root_pb_constituent_read", "root_pb_l0_read",
                       "root_local_transport_source_provenance_read",
                       *CANDIDATE_METHODS, "root_local_status", "root_local_c04_readback"):
            require(method in methods, "R155_REQUIRED_INCUMBENT_METHOD_MISSING:" + method)
        require(initialized.get("pb_role") == "SUBORDINATE_TYPED_CONSTITUENT",
                "R155_PB_ROLE_NOT_SUBORDINATE")
        require(initialized.get("pb_effects_accepted") is False
                and initialized.get("root_native_acceptance") is False
                and initialized.get("native_registration") is False
                and initialized.get("native_acceptance") is False
                and initialized.get("authority_effect") == "NONE",
                "R155_AUTHORITY_BOUNDARY_DRIFT")
        return {
            **initialized,
            "schema": SCHEMA,
            "methods": methods,
            "status": "PASS_OWNER_LOCAL_ROOT_PB_C04_COMPOSED",
            "source_lineage": {
                "root_selected_base_sha256": BASE_SOURCE_SHA256,
                "R078_PB_L0": DONOR_SHA256["root_pb_l0_jsonl_binding_r077.py"],
                "R026_C04": DONOR_SHA256["root_facing_c04_candidate_consumer.py"],
            },
            "native_root_accepted": False,
            "native_librarian_ack": "NOT_ESTABLISHED",
            "root_is_executive_owner": True,
            "PB_governs_Root": False,
            "PB_work_or_lease_granted": False,
            "single_owner_local_consumer": True,
            "no_new_scheduler_or_store": True,
            "authority_effect": "NONE",
        }

    def handle(self, request: Mapping[str, Any]) -> dict[str, Any] | None:
        require(isinstance(request, Mapping), "R155_REQUEST_NOT_OBJECT")
        if request.get("method") == "root_pb_constituent_read":
            params = request.get("params")
            require(isinstance(params, dict) and set(params) == {"session_token"},
                    "R155_PB_FULL_READ_FIELDS_INVALID")
            self.base._auth(params)
            admission = selected_root.mission_admission()
            require(admission.get("status") == "PASS_OWNER_LOCAL_ROUTING_ONLY"
                    and admission.get("executive_owner") == "ORIGINAL_ROOT_M001",
                    "R155_ROOT_MISSION_NOT_ADMITTED")
            pinned_donors()
            try:
                observation = pb_donor.inspect_existing_pb_constituent()
            except pb_donor.ConstituentReadRefused as exc:
                raise selected_root.ConsumerRefused(
                    "R155_PB_FULL_READ_UNOBSERVED_FAIL_CLOSED") from exc
            require(observation.get("status") ==
                    "PASS_EXISTING_ROOT_MCP_NATIVE_PB_CONSTITUENT_READ_ONLY"
                    and observation.get("root_native_accepted") is False
                    and observation.get("authority_effect") == "NONE"
                    and observation.get("PB_catalog_not_Root_work_grant") is True,
                    "R155_PB_FULL_READ_NOT_QUALIFIED")
            return {
                "schema": SCHEMA,
                "status": "PASS_ROOT_FIRST_EXISTING_PB_FULL_READ",
                "PB_constituent": observation["PB_constituent"],
                "root_m001": observation["root"],
                "PB_reuse": observation["reuse"],
                "PB_work_or_lease_granted": False,
                "root_native_accepted": False,
                "authority_effect": "NONE",
            }
        # R065 S10: preserve the original Root graph and its mission admission.
        # Historical PB topology is a subordinate, non-dispatchable source facet,
        # cold-verified against S2 + the existing S3 Root Store. PB outage must
        # not fabricate zero work or suppress the Root's own read-only graph.
        if request.get("method") == "root_local_capability_graph_read":
            root_read = super().handle(request)
            require(isinstance(root_read, dict)
                    and root_read.get("root_native_acceptance") is False
                    and root_read.get("authority_effect") == "NONE"
                    and isinstance(root_read.get("graph"), dict),
                    "R065_S10_ROOT_GRAPH_NOT_ADMITTED")
            try:
                source = HERE / "root_r065_graph_custody_read.py"
                require(source.is_file() and not source.is_symlink()
                        and hashlib.sha256(source.read_bytes()).hexdigest().upper()
                        == "D80CC74F17ED14FDCA0CDDB05F7B7AD60C5C6AA43BDC195E1299CD391B888067",
                        "R065_S10_GRAPH_READER_SOURCE_DRIFT")
                import root_r065_graph_custody_read as s10_graph
                require(Path(s10_graph.__file__).resolve() == source.resolve(),
                        "R065_S10_GRAPH_READER_IMPORT_SHADOW")
                historical = s10_graph.read_historical_pb_source(root_read["graph"])
            except (ValueError, OSError, RuntimeError, ImportError) as exc:
                historical = {
                    "schema": "BG_ROOT_M001_R065_S10_SELECTED_R155_HISTORICAL_PB_GRAPH_CUSTODY_V1",
                    "status": "HISTORICAL_PB_SOURCE_UNQUALIFIED_FAIL_CLOSED",
                    "reason": type(exc).__name__+":"+str(exc)[:130],
                    "candidate_graph_exposed": False,
                    "pb_ready_work_consulted": False,
                    "root_dispatchable": False,
                    "native_root_accepted": False,
                    "authority_effect": "NONE",
                }
            return {
                **root_read,
                "historical_pb_graph_custody": historical,
                "root_graph_and_mission_unchanged": True,
                "pb_ready_work_consulted_for_root_selection": False,
                "native_root_accepted": False,
                "authority_effect": "NONE",
            }

        # R065 S11: exact scoped owner-local graph custody in the SAME
        # underlying RootFacingConsumer / RootCustodyRuntime.store.
        # This is a deliberately explicit effect, not a side effect of READ.
        if request.get("method") == "root_local_historical_pb_graph_custody":
            params = request.get("params")
            require(isinstance(params, dict) and
                    set(params) == {"session_token", "operation"},
                    "R065_S11_GRAPH_CUSTODY_FIELDS_INVALID")
            self.base._auth(params)
            operation = params["operation"]
            require(operation in {"record", "readback", "readback_offline"},
                    "R065_S11_GRAPH_CUSTODY_OPERATION_UNQUALIFIED")
            mission = selected_root.mission_admission()
            require(mission.get("status") == "PASS_OWNER_LOCAL_ROUTING_ONLY"
                    and mission.get("executive_owner") == "ORIGINAL_ROOT_M001"
                    and mission.get("native_acceptance") is False,
                    "R065_S11_ROOT_MISSION_NOT_QUALIFIED")
            # S12 donor-independent alternate read of already recorded
            # historical PB data from THIS SAME EXISTING Root Store.
            # It must not trigger the S10 historical source-loader, S11 record,
            # a new scheduler, or a PB service call. No native authority.
            if operation == "readback_offline":
                source_s12 = HERE / "root_r065_s12_donor_offline_readback.py"
                require(source_s12.is_file() and not source_s12.is_symlink()
                        and hashlib.sha256(source_s12.read_bytes()).hexdigest().upper()
                        == "91CC73238A400DC829D8317B64E7C513F38E3743A31E9AEBE58FCC130061B097",
                        "R065_S12_OFFLINE_READER_SOURCE_DRIFT")
                import root_r065_s12_donor_offline_readback as s12_reader
                require(Path(s12_reader.__file__).resolve() == source_s12.resolve(),
                        "R065_S12_READER_IMPORT_SHADOW")
                try:
                    offline = s12_reader.recover(self)
                except (ValueError, OSError, RuntimeError) as exc:
                    raise selected_root.ConsumerRefused(
                        "R065_S12_SAME_STORE_OFFLINE_COLD_REFUSED:"
                        + type(exc).__name__ + ":" + str(exc)[:115]
                    ) from exc
                return {
                    "schema": "BG_ROOT_M001_R065_S12_SELECTED_R155_PB_DONOR_OFFLINE_V1",
                    "status": "PASS_OWNER_LOCAL_EXISTING_ROOT_STORE_PB_DONOR_OFFLINE_READ",
                    "consumer_id": selected_root.CONSUMER_ID,
                    "custody": offline,
                    "source_graph_read_only": True,
                    "root_dispatchable": False,
                    "pb_ready_work_consulted": False,
                    "no_new_scheduler_or_store": True,
                    "root_native_acceptance": False,
                    "authority_effect": "NONE",
                }
            source = HERE / "root_r065_s11_graph_custody.py"
            require(source.is_file() and not source.is_symlink()
                    and hashlib.sha256(source.read_bytes()).hexdigest().upper()
                    == "4A5367397C1568C6AF60B02843E0721A41D39039AA3587539732DA753CE6BD9C",
                    "R065_S11_CUSTODY_HELPER_SOURCE_DRIFT")
            import root_r065_s11_graph_custody as s11
            require(Path(s11.__file__).resolve() == source.resolve(),
                    "R065_S11_CUSTODY_MODULE_IMPORT_SHADOW")
            # Reuse the S10 Root-first graph path, its source pin and
            # historical PB subfacet; do not trust caller-provided graph data.
            graph_read = self.handle({
                "method": "root_local_capability_graph_read",
                "params": {"session_token": params["session_token"]},
            })
            require(isinstance(graph_read, dict)
                    and graph_read.get("root_native_acceptance") is False
                    and graph_read.get("authority_effect") == "NONE"
                    and graph_read.get("historical_pb_graph_custody", {}).get(
                        "status"
                    ) == "PASS_ROOT_FIRST_HISTORICAL_PB_GRAPH_SOURCE_AND_STORE_COLD",
                    "R065_S11_SOURCE_BOUND_HISTORICAL_GRAPH_NOT_ADMITTED")
            try:
                custody = s11.handle(self, graph_read["graph"], operation)
            except (ValueError, OSError, RuntimeError) as exc:
                raise selected_root.ConsumerRefused(
                    "R065_S11_EXISTING_ROOT_STORE_CUSTODY_REFUSED:"
                    + type(exc).__name__ + ":" + str(exc)[:120]
                ) from exc
            return {
                "schema": "BG_ROOT_M001_R065_S11_EXPLICIT_GRAPH_CUSTODY_R155_V1",
                "status": "PASS_OWNER_LOCAL_EXISTING_ROOT_CONSUMER_GRAPH_CUSTODY",
                "consumer_id": selected_root.CONSUMER_ID,
                "Root_runtime_store_kind": "EXISTING_ROOT_CUSTODY_RUNTIME_DISPOSABLE",
                "custody": custody,
                "source_graph_read_only": True,
                "pb_priority_controls_root": False,
                "no_new_scheduler_or_store": True,
                "root_native_acceptance": False,
                "authority_effect": "NONE",
            }

        # Reuse unchanged R026 C04 and R077 PB dispatch and effect checks.
        return super().handle(request)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        consumer = RootPBC04ConvergedConsumer(args.state)
        for line in sys.stdin:
            if not line.strip():
                continue
            rid = None
            try:
                request = json.loads(line)
                if isinstance(request, dict):
                    rid = request.get("id")
                result = consumer.handle(request)
                if result is not None:
                    print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result},
                                     sort_keys=True), flush=True)
            except Exception as exc:
                print(json.dumps({
                    "jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32001,
                              "message": type(exc).__name__ + ":" + str(exc)[:200]},
                    "authority_effect": "NONE",
                    "root_native_accepted": False,
                }, sort_keys=True), flush=True)
        return 0
    except Exception as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)[:240],
                          "authority_effect": "NONE",
                          "root_native_accepted": False}, sort_keys=True), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
