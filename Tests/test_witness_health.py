"""Missed-round and stale-head alerting for the refresh service."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine_state import witness_health


def _r(ts, seqs, absent=()):
    return {"round_id": ts, "ts": ts, "summary": {
        "ok": True, "approved": True, "absent": list(absent),
        "heads": {v: {"seq": s, "digest": "a" * 64} for v, s in seqs.items()}}}


def test_missed_round_and_stale_head_alerts():
    rounds = [_r(1000, {"phone": 8, "laptop": 1}),
              _r(1000 + 5000, {"phone": 8, "laptop": 2})]
    alerts = witness_health.evaluate(rounds, now=1000 + 5000,
                                     interval_s=900,
                                     registered=("phone", "laptop"))
    codes = {a["code"] for a in alerts}
    assert "missed_round" in codes
    assert "stale_head" in codes
    stale = [a for a in alerts if a["code"] == "stale_head"]
    assert stale[0]["vertex"] == "phone"


def test_absent_vertex_and_stale_round_alert():
    rounds = [_r(1000, {"laptop": 1}, absent=[{"vertex": "phone", "reason": "x"}])]
    alerts = witness_health.evaluate(rounds, now=1000 + 10 * 900,
                                     interval_s=900, registered=("laptop", "phone"))
    codes = {a["code"] for a in alerts}
    assert "stale_round" in codes and "absent_vertex" in codes


def test_fresh_round_has_no_alerts():
    rounds = [_r(1000, {"laptop": 1, "phone": 2}),
              _r(1900, {"laptop": 3, "phone": 4})]
    asserts = witness_health.evaluate(rounds, now=1900, interval_s=900,
                                      registered=("laptop", "phone"))
    assert asserts == []
