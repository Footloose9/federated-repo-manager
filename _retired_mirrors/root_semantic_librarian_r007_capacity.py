"""Original Root M001 isolated semantic Librarian read-model candidate.

Reuses exact PB R005 semantic navigation code with independently pinned bytes.
No Root/PB protected state, registry, scheduler, or authority mutation.
"""
from __future__ import annotations
from collections.abc import Mapping
from hashlib import sha256
from importlib import util
from pathlib import Path
import copy
import json
import re

SCHEMA = "BG_ORIGINAL_ROOT_SEMANTIC_LIBRARIAN_CANDIDATE_R001"
INPUT_SCHEMA = "BG_ROOT_SEMANTIC_SOURCE_INPUT_R001"
ROOT_ID = "BI:1:ROOT_BRAIN:7Y45A3BOGRATXVFZ7ZJZM2BCFX44NIU3L7FUIRNVU3T4UR52HTTQ"
DONOR_SHA256 = "CF5EF9F22187A5C4D228DCD23EB994D5BAB42AB42A96C7E0A7D97F9998C627A1"
DONOR_COMMIT = "26635e818cd184a7cbf9514dcd808dd45e9bca5f"
DONOR = Path(__file__).resolve().with_name("pb_r005_semantic_navigation_r007_capacity.py")
HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
MAIN = re.compile(r"^main@[0-9a-f]{40}$")
SCOPE = re.compile(r"^[A-Z][A-Z0-9:_-]{1,127}$")
NO_EFFECT = {"authority_effect": "NONE", "authority_granted": False,
             "control_plane_effect": "ANALYSIS_ONLY", "mutation_performed": False,
             "root_native_accepted": False, "protected_state_mutated": False}
SOURCE_KEYS = {"schema", "root_id", "scope", "source_ref", "source_main_ref",
               "source_binding", "concepts", "relations", "object_bindings", "classifications"}

def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")

def source_digest(record):
    return sha256(_canon(record)).hexdigest().upper()

def _fail(code):
    return {"schema": SCHEMA, "status": "FAIL_CLOSED",
            "reason": code, **NO_EFFECT}

def _donor():
    if not DONOR.is_file() or DONOR.is_symlink():
        raise ValueError("DONOR_NOT_REGULAR_FILE")
    raw = DONOR.read_bytes()
    if sha256(raw).hexdigest().upper() != DONOR_SHA256:
        raise ValueError("DONOR_SOURCE_PIN_DRIFT")
    spec = util.spec_from_file_location("root_scoped_pb_r005_donor", DONOR)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _source_check(record, root_id, scope, expected_sha):
    if not isinstance(record, Mapping) or set(record) != SOURCE_KEYS:
        return "INPUT_SCHEMA_OR_FIELDS_INVALID"
    if record["schema"] != INPUT_SCHEMA or root_id != ROOT_ID or record["root_id"] != ROOT_ID:
        return "ROOT_IDENTITY_OR_INPUT_SCHEMA_INVALID"
    if not isinstance(scope, str) or not SCOPE.fullmatch(scope) or record["scope"] != scope:
        return "OWNER_SCOPE_MISMATCH"
    if not isinstance(record["source_ref"], str) or not record["source_ref"].strip():
        return "SOURCE_REF_REQUIRED"
    if not isinstance(record["source_main_ref"], str) or not MAIN.fullmatch(record["source_main_ref"]):
        return "SOURCE_REF_FORMAT_INVALID"
    if not isinstance(expected_sha, str) or not HEX64.fullmatch(expected_sha):
        return "EXPECTED_SOURCE_SHA_REQUIRED"
    try:
        if source_digest(record) != expected_sha.upper():
            return "SOURCE_BYTES_CAS_DRIFT"
    except (TypeError, ValueError, OverflowError):
        return "SOURCE_NON_JSON_OR_NONFINITE"
    for field in ("concepts", "relations", "object_bindings", "classifications"):
        rows = record[field]
        if not isinstance(rows, list):
            return "COLLECTION_TYPE_INVALID"
        for item in rows:
            if not isinstance(item, dict):
                return "ROW_TYPE_INVALID"
            boundaries = item.get("boundary_refs")
            # No ambient tenant/scope inheritance. Shared records require a
            # separately qualified cross-scope projection, not this adapter.
            if boundaries != [scope]:
                return "BOUNDARY_SCOPE_NOT_EXACT"
    binding = record["source_binding"]
    if not isinstance(binding, dict) or binding.get("canonical_main_ref") != record["source_main_ref"]:
        return "SOURCE_BINDING_INVALID"
    if not isinstance(binding.get("evidence_refs"), list) or not binding["evidence_refs"]:
        return "SOURCE_EVIDENCE_REQUIRED"
    if any(not isinstance(v, str) or not v.strip() for v in binding["evidence_refs"]):
        return "SOURCE_EVIDENCE_INVALID"
    # A locally current source timestamp is never cryptographic Root CURRENT.
    return None

