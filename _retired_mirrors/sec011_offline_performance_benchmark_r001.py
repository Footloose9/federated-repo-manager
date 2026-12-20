"""Bounded offline signed-delta performance/resource measurement.

This is a disposable local benchmark for the existing noncanonical POC.  It
does not open sockets, use a provider, mutate Root/PB state, or represent
physical USB/BLE/Reticulum performance.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

# Make the dependency explicit for a cold ``python -I absolute_path.py``
# invocation; do not rely on ambient working-directory import behavior.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from root_mesh_signed_delta_poc_r001 import (
    OfflineDeltaReceiver,
    build_envelope,
    make_identity,
    verify_envelope,
)


SCHEMA = "BG_ROOT_SOVEREIGN_MESH_OFFLINE_PERFORMANCE_BENCHMARK_R001"


def _percentile(values: list[float], percentile: float) -> float:
    if len(values) == 1:
        return values[0]
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def run(*, count: int = 128, payload_size: int = 256) -> dict:
    if count < 1 or count > 512:
        raise ValueError("count outside bounded benchmark range")
    if payload_size < 1 or payload_size > 4096:
        raise ValueError("payload_size outside bounded benchmark range")

    sender_key, sender = make_identity()
    _, receiver = make_identity()
    now = 1_700_000_000
    predecessor = "genesis:" + receiver
    envelopes = []
    payload = {"kind": "BENCHMARK_RESULT_HASH", "value": "x" * payload_size, "authority_effect": "NONE"}
    for index in range(count):
        envelope = build_envelope(
            sender_key,
            origin_peer=sender,
            destination_peer=receiver,
            predecessor_head=predecessor,
            delta={**payload, "sequence": index},
            created_at=now + index,
            expires_at=now + count + 300,
            envelope_nonce=f"benchmark-{index}",
        )
        envelopes.append(envelope)
        predecessor = envelope["envelope_id"]

    verify_times_ms: list[float] = []
    apply_times_ms: list[float] = []
    tracemalloc.start()
    with __import__("tempfile").TemporaryDirectory() as temp:
        state_path = Path(temp) / "receiver.json"
        receiver_state = OfflineDeltaReceiver(state_path, receiver)
        for index, envelope in enumerate(envelopes):
            start = time.perf_counter()
            valid, reason = verify_envelope(envelope, expected_destination=receiver, now=now + index)
            verify_times_ms.append((time.perf_counter() - start) * 1000)
            if not valid or reason != "VALID":
                raise AssertionError(f"verification failed at {index}: {reason}")
            start = time.perf_counter()
            result = receiver_state.deliver(envelope, now=now + index)
            apply_times_ms.append((time.perf_counter() - start) * 1000)
            if result.get("status") != "APPLIED_NONCANONICAL_TEST_STATE":
                raise AssertionError(f"apply failed at {index}: {result}")
        current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "schema": SCHEMA,
        "status": "PASS",
        "sample_count": count,
        "payload_size_bytes": payload_size,
        "verified_count": count,
        "applied_count": count,
        "verification_mean_ms": round(statistics.mean(verify_times_ms), 6),
        "verification_p95_ms": round(_percentile(verify_times_ms, 0.95), 6),
        "apply_mean_ms": round(statistics.mean(apply_times_ms), 6),
        "apply_p95_ms": round(_percentile(apply_times_ms, 0.95), 6),
        "tracemalloc_current_bytes": current,
        "tracemalloc_peak_bytes": peak,
        "network_used": False,
        "authority_effect": "NONE",
        "protected_store_mutation": False,
        "physical_transport_claim": "NONE",
        "scope": "NONCANONICAL_OFFLINE_SOFTWARE_ONLY_SIGNED_DELTA_POC",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
