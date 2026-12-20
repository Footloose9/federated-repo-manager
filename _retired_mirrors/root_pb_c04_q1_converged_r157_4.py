"""R157: one existing RootLocalRuntime instance for Root + PB + C04 + Q1.

Only composes the already accepted owner-local R077, R026, R156 and Q1
donor methods. No second Store, supervisor, scheduler, issuer or MCP server.
Native Root, PB write and Librarian effect permissions remain unestablished.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Mapping

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from root_fabrica_source_baton_r006 import (
    FabricaComposedRootFacingConsumer,
    source_currentness_check as fabrica_source_currentness,
)
from root_pb_l0_jsonl_binding_r077 import RootFirstPBJsonlConsumer
from root_pb_c04_converged_jsonl_r155 import (
    RootPBC04ConvergedConsumer,
    pinned_donors,
    require,
)

SCHEMA = "BG_ROOT_R157_EXISTING_PB_C04_Q1_LOCAL_CONSUMER_V1"
Q1_METHODS = (
    "root_local_exchange_classify",
    "root_local_objective_submit_reviewed",
    "root_local_baton_prepare_typed",
)


class RootPBQ1ExistingBase(RootFirstPBJsonlConsumer, FabricaComposedRootFacingConsumer):
    """Cooperative MRO reuses the SAME RootFacingConsumer and runtime.

    R077 delegates non-PB methods through super(), which now selects the
    pre-existing Q1 Fabrica overlay before the incumbent RootFacingConsumer.
    Neither donor implements a separate Store or creates a new service.
    """


class RootPBC04Q1ConvergedConsumer(RootPBC04ConvergedConsumer):
    def __init__(self, state_dir: Path) -> None:
        pinned_donors()
        fabrica_source_currentness()
        self.base = RootPBQ1ExistingBase(state_dir)

    def _initialize(self) -> dict[str, Any]:
        initialized = super()._initialize()
        methods = initialized.get("methods") or []
        require(isinstance(methods, list) and len(methods) == len(set(methods)),
                "R157_SINGLE_ROOT_METHOD_SURFACE_NOT_QUALIFIED")
        for method in (
            *Q1_METHODS,
            "root_pb_l0_read",
            "root_pb_constituent_read",
            "root_local_c04_candidate_execute",
            "root_local_c04_intake",
            "root_local_readback",
            "root_local_select_execute",
        ):
            require(method in methods, "R157_MISSING_EXISTING_METHOD:" + method)
        require(initialized.get("root_native_acceptance") is False
                and initialized.get("native_acceptance") is False
                and initialized.get("authority_effect") == "NONE"
                and initialized.get("pb_role") == "SUBORDINATE_TYPED_CONSTITUENT",
                "R157_NATIVE_OR_PB_AUTHORITY_OVERCLAIM")
        return {
            **initialized,
            "schema": SCHEMA,
            "status": "PASS_ONE_ROOT_PB_C04_Q1_OWNER_LOCAL_CONSUMER",
            "single_root_runtime": True,
            "reused_Q1_fabrica_additive_consumer": True,
            "reused_R077_PB_router": True,
            "reused_R026_C04_receiver": True,
            "reused_R156_RootCustodyRuntime": True,
            "Q1_effects_are_separate_from_C04_receipts": True,
            "pb_priority_controls_root": False,
            "pb_effects_accepted": False,
            "root_native_acceptance": False,
            "native_librarian_ack": "NOT_ESTABLISHED",
            "authority_effect": "NONE",
        }

    def handle(self, request: Mapping[str, Any]) -> dict[str, Any] | None:
        require(isinstance(request, Mapping), "R157_REQUEST_NOT_OBJECT")
        # R155 routes PB full reads, R026 routes C04 and the R077/Q1 cooperative
        # base routes all other existing methods. No new effect handler here.
        return super().handle(request)


def main() -> int:
    parser = argparse.ArgumentParser(description="Owner-local Root/PB/C04/Q1 JSONL")
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        client = RootPBC04Q1ConvergedConsumer(args.state)
        for raw in sys.stdin:
            if not raw.strip():
                continue
            request_id = None
            try:
                request = json.loads(raw)
                if isinstance(request, dict):
                    request_id = request.get("id")
                result = client.handle(request)
                if result is not None:
                    print(json.dumps({"jsonrpc": "2.0", "id": request_id,
                                      "result": result}, sort_keys=True), flush=True)
            except Exception as exc:
                print(json.dumps({
                    "jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32001, "message":
                              type(exc).__name__ + ":" + str(exc)[:200]},
                    "authority_effect": "NONE", "root_native_accepted": False,
                }, sort_keys=True), flush=True)
        return 0
    except Exception as exc:
        print(json.dumps({
            "status": "REFUSED", "reason": type(exc).__name__ + ":" + str(exc)[:200],
            "authority_effect": "NONE", "root_native_accepted": False,
        }, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
