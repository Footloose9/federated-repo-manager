"""Run a matched-input, read-only target-vs-legacy behavioral shadow."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from greenfield_root import DisposableStore, GreenfieldRoot, TestIssuer
from target_behavioral_shadow import compare_target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--observation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    observation = json.loads(args.observation.read_text(encoding="utf-8"))
    request = {
        "schema": "BG_TARGET_MATCHED_INPUT_V1",
        "domain": "BLUEPRINT_GENESIS",
        "intent": "select the next safe noncolliding work",
        "effect": "NONE",
        "privacy_class": "OWNER_LOCAL",
    }
    with __import__("tempfile").TemporaryDirectory(prefix="target-p5-live-") as temp:
        store = DisposableStore(Path(temp) / "TARGET_DISPOSABLE_P5_LIVE.sqlite")
        target = GreenfieldRoot(store, issuer=TestIssuer())
        result = compare_target(target, observation, request)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