def compile_candidate(record, *, root_id, owner_scope, expected_source_sha256):
    """Compile a tenant/scoped, integrity-checked read model. Never adopt."""
    error = _source_check(record, root_id, owner_scope, expected_source_sha256)
    if error:
        return _fail(error)
    try:
        donor = _donor()
        semantic = donor.project_semantic_navigation(
            canonical_main_ref=record["source_main_ref"],
            concepts=record["concepts"], relations=record["relations"],
            object_bindings=record["object_bindings"],
            classifications=record["classifications"],
            source_binding=record["source_binding"])
        if semantic.get("status") != "PASS" or not donor.verify_semantic_index(semantic):
            return _fail("DONOR_SEMANTIC_CONTRACT_REJECTED")
        # Preserve original maintenance findings and ambiguous terms. Nothing
        # auto-rewrites, promotes an alias, or invents an owner's numeric scheme.
        terms = {}
        for c in semantic["concepts"]:
            terms.setdefault(c["preferred_term"].casefold(), []).append(c["concept_id"])
        semantic_data = copy.deepcopy(semantic)
        basis = {"root_id": ROOT_ID, "owner_scope": owner_scope,
                 "source_ref": record["source_ref"],
                 "source_main_ref": record["source_main_ref"],
                 "source_sha256": source_digest(record),
                 "donor_sha256": DONOR_SHA256,
                 "semantic_index": semantic_data,
                 "term_index": {k: sorted(v) for k, v in sorted(terms.items())}}
        result = {"schema": SCHEMA, "status": "PASS_OWNER_LOCAL_DERIVED_READMODEL",
                  "index_ref": "ROOT_LIBRARIAN_CANDIDATE:" + sha256(_canon(basis)).hexdigest(),
                  **basis, "native_librarian_ack": "NOT_ESTABLISHED",
                  "source_cryptographic_currentness": "UNQUALIFIED",
                  "owner_codebook_adopted": False,
                  "auto_classification_or_rewrite_allowed": False,
                  **NO_EFFECT}
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return _fail("INTEGRITY_OR_RUNTIME_FAILURE:" + type(exc).__name__)

def verify_candidate(index):
    if not isinstance(index, dict) or index.get("schema") != SCHEMA or index.get("status") != "PASS_OWNER_LOCAL_DERIVED_READMODEL":
        return False
    if any(index.get(k) != v for k, v in NO_EFFECT.items()):
        return False
    if index.get("root_id") != ROOT_ID or index.get("donor_sha256") != DONOR_SHA256:
        return False
    if index.get("native_librarian_ack") != "NOT_ESTABLISHED" or index.get("owner_codebook_adopted") is not False:
        return False
    try:
        donor = _donor()
        if not donor.verify_semantic_index(index["semantic_index"]):
            return False
        basis = {k: index[k] for k in ("root_id", "owner_scope", "source_ref", "source_main_ref",
                                     "source_sha256", "donor_sha256", "semantic_index", "term_index")}
        return index["index_ref"] == "ROOT_LIBRARIAN_CANDIDATE:" + sha256(_canon(basis)).hexdigest()
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return False

def lookup_candidate(index, *, owner_scope, term=None, classification=None, object_ref=None):
    """Exact single-key lookup; wrong scope and altered index return no data."""
    if not verify_candidate(index) or owner_scope != index["owner_scope"]:
        return _fail("INDEX_INTEGRITY_OR_SCOPE_DENIED")
    if sum(x is not None for x in (term, classification, object_ref)) != 1:
        return _fail("ONE_LOOKUP_KEY_REQUIRED")
    sem = index["semantic_index"]
    if term is not None:
        if not isinstance(term, str) or len(term) > 512:
            return _fail("TERM_INVALID")
        ids = index["term_index"].get(term.casefold(), [])
    elif classification is not None:
        if not isinstance(classification, str) or len(classification) > 128:
            return _fail("CLASS_INVALID")
        ids = sem["classification_index"].get(classification, [])
    else:
        if not isinstance(object_ref, str) or len(object_ref) > 512:
            return _fail("OBJECT_REF_INVALID")
        matches = [b for b in sem["object_bindings"] if b["object_ref"] == object_ref]
        ids = sorted({c for b in matches for c in b["concept_refs"]})
    return {"schema": SCHEMA + "_LOOKUP", "status": "PASS",
            "concept_ids": sorted(set(ids)), "index_ref": index["index_ref"],
            "classification_is_identity": False, **NO_EFFECT}
