"""Deception-first ingress — the cloak (R296): everything un-admitted meets the maze.

The estate's rule for an ingress edge: a request is **allowed** only when it carries a live,
in-scope admission credential issued through the estate (``issue`` stores only the token's
sha256; the raw value is shown once at issue time and never logged).  Every other request —
no credential, unknown token, expired, revoked, wrong scope — is **deceived**: the cloak
proxy forwards it to the Trapman maze instead of refusing it, so the ingress never tells an
uninvited visitor that a real service exists there.

This module is the deterministic adjudicator and the ledgers behind that edge:

* ``engine_state/ingress_admission.json`` — admissions (sha256 of token, scope, expiry,
  revoked flag).  Deterministic rules, no clock surprises: expired/revoked always deceive.
* ``engine_state/cloak_ledger.jsonl`` — append-only decision log
  (decision, reason, admission_id, token_fp, ingress, method, host, path without query).
  No credential, no header value and no query string is ever written here.
* ``selftest`` runs the full decision matrix in-process over a temporary state dir and writes
  ``engine_state/cloak_selftest.json`` so the godmode criterion can attest it.

The runnable edge proxy lives in ``Scripts/deception_cloak.py``.  This module never opens a
socket and never talks to the Pi.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import secrets
import time
from pathlib import Path

ENGINE = "DECEPTION_CLOAK_R001"
SCHEMA = "fu_ingress_cloak_v1"
ADM_NAME = "ingress_admission.json"
LEDGER_NAME = "cloak_ledger.jsonl"
SELFTEST_NAME = "cloak_selftest.json"
REPO = Path(__file__).resolve().parents[2]

CRED_HEADERS = ("x-fu-admission",)
DECISIONS = ("allow", "deceive")
REASONS = ("admission_valid", "no_credential", "unknown_token", "revoked", "expired",
           "scope_mismatch", "store_invalid")


def _state(base=None) -> Path:
    return (Path(base) if base else REPO) / "engine_state"


def _utc(epoch=None) -> str:
    e = time.time() if epoch is None else epoch
    return datetime.datetime.fromtimestamp(e, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_epoch(s) -> float | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.datetime.strptime(s.replace("Z", "+00:00"), "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except ValueError:
        try:
            return datetime.datetime.fromisoformat(s).timestamp()
        except ValueError:
            return None


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _read_json(path: Path, attempts: int = 4, delay: float = 0.05):
    last = None
    for i in range(attempts):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            last = exc
            time.sleep(delay * (i + 1))
    raise last


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    for i in range(10):
        try:
            tmp.replace(path)
            return
        except OSError:
            time.sleep(0.05 * (i + 1))
    tmp.replace(path)


def _empty_store() -> dict:
    return {"engine": ENGINE, "schema": "fu_ingress_admission_v1", "updated_utc": _utc(), "admissions": []}


def load_admissions(base=None) -> dict:
    p = _state(base) / ADM_NAME
    if not p.is_file():
        return _empty_store()
    try:
        d = _read_json(p)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("admissions"), list):
        return None
    return d


def _valid_store(d) -> bool:
    if not isinstance(d, dict) or d.get("schema") != "fu_ingress_admission_v1":
        return False
    if not isinstance(d.get("admissions"), list):
        return False
    for a in d["admissions"]:
        if not isinstance(a, dict):
            return False
        for k in ("id", "token_sha256"):
            if not isinstance(a.get(k), str) or not a.get(k):
                return False
    return True


def _save_admissions(base, d: dict) -> None:
    d["updated_utc"] = _utc()
    _write_atomic(_state(base) / ADM_NAME, json.dumps(d, indent=1, ensure_ascii=False))


def issue(base=None, label: str = "owner", scope: str = "ingress:local", ttl_s: int = 86400,
          approved_by: str = "owner_cli_issue") -> dict:
    """Mint an admission (token shown once in the return value; only its sha256 is stored)."""
    if not isinstance(label, str) or not label.strip():
        raise ValueError("label is required")
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError("scope is required")
    if not isinstance(ttl_s, (int, float)) or ttl_s <= 0:
        raise ValueError("ttl_s must be positive")
    st = load_admissions(base)
    if st is None:
        raise ValueError("admission store is unreadable; refusing to overwrite")
    if not _valid_store(st):
        st = _empty_store()
    token = secrets.token_urlsafe(24)
    sha = _sha(token)
    now = time.time()
    aid = "adm-" + sha[:12]
    while any(a.get("id") == aid for a in st["admissions"]):
        aid = "adm-" + secrets.token_hex(6)
    row = {"id": aid, "label": label.strip(), "scope": scope.strip(), "token_sha256": sha,
           "token_fp": sha[:12], "created_utc": _utc(now), "created_epoch": now,
           "expires_utc": _utc(now + ttl_s), "expires_epoch": now + ttl_s,
           "revoked": False, "revoked_utc": None, "approved_by": approved_by}
    st["admissions"].append(row)
    _save_admissions(base, st)
    out = dict(row)
    out.pop("token_sha256", None)
    out["token"] = token  # shown once; never written to disk or the ledger
    return out


def revoke(base=None, admission_id: str = "") -> dict:
    st = load_admissions(base)
    if st is None or not _valid_store(st):
        raise ValueError("admission store is unreadable")
    for a in st["admissions"]:
        if a.get("id") == admission_id:
            if a.get("revoked"):
                return {"ok": True, "id": admission_id, "already_revoked": True}
            a["revoked"] = True
            a["revoked_utc"] = _utc()
            _save_admissions(base, st)
            return {"ok": True, "id": admission_id, "revoked": True}
    raise KeyError(f"unknown admission {admission_id!r}")


def _extract_token(headers) -> str | None:
    """Read the admission token from a header mapping (case-insensitive)."""
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    for name in CRED_HEADERS:
        v = h.get(name)
        if isinstance(v, str) and v.strip():
            return v.strip()
    auth = h.get("authorization")
    if isinstance(auth, str) and auth.lower().startswith("bearer "):
        v = auth[7:].strip()
        if v:
            return v
    return None


def adjudicate(base=None, headers=None, ingress: str = "ingress:local", now: float | None = None) -> dict:
    """Deterministic decision: allow only a live, in-scope admission; deceive everything else.

    Returns {decision, reason, admission_id, token_fp}.  Never echoes the token.
    """
    now = time.time() if now is None else float(now)
    token = _extract_token(headers)
    if token is None:
        return {"decision": "deceive", "reason": "no_credential", "admission_id": None, "token_fp": None}
    fp = _sha(token)[:12]
    st = load_admissions(base)
    if st is None or not _valid_store(st):
        return {"decision": "deceive", "reason": "store_invalid", "admission_id": None, "token_fp": fp}
    want = _sha(token)
    for a in st["admissions"]:
        if a.get("token_sha256") != want:
            continue
        if a.get("revoked"):
            return {"decision": "deceive", "reason": "revoked", "admission_id": a.get("id"), "token_fp": fp}
        exp = a.get("expires_epoch")
        if not isinstance(exp, (int, float)):
            exp = _iso_epoch(a.get("expires_utc"))
        if exp is not None and now >= exp:
            return {"decision": "deceive", "reason": "expired", "admission_id": a.get("id"), "token_fp": fp}
        sc = str(a.get("scope") or "")
        if sc not in ("*", ingress):
            return {"decision": "deceive", "reason": "scope_mismatch", "admission_id": a.get("id"), "token_fp": fp}
        return {"decision": "allow", "reason": "admission_valid", "admission_id": a.get("id"), "token_fp": fp}
    return {"decision": "deceive", "reason": "unknown_token", "admission_id": None, "token_fp": fp}


def record(base=None, decision: dict | None = None, *, ingress: str = "ingress:local",
           method: str = "GET", host: str = "", path: str = "", client: str = "") -> dict:
    """Append one decision to the cloak ledger (no credential, no header, no query string)."""
    d = decision if isinstance(decision, dict) else {}
    if d.get("decision") not in DECISIONS or d.get("reason") not in REASONS:
        raise ValueError("invalid decision object")
    if d["decision"] == "allow" and d["reason"] != "admission_valid":
        raise ValueError("an allow needs reason admission_valid")
    if d["decision"] == "deceive" and d["reason"] == "admission_valid":
        raise ValueError("an admission_valid must be an allow")
    safe_path = str(path or "").split("?", 1)[0][:300]
    row = {"ts_utc": _utc(), "engine": ENGINE, "decision": d["decision"], "reason": d["reason"],
           "admission_id": d.get("admission_id"), "token_fp": d.get("token_fp"),
           "ingress": str(ingress)[:80], "method": str(method)[:10], "host": str(host)[:120],
           "path": safe_path, "client": str(client)[:60],
           "authority_effect": "NONE"}
    p = _state(base) / LEDGER_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return row


def ledger_rows(base=None) -> list:
    p = _state(base) / LEDGER_NAME
    if not p.is_file():
        return []
    rows = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError as exc:
            raise ValueError(f"{LEDGER_NAME} line {i} is not JSON: {exc}") from exc
    return rows


def selftest(base=None) -> dict:
    """Run the decision matrix in-process over a temp state dir; write cloak_selftest.json."""
    import tempfile
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        es = root / "engine_state"
        es.mkdir()

        def add(name, ok, detail=""):
            checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:120]})

        # issue: token shown once, only sha stored
        adm = issue(root, label="selftest", scope="ingress:selftest", ttl_s=3600)
        token = adm["token"]
        raw = (es / ADM_NAME).read_text(encoding="utf-8")
        add("issue_shows_token", bool(token) and len(token) >= 24, len(token))
        add("store_keeps_hash_only", token not in raw and adm["token_fp"] in raw)
        add("admissions_valid", _valid_store(load_admissions(root)))

        d1 = adjudicate(root, {}, ingress="ingress:selftest")
        add("no_credential_deceives", d1["decision"] == "deceive" and d1["reason"] == "no_credential")
        d2 = adjudicate(root, {"authorization": "Bearer not-a-real-token"}, ingress="ingress:selftest")
        add("unknown_token_deceives", d2["decision"] == "deceive" and d2["reason"] == "unknown_token")
        d3 = adjudicate(root, {"X-FU-Admission": token}, ingress="ingress:selftest")
        add("valid_admission_allows", d3["decision"] == "allow" and d3["admission_id"] == adm["id"]
            and d3["token_fp"] == adm["token_fp"])
        d4 = adjudicate(root, {"Authorization": "Bearer " + token}, ingress="ingress:other")
        add("scope_mismatch_deceives", d4["decision"] == "deceive" and d4["reason"] == "scope_mismatch")
        d5 = adjudicate(root, {"X-FU-Admission": token}, ingress="ingress:selftest", now=time.time() + 7200)
        add("expired_deceives", d5["decision"] == "deceive" and d5["reason"] == "expired")
        revoke(root, adm["id"])
        d6 = adjudicate(root, {"X-FU-Admission": token}, ingress="ingress:selftest")
        add("revoked_deceives", d6["decision"] == "deceive" and d6["reason"] == "revoked")
        row = record(root, d3, ingress="ingress:selftest", method="GET", host="example.test",
                     path="/x?secret=1", client="127.0.0.1")
        add("ledger_no_query_no_token", "secret" not in json.dumps(row) and token not in json.dumps(row))
        bad = False
        try:
            record(root, {"decision": "allow", "reason": "made_up"})
        except ValueError:
            bad = True
        add("invalid_decision_rejected", bad)
        add("empty_store_deceives", adjudicate(root, {"X-FU-Admission": "zzz"})["decision"] == "deceive")

    passed = sum(1 for c in checks if c["ok"])
    body = {"engine": ENGINE, "schema": SCHEMA, "kind": "cloak_selftest", "checks": len(checks),
            "passed": passed, "ok": passed == len(checks), "detail": checks}
    body["digest"] = hashlib.sha256(json.dumps(checks, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    body["generated_utc"] = _utc()
    _write_atomic(_state(base) / SELFTEST_NAME, json.dumps(body, indent=1, ensure_ascii=False))
    return body


def status(base=None) -> dict:
    """Read-only state of the cloak: admission store, ledger counts, last selftest."""
    es = _state(base)
    st = load_admissions(base)
    store_valid = st is not None and _valid_store(st)
    now = time.time()
    active = expired = revoked = 0
    if store_valid:
        for a in st["admissions"]:
            if a.get("revoked"):
                revoked += 1
                continue
            exp = a.get("expires_epoch")
            if not isinstance(exp, (int, float)):
                exp = _iso_epoch(a.get("expires_utc"))
            if exp is not None and now >= exp:
                expired += 1
            else:
                active += 1
    ledger_ok = True
    rows = []
    try:
        rows = ledger_rows(base)
    except (OSError, ValueError):
        ledger_ok = False
    dec = sum(1 for r in rows if r.get("decision") == "deceive")
    alw = sum(1 for r in rows if r.get("decision") == "allow")
    st_doc = None
    sp = es / SELFTEST_NAME
    if sp.is_file():
        try:
            st_doc = _read_json(sp)
        except (OSError, ValueError):
            st_doc = None
    sel_ok = bool(isinstance(st_doc, dict) and st_doc.get("ok") and st_doc.get("checks") == len(st_doc.get("detail", [])))
    return {
        "engine": ENGINE, "schema": SCHEMA,
        "present": bool((es / ADM_NAME).is_file() or (es / LEDGER_NAME).is_file() or sp.is_file()),
        "ok": bool(store_valid and ledger_ok and sel_ok),
        "store_valid": store_valid,
        "store_present": bool((es / ADM_NAME).is_file()),
        "admissions": {"active": active, "expired": expired, "revoked": revoked,
                       "total": len(st.get("admissions", [])) if store_valid else 0},
        "ledger": {"present": (es / LEDGER_NAME).is_file(), "rows": len(rows), "deceive": dec,
                   "allow": alw, "ok": ledger_ok},
        "selftest": {"present": bool(st_doc), "ok": sel_ok,
                     "checks": (st_doc or {}).get("checks"), "passed": (st_doc or {}).get("passed"),
                     "digest": (st_doc or {}).get("digest"), "generated_utc": (st_doc or {}).get("generated_utc")},
        "default_decision": "deceive",
    }
