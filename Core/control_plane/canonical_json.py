"""Canonical JSON helper mirrored from the Project Brain store layer.

The quarantine chain only needs this pure serialization function; the full
SQLite store is not part of the restored control-plane projection.
"""
import json


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
