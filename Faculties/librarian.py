"""Librarian — knowledge recovery, indexing, and retrieval.

Consumes the clean Core.semantics contracts to index observations,
recover historical evidence, and support retrieval by subject, fingerprint,
or semantic query. No new authority, registry, scheduler, or dispatcher.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import re
from typing import Any
from Core.semantics import Observation, EvidenceState
from Core.content_store import ContentStore, ContentKey
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class IndexEntry:
    """An indexed observation entry."""
    content_key: ContentKey
    subject: str
    material_fingerprint: str
    claim: str | None
    evidence_state: EvidenceState | None
    timestamp: str  # ISO format timestamp for sorting


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """Result of a knowledge retrieval."""
    entries: list[IndexEntry]
    query: str
    total_matches: int


class Librarian:
    """Clean knowledge recovery and retrieval faculty."""

    def __init__(self, content_store: ContentStore, event_bus: EventBus):
        self._store = content_store
        self._bus = event_bus
        self._index: dict[str, list[IndexEntry]] = {}  # subject -> entries
        self._fingerprint_index: dict[str, list[IndexEntry]] = {}  # fingerprint -> distinct content entries

    def index_observation(self, obs: Observation, key: ContentKey, *, causal_stream: str | None = None, predecessor_event_id: str | None = None) -> IndexEntry:
        """Index a new observation."""
        if causal_stream is not None:
            if type(causal_stream) is not str or not causal_stream.strip():
                raise ValueError('Explicit nonempty causal stream required')
            if predecessor_event_id is not None and (type(predecessor_event_id) is not str or not predecessor_event_id):
                raise ValueError('Invalid predecessor occurrence')
            restored = self.restore_observation(key)
            if restored is None or restored.subject != obs.subject or restored.material_fingerprint != obs.material_fingerprint or restored.source != obs.source or restored.reporting != obs.reporting:
                raise ValueError('Causal observation does not match archived content')
        elif predecessor_event_id is not None:
            raise ValueError('Predecessor requires a causal stream')
        # Extract claim and evidence_state from material if present
        claim = obs.material.get("claim") if isinstance(obs.material, dict) else None
        state_str = obs.material.get("evidence_state") if isinstance(obs.material, dict) else None
        evidence_state = None
        if state_str:
            try:
                evidence_state = EvidenceState(state_str)
            except ValueError:
                pass

        # Use current time as index timestamp (reporting is a dict, not sortable)
        timestamp = datetime.now(timezone.utc).isoformat()

        entry = IndexEntry(
            content_key=key,
            subject=obs.subject,
            material_fingerprint=obs.material_fingerprint,
            claim=claim,
            evidence_state=evidence_state,
            timestamp=timestamp,
        )

        entry = self._remember(entry)

        # Emit event
        evt = Event(
            kind=EventKind.INDEXED,
            subject=obs.material_fingerprint,
            payload={
                "content_key": str(key),
                "content_ref": dict(sha256=key.sha256, bytes=key.size),
                "subject": obs.subject,
                "claim": claim,
                "evidence_state": evidence_state.name if evidence_state else None,
            },
            source_faculty="librarian",
        )
        if causal_stream is not None:
            evt.payload['causal_stream'] = causal_stream
            if predecessor_event_id is not None:
                evt = evt.with_parent(predecessor_event_id)
        self._bus.publish(evt)

        return entry

    def _remember(self, entry: IndexEntry) -> IndexEntry:
        bucket = self._fingerprint_index.setdefault(entry.material_fingerprint, [])
        for existing in bucket:
            if existing.content_key == entry.content_key and existing.subject == entry.subject:
                return existing
        bucket.append(entry)
        self._index.setdefault(entry.subject, []).append(entry)
        return entry

    def recover_index_from_history(self) -> dict:
        # Rebuild from actual existing INDEXED events without replaying callbacks.
        # An occurrence is not a distinct stored value. Keep the bus history intact.
        recovered = 0
        diagnostics = []
        events = self._bus.history(kind=EventKind.INDEXED)
        for event in events:
            if event.source_faculty != 'librarian':
                continue
            try:
                raw = event.payload.get('content_ref')
                if raw is not None:
                    if type(raw) is not dict or set(raw) != {'sha256', 'bytes'}:
                        raise ValueError('invalid content reference')
                    key = ContentKey(raw['sha256'], raw['bytes'])
                    if 'content_key' in event.payload and event.payload['content_key'] != str(key):
                        raise ValueError('inconsistent content references')
                else:
                    text = event.payload.get('content_key')
                    match = re.fullmatch(r"ContentKey\(sha256='([0-9a-f]{64})', size=(0|[1-9][0-9]*)\)", text) if type(text) is str else None
                    if not match:
                        raise ValueError('unresolved legacy content reference')
                    key = ContentKey(match.group(1), int(match.group(2)))
                obs = self.restore_observation(key)
                if obs is None or obs.subject != event.payload.get('subject') or obs.material_fingerprint != event.subject:
                    raise ValueError('missing or mismatched archived observation')
                claim = obs.material.get('claim')
                try:
                    state = EvidenceState(obs.material.get('evidence_state'))
                except (ValueError, TypeError):
                    state = None
                entry = IndexEntry(key, obs.subject, obs.material_fingerprint, claim, state, event.timestamp)
                before = len(self._fingerprint_index.get(entry.material_fingerprint, []))
                self._remember(entry)
                recovered += len(self._fingerprint_index[entry.material_fingerprint]) - before
            except Exception as exc:
                diagnostics.append({'event_id': event.event_id, 'error': str(exc)})
        return {'added': recovered, 'diagnostics': diagnostics}

    def recover_by_subject(self, subject: str) -> list[IndexEntry]:
        """Recover all indexed observations for a subject."""
        entries = self._index.get(subject, [])
        evt = Event(
            kind=EventKind.RECOVERED,
            subject=subject,
            payload={"count": len(entries), "fingerprints": [e.material_fingerprint for e in entries]},
            source_faculty="librarian",
        )
        self._bus.publish(evt)
        return list(entries)

    def recover_all_by_fingerprint(self, fingerprint: str) -> list[IndexEntry]:
        # Stable presentation only; order does not imply authority or recency.
        entries = sorted(self._fingerprint_index.get(fingerprint, []),
                         key=lambda e: (e.content_key.sha256, e.content_key.size, e.subject))
        self._bus.publish(Event(EventKind.RECOVERED, fingerprint,
            {'count': len(entries), 'content_refs': [
                dict(sha256=e.content_key.sha256, bytes=e.content_key.size) for e in entries]},
            'librarian'))
        return entries

    def recover_by_fingerprint(self, fingerprint: str, content_key: ContentKey | None = None) -> IndexEntry | None:
        entries = self.recover_all_by_fingerprint(fingerprint)
        if content_key is not None:
            entries = [e for e in entries if e.content_key == content_key]
        return entries[0] if len(entries) == 1 else None

    def restore_observation(self, key: ContentKey) -> Observation | None:
        """Restore exact observation bytes from content store."""
        try:
            import json

            # Restore to a temp file that doesn't exist yet
            with tempfile.TemporaryDirectory() as tmpdir:
                temp_path = Path(tmpdir) / "restored.json"
                self._store.restore(key, temp_path)
                data = json.loads(temp_path.read_bytes())
                return Observation(
                    subject=data["subject"],
                    material=data["material"],
                    source=data.get("source"),
                    reporting=data.get("reporting"),
                )
        except Exception:
            return None


    def capability_candidates(self, symbol: str, *, cohort_key: ContentKey) -> list[dict]:
        """Look up an exact symbol in a retained, verified static cohort."""
        if not isinstance(symbol, str) or not symbol.isidentifier():
            raise ValueError("expected an exact Python identifier")
        contract = "static_python_capability_cohort_v1"
        try:
            outer = self.restore_observation(cohort_key)
            if outer is None or outer.subject != "capability_distillation":
                raise ValueError("not a retained capability distillation")
            material = outer.material
            if material["contract"] != contract:
                raise ValueError("unsupported capability distillation contract")
            ref = material["distillation_ref"]
            cohort = self.restore_observation(ContentKey(ref["sha256"], ref["bytes"]))
            if (cohort is None or cohort.subject != contract
                    or cohort.material != material["distillation"]
                    or cohort.material["scope"] != contract):
                raise ValueError("capability distillation evidence does not match")
            candidates = []
            for group in cohort.material["groups"]:
                matches = [entry for entry in group["definitions"] if entry["name"] == symbol]
                if matches:
                    ref = group["content_ref"]
                    self._store.verify(ContentKey(ref["sha256"], ref["bytes"]))
                    candidates.append({**group, "definitions": matches})
            return candidates
        except (KeyError, TypeError, OSError) as exc:
            raise ValueError("capability distillation evidence is malformed or unavailable") from exc

    def language_candidates(self, text, *, recovery_key):
        """Read retained R003 discovery cohorts through existing content custody.

        No new registry. Exact lexical matches retain distinct concept IDs,
        definition versions, source refs and explicit relation occurrences.
        Source labels are not definitions; historical claims stay historical.
        """
        import json
        from Core.semantics import language_tokens
        words=language_tokens(text)
        manifest=json.loads(self._store.verify(recovery_key).read_bytes())
        if manifest.get("schema")!="FABRICA_SEMANTIC_LANGUAGE_RECOVERY_V1":
            raise ValueError("Expected recovered semantic source receipt")
        matches={};gaps=[];records={};relations={};sources=[]
        def canonical(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True)
        def match(term):
            ts=language_tokens(term)
            return bool(ts) and any(words[i:i+len(ts)]==ts for i in range(len(words)-len(ts)+1))
        for row in manifest["sources"]:
            if row["role"]!="readmodel" or row["status"]!="VERIFIED_CUSTODY":continue
            key=ContentKey(row["sha256"],row["size"])
            try:
                d=json.loads(self._store.verify(key).read_bytes())
                if d.get("owner_scope")!="ROOT_PRIVATE":raise ValueError("Historical scope differs")
                source={"sha256":key.sha256,"bytes":key.size,"locator":row["path"]}
                sources.append(source)
                si=d["semantic_index"];ids=set()
                for term,targets in d["term_index"].items():
                    if match(term):
                        matches.setdefault(term,set()).update(targets);ids.update(targets)
                found=set()
                for c in si["concepts"]:
                    cid=c["concept_id"]
                    if cid not in ids:continue
                    found.add(cid)
                    # Retain exact definition material, not unrelated records.
                    record={k:c.get(k) for k in ("concept_id","preferred_term","definition","definition_state","epistemic_state","definition_provenance","definitions","semantic_target_kind","semantic_target_ref")}
                    rec=records.setdefault(canonical(record),{"record":record,"sources":[]})
                    if source not in rec["sources"]:rec["sources"].append(source)
                for e in si["relations"]:
                    if e["from_concept"] in ids or e["to_concept"] in ids:
                        rec=relations.setdefault(canonical(e),{"record":e,"sources":[]})
                        if source not in rec["sources"]:rec["sources"].append(source)
                if ids-found:gaps.append({"source":source,"missing_matched_ids":sorted(ids-found)})
            except (OSError,ValueError,KeyError,TypeError) as exc:gaps.append({"source":row["path"],"reason":str(exc)})
        # Reuse definitions already indexed by the current native session.
        current=[]
        for subject,entries in self._index.items():
            for entry in entries:
                obs=self.restore_observation(entry.content_key)
                if obs is None:continue
                m=obs.material
                label=m.get("preferred_term") or m.get("term")
                if type(label) is str and type(m.get("definition")) is str and match(label):
                    current.append({"subject":subject,"term":label,"definition":m["definition"],
                        "content_ref":{"sha256":entry.content_key.sha256,"bytes":entry.content_key.size},
                        "scope":"indexed definition assertion, not inferred truth"})
        covered=set()
        for term in matches:
            ts=language_tokens(term)
            for i in range(len(words)-len(ts)+1):
                if words[i:i+len(ts)]==ts:covered.update(range(i,i+len(ts)))
        return {"exact_label_matches":{k:sorted(v) for k,v in sorted(matches.items())},
                "historical_candidates":list(records.values()),"declared_relationships":list(relations.values()),
                "indexed_definition_candidates":current,"unmatched_lexical_tokens":[w for i,w in enumerate(words) if i not in covered],
                "source_gaps":gaps,"readmodels_consumed":len(sources),"semantic_equivalence":"NOT_INFERRED"}

    def query(self, query: str, subject: str | None = None,
              evidence_state: EvidenceState | None = None) -> RetrievalResult:
        """Query indexed observations."""
        candidates = []

        if subject:
            candidates = self._index.get(subject, [])
        else:
            # Search all subjects
            for entries in self._index.values():
                candidates.extend(entries)

        # Filter by evidence_state if specified
        if evidence_state:
            candidates = [e for e in candidates if e.evidence_state == evidence_state]

        # Simple text search in claim
        if query:
            candidates = [e for e in candidates if e.claim and query.lower() in e.claim.lower()]

        evt = Event(
            kind=EventKind.QUERIED,
            subject=subject or "all",
            payload={"query": query, "matches": len(candidates)},
            source_faculty="librarian",
        )
        self._bus.publish(evt)

        return RetrievalResult(
            entries=candidates,
            query=query,
            total_matches=len(candidates),
        )

    def get_frontier(self, limit: int | None = None) -> list[IndexEntry]:
        """Get the most recent observations across all subjects (the frontier)."""
        all_entries = []
        for entries in self._index.values():
            all_entries.extend(entries)

        # Presentation order only; not causal currentness. Explicit limit is a view.
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("Nonnegative explicit view limit required")
        # Sort by timestamp descending
        all_entries.sort(key=lambda e: e.timestamp, reverse=True)
        return all_entries[:limit]




    def verify_qualified_equivalence(self, obs_a: Observation, obs_b: Observation,
                                      lineage_a: list = None, lineage_b: list = None,
                                      producer_contract_a: dict = None, producer_contract_b: dict = None,
                                      gadfly_suite=None) -> dict:
        """Report unverified equivalence until proof gates are bound to evidence.

        Observation similarity and supplied claims are not gate results.
        Unverified does not imply that the observations are inequivalent.
        """
        return {
            "qualified": False,
            "reason": "qualification_evidence_unavailable",
            "details": {
                "state": "unverified",
                "unverified_gates": ["structural", "causal", "producer", "adversarial"],
            },
        }


def create_librarian(content_store: ContentStore, event_bus: EventBus) -> Librarian:
    """Factory for creating a Librarian instance."""
    return Librarian(content_store, event_bus)


__all__ = [
    "IndexEntry",
    "RetrievalResult",
    "Librarian",
    "create_librarian",
]
