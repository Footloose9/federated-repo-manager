
"""
Persistence Manager - Saves/loads engine state for continuity across restarts.
"""
import json
import pickle
import os
from typing import Dict, Any, List, Optional
from datetime import datetime

from Core.mathematics.transfer_learning import Capability, CapabilityMorphism, TransferDirection
from Core.capability_accounting import publish_counts


def _rehydrate_morphism(CM, TD, source, target, direction, fidelity, metadata, identity):
    """Build a morphism from persisted metadata, restoring only declarative specs."""
    from Core.mathematics.transfer_spec import compile_spec
    md = dict(metadata or {})
    fn = compile_spec(md.get("transfer_spec"))
    if fn is None:
        # Legacy lambda without a recoverable declaration: terminal, never re-queued.
        md["proven"] = False
        md["acceptance_state"] = "rejected"
        md["provenance"] = md.get("provenance") or "unrehydratable"
        md["rehydration_status"] = "unrehydratable"
        md["acceptance_reason"] = "no_recoverable_spec"
        fn = identity
    else:
        md["rehydration_status"] = "rehydrated"
    return CM(source_capability=source, target_capability=target,
              direction=TD(direction), transfer_function=fn,
              fidelity=fidelity, metadata=md)


def _revalidate_rehydrated(engine):
    """Re-run independent acceptance after rehydration; never trust old claims."""
    try:
        from Core.autonomous_integration import independent_acceptance_check
        from dataclasses import replace as _dc_replace
    except Exception as e:
        print(f"[PERSIST] Rehydration revalidation unavailable: {e}")
        return
    te = getattr(engine, "transfer_engine", None)
    if te is None:
        return
    cycle = int(getattr(engine, "cycle_count", 0) or 0)
    checked = accepted = rejected = 0
    for src_name, morph_list in list(getattr(te, "morphisms", {}).items()):
        new_list = []
        for m in morph_list:
            md = m.metadata or {}
            if (md.get("rehydration_status") == "rehydrated"
                    and (md.get("proven") or md.get("acceptance_state") == "accepted")):
                checked += 1
                try:
                    ev_fn = getattr(engine, "_acceptance_task_evidence", None)
                    tasks = ev_fn() if callable(ev_fn) else None
                    if not tasks:
                        from Core.autonomous_integration import task_evidence_from_estate_roots
                        tasks = task_evidence_from_estate_roots(
                            getattr(engine, "estate_roots", None), limit=5)
                    if tasks:
                        ok, fid, meta = independent_acceptance_check(
                            m, cycle, task_evidence=tasks)
                    else:
                        # Empty evidence must not mask persisted task evidence.
                        ok, fid, meta = independent_acceptance_check(m, cycle)
                except Exception as e:
                    ok, fid, meta = False, None, {"acceptance_reason": f"exception:{e}"}
                same = ok and fid is not None and abs(float(fid) - float(m.fidelity)) <= 1e-9
                if same:
                    accepted += 1
                    m2 = _dc_replace(m, metadata={
                        **md, **meta, "acceptance_state": "accepted", "proven": True,
                        "provenance": md.get("provenance", "independent-acceptance"),
                        "rehydration_status": "rehydrated",
                        "rehydrated_acceptance": "reproduced"})
                else:
                    rejected += 1
                    m2 = _dc_replace(m, metadata={
                        **md, **meta, "acceptance_state": "rejected", "proven": False,
                        "provenance": "rehydration-rejected",
                        "rehydration_status": "rehydrated",
                        "rehydrated_acceptance": "failed"})
                new_list.append(m2)
            else:
                new_list.append(m)
        te.morphisms[src_name] = new_list
    invalidate = getattr(te, "invalidate_target_index", None)
    if invalidate:
        invalidate()
    if checked:
        print(f"[PERSIST] Rehydration acceptance: checked {checked}, reproduced {accepted}, rejected {rejected}")


class PersistenceManager:
    """Manages persistence of the autonomous engine state."""
    
    def __init__(self, base_path: str = r"C:\Users\iamhu\FabricaUltima"):
        self.base_path = base_path
        self.state_dir = os.path.join(base_path, "engine_state")
        os.makedirs(self.state_dir, exist_ok=True)
        
        self.capabilities_path = os.path.join(self.state_dir, "capabilities.json")
        self.morphisms_path = os.path.join(self.state_dir, "morphisms.json")
        self.excelsior_path = os.path.join(self.state_dir, "excelsior_seed.json")
        self.meta_learner_path = os.path.join(self.state_dir, "meta_learner.json")
        self.assimilation_path = os.path.join(self.state_dir, "assimilation_store.json")
        self.assimilation_cursor_path = os.path.join(self.state_dir, "assimilation_cursor.json")
        # R230: cached estate enumeration + append-only path acceleration index.
        self.assimilation_enum_path = os.path.join(self.state_dir, "assimilation_enum.json")
        self.assimilation_index_path = os.path.join(self.state_dir, "assimilation_path_index.jsonl")
        self.composition_cursor_path = os.path.join(self.state_dir, "composition_cursor.json")
        self.concept_path = os.path.join(self.state_dir, "concept_store.json")
        self.recursive_programs_path = os.path.join(self.state_dir, "recursive_programs.json")
        self.cycle_count_path = os.path.join(self.state_dir, "cycle_count.json")
        self.god_mode_path = os.path.join(self.state_dir, "god_mode_state.json")
        self.archive_path = os.path.join(self.state_dir, "capabilities_archive.jsonl")
        # Heavy state (capabilities/morphisms/excelsior/meta-learner, ~50MB) is only
        # rewritten every `save_interval` cycles; cycle_count/god_mode/checkpoint stay per-cycle.
        self.save_interval = 5
        # Warm-start snapshot: pickled capability objects + lambda-free morphism tuples
        # let restarts skip JSON parse and 100k dataclass reconstructions.
        # JSON files remain canonical; snapshot is used only when meta matches them.
        self.snapshot_path = os.path.join(self.state_dir, "snapshot.pkl")
        self.snapshot_meta_path = os.path.join(self.state_dir, "snapshot_meta.json")
        # Incremental serialization caches: capabilities/morphisms are append-only,
        # so each JSON fragment is serialized once and reused across heavy saves.
        self._cap_frag_cache = {}
        self._morph_frag_cache = {}
    
    def _save_assimilation_cursor(self, engine):
        """Persist the sweep cursor plus the cached-enumeration validity key."""
        if not getattr(engine, '_assimilation_roots', None):
            return
        data = {
            'sweep_offset': getattr(engine, '_assimilation_sweep_offset', 0),
            'sweep_after': getattr(engine, '_assimilation_sweep_after', '') or '',
            'cycle_count': engine.cycle_count,
            'enum_passes': int(getattr(engine, '_assimilation_enum_passes', 0) or 0),
            'enum_roots_key': getattr(engine, '_assimilation_enum_roots_key', '') or '',
        }
        with open(self.assimilation_cursor_path, 'w') as f:
            json.dump(data, f)

    def _save_assimilation_enum(self, engine):
        """Write the sorted candidate list only when enumeration produced a new one."""
        if not getattr(engine, '_assimilation_enum_dirty', False):
            return
        candidates = getattr(engine, '_assimilation_candidates', None)
        if candidates is None:
            return
        payload = {'schema': 'assimilation_enum_v1', 'candidates': candidates}
        dir_cache = getattr(engine, '_assimilation_dir_cache', None)
        if isinstance(dir_cache, dict) and dir_cache:
            payload['dir_cache'] = dir_cache
        tmp = self.assimilation_enum_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, self.assimilation_enum_path)
        engine._assimilation_enum_dirty = False

    def _flush_assimilation_path_index(self, engine):
        """Append dirty path->(size, mtime_ns, hash) entries, then clear the dirty list."""
        dirty = getattr(engine, '_assimilation_index_dirty', None)
        if not dirty:
            return
        index = getattr(engine, '_assimilation_path_index', None) or {}
        rows = []
        for path in dirty:
            entry = index.get(path)
            if not entry or len(entry) < 3:
                continue
            rows.append(json.dumps({'path': path, 'size': entry[0],
                                    'mtime_ns': entry[1], 'hash': entry[2]},
                                   ensure_ascii=False))
        if rows:
            with open(self.assimilation_index_path, 'a', encoding='utf-8', newline='\n') as f:
                for row in rows:
                    f.write(row + '\n')
        engine._assimilation_index_dirty = []

    def save_engine_state(self, engine, force: bool = False, allow_heavy: bool = True) -> bool:
        """Save engine state to disk.  allow_heavy=False forces the light path
        (cycle count + GodMode) even on a heavy-save cycle."""
        try:
            heavy = allow_heavy and (force or (engine.cycle_count % self.save_interval == 0))
            if heavy:
                return self._save_heavy(engine)
            # Light path: cycle count + GodMode only (small files)
            with open(self.cycle_count_path, 'w') as f:
                json.dump({'cycle_count': engine.cycle_count}, f)
            # Assimilation sweep cursor + cached enumeration + path index:
            # estate-wide convergence must survive restarts without re-reading.
            if getattr(engine, '_assimilation_roots', None):
                self._save_assimilation_cursor(engine)
                self._save_assimilation_enum(engine)
                self._flush_assimilation_path_index(engine)
            # Native-path composition cursor: bounded rotating sweep resumes across rests.
            if hasattr(engine, 'transfer_engine'):
                with open(self.composition_cursor_path, 'w') as f:
                    json.dump({'sweep_offset': getattr(engine, '_composition_sweep_offset', 0),
                               'cycle_count': engine.cycle_count}, f)
            god_mode = getattr(engine, '_god_mode', None)
            if god_mode and hasattr(god_mode, '_state'):
                state = god_mode._state
                gm_data = {
                    'cycles_completed': state.cycles_completed,
                    'treasures_discovered': state.treasures_discovered,
                    'monsters_resolved': state.monsters_resolved,
                    'excelsior_fidelity': state.excelsior_fidelity,
                    'last_cycle_time': state.last_cycle_time.isoformat() if state.last_cycle_time else None,
                    'treasure_monster_lineage': state.treasure_monster_lineage,
                }
                with open(self.god_mode_path, 'w') as f:
                    json.dump(gm_data, f)
            return True
        except Exception as e:
            print(f"[PERSIST] Save failed: {e}")
            return False


    @property
    def consolidation_active(self):
        """True once consolidation has archived entries (disables morphism recovery)."""
        try:
            return os.path.exists(self.archive_path) and os.path.getsize(self.archive_path) > 0
        except OSError:
            return False

    ARCHIVE_MAX_BYTES = 100 * 1024 * 1024
    ARCHIVE_KEEP_BYTES = 20 * 1024 * 1024

    def _rotate_archive(self):
        """Bound the archive: when it exceeds ARCHIVE_MAX_BYTES, keep the tail."""
        try:
            size = os.path.getsize(self.archive_path)
            if size <= self.ARCHIVE_MAX_BYTES:
                return
            with open(self.archive_path, 'rb') as f:
                f.seek(size - self.ARCHIVE_KEEP_BYTES)
                tail = f.read()
            # drop partial first line
            nl = tail.find(b'\n')
            if nl != -1:
                tail = tail[nl + 1:]
            with open(self.archive_path, 'wb') as f:
                f.write(tail)
            print(f"[PERSIST] Archive rotated: {size/1e6:.1f}MB -> {len(tail)/1e6:.1f}MB", flush=True)
        except OSError:
            pass

    def _prune_dead_synthesis(self, engine):
        """Prune synthesized capabilities that are dead ends: no outbound morphisms
        and not referenced by meta-learner experiences. Archives everything removed
        to capabilities_archive.jsonl (JSONL, append-only) so the operation is
        reversible. Returns (pruned_caps, pruned_morphs)."""
        self._rotate_archive()
        idx = engine.transfer_engine.capability_index
        morphs = engine.transfer_engine.morphisms

        # Names referenced by meta-learner experiences (historical records)
        referenced = set()
        ml = getattr(engine, '_meta_learner', None)
        buf = getattr(ml, 'experience_buffer', None) if ml is not None else None
        if buf:
            for e in buf:
                if isinstance(e, dict):
                    s = e.get('source'); t = e.get('target')
                    if s: referenced.add(s)
                    if t: referenced.add(t)

        # Leaf synthesized caps: no outbound morphisms, not referenced
        # R237: independently accepted morphisms are evidence, not dead ends.
        # Preserve their synthesized endpoints so proof survives persistence.
        protected = set()
        for _mlist in morphs.values():
            for _m in _mlist:
                _md = getattr(_m, 'metadata', None) or {}
                if _md.get('proven') and _md.get('provenance') == 'independent-acceptance':
                    protected.add(_m.source_capability.name)
                    protected.add(_m.target_capability.name)
        dead = [n for n in idx if '_synthesis' in n and n not in morphs
                and n not in referenced and n not in protected]
        if not dead:
            return 0, 0
        deadset = set(dead)

        archive_path = self.archive_path
        pruned_morphs = 0
        with open(archive_path, 'a') as f:
            for n in dead:
                cap = idx[n]
                f.write(json.dumps({'capability': {
                    'name': cap.name, 'faculty': cap.faculty, 'description': cap.description,
                    'input_contract': cap.input_contract, 'output_contract': cap.output_contract,
                    'version': cap.version, 'requires': list(cap.requires),
                    'provides': list(cap.provides)}}) + '\n')
            # Remove inbound morphisms whose target is dead
            for source, mlist in list(morphs.items()):
                keep = [m for m in mlist if m.target_capability.name not in deadset]
                if len(keep) != len(mlist):
                    for m in mlist:
                        if m.target_capability.name in deadset:
                            f.write(json.dumps({'morphism': {
                                'source': m.source_capability.name,
                                'target': m.target_capability.name,
                                'direction': m.direction.value,
                                'fidelity': m.fidelity,
                                'metadata': m.metadata}}) + '\n')
                            pruned_morphs += 1
                    if keep:
                        morphs[source] = keep
                    else:
                        del morphs[source]
        for n in dead:
            del idx[n]
        # morphisms were mutated directly: drop the reverse target index.
        invalidate = getattr(engine.transfer_engine, 'invalidate_target_index', None)
        if invalidate:
            invalidate()
        return len(dead), pruned_morphs

    def _prune_rejected_hypotheses(self, engine, keep=2000):
        """Bound rejected hypothesis history: archive all but the newest ``keep``.

        Terminal rejected hypotheses are unproven and never re-queued. Keeping an
        unbounded tail is noise, not evidence. Accepted/proven morphisms are never
        touched. Returns (removed, kept).
        """
        te = getattr(engine, "transfer_engine", None)
        if te is None:
            return 0, 0
        morphs = te.morphisms
        rejected = []
        for src, mlist in morphs.items():
            for m in mlist:
                md = getattr(m, "metadata", None) or {}
                if md.get("acceptance_state") == "rejected" and not md.get("proven"):
                    rejected.append((src, m))
        total = len(rejected)
        if total <= keep:
            return 0, total
        remove_ids = {id(m) for _, m in rejected[: total - keep]}
        removed = 0
        try:
            # Batch archive writes for performance
            archive_lines = []
            for src, mlist in list(morphs.items()):
                kept_list = []
                for m in mlist:
                    if id(m) in remove_ids:
                        removed += 1
                        archive_lines.append(json.dumps({"morphism": {
                            "source": m.source_capability.name,
                            "target": m.target_capability.name,
                            "direction": m.direction.value,
                            "fidelity": m.fidelity,
                            "metadata": m.metadata}}))
                    else:
                        kept_list.append(m)
                if kept_list:
                    morphs[src] = kept_list
                else:
                    del morphs[src]
            # Write all archive lines at once
            if archive_lines:
                with open(self.archive_path, "a") as f:
                    f.write("\n".join(archive_lines) + "\n")
        except OSError as e:
            print(f"[PERSIST] Rejected-hypothesis prune skipped: {e}", flush=True)
            return 0, total
        invalidate = getattr(te, "invalidate_target_index", None)
        if invalidate:
            invalidate()
        return removed, total - removed

    def _save_heavy(self, engine) -> bool:
        """Full state dump (capabilities, morphisms, excelsior, meta-learner, cycle count, GodMode)."""
        try:
            # Poisoned-state guard: never replace a larger canonical store with a drastically
            # smaller live state (protects against partial-load bugs clobbering history).
            # Disk counts are parsed once per process, then tracked in-memory.
            try:
                live_caps = len(engine.transfer_engine.capability_index)
                live_morphs = sum(len(v) for v in engine.transfer_engine.morphisms.values())
                if not hasattr(self, '_disk_caps_count'):
                    self._disk_caps_count = None
                    self._disk_morphs_count = None
                    if os.path.exists(self.capabilities_path) and os.path.getsize(self.capabilities_path) > 100:
                        with open(self.capabilities_path) as f:
                            self._disk_caps_count = len(json.load(f))
                    if os.path.exists(self.morphisms_path) and os.path.getsize(self.morphisms_path) > 100:
                        with open(self.morphisms_path) as f:
                            self._disk_morphs_count = len(json.load(f))
                if self._disk_caps_count and live_caps < 0.5 * self._disk_caps_count:
                    print(f"[PERSIST] REFUSED heavy save: live caps {live_caps} << disk {self._disk_caps_count}")
                    return False
                if self._disk_morphs_count and live_morphs < 0.5 * self._disk_morphs_count:
                    print(f"[PERSIST] REFUSED heavy save: live morphs {live_morphs} << disk {self._disk_morphs_count}")
                    return False
            except Exception as e:
                print(f"[PERSIST] Guard check failed, skipping heavy save: {e}")
                return False
            # Consolidation: prune dead-end synthesized capabilities before serializing.
            # Reversible - pruned entries are archived to capabilities_archive.jsonl.
            try:
                pruned_rej, kept_rej = self._prune_rejected_hypotheses(engine)
                if pruned_rej:
                    print(f"[PERSIST] Consolidation: pruned {pruned_rej} rejected hypotheses "
                          f"(archived), kept {kept_rej}", flush=True)
            except Exception as e:
                print(f"[PERSIST] Rejected-hypothesis prune skipped: {e}", flush=True)
            try:
                pruned_caps, pruned_morphs = self._prune_dead_synthesis(engine)
                if pruned_caps:
                    print(f"[PERSIST] Consolidation: pruned {pruned_caps} dead-end synthesized caps, "
                          f"{pruned_morphs} morphisms (archived)", flush=True)
            except Exception as e:
                print(f"[PERSIST] Consolidation skipped: {e}", flush=True)
            # Save capabilities from transfer_engine (incremental: only new entries serialized)
            cache = self._cap_frag_cache
            if len(cache) > len(engine.transfer_engine.capability_index):
                cache.clear()  # divergence guard: state shrank, rebuild
            frags = []
            for name, cap in engine.transfer_engine.capability_index.items():
                frag = cache.get(name)
                if frag is None:
                    frag = json.dumps({
                        'name': cap.name,
                        'faculty': cap.faculty,
                        'description': cap.description,
                        'input_contract': cap.input_contract,
                        'output_contract': cap.output_contract,
                        'version': cap.version,
                        'requires': list(cap.requires),
                        'provides': list(cap.provides),
                    })
                    cache[name] = frag
                frags.append(json.dumps(name) + ':' + frag)
            with open(self.capabilities_path, 'w') as f:
                f.write('{' + ','.join(frags) + '}')
            self._disk_caps_count = len(engine.transfer_engine.capability_index)
            
            # Save morphisms from transfer_engine (incremental: append-only lists, fragment-cached)
            mcache = self._morph_frag_cache
            live_total = sum(len(v) for v in engine.transfer_engine.morphisms.values())
            cached_total = sum(len(v) for v in mcache.values())
            if cached_total > live_total or not set(mcache).issubset(engine.transfer_engine.morphisms):
                mcache.clear()  # divergence guard: rebuild
            frags = []
            for source_name, morph_list in engine.transfer_engine.morphisms.items():
                cached = mcache.setdefault(source_name, [])
                for i, morph in enumerate(morph_list):
                    # Entries are (key, frag); key captures every serialized field so
                    # in-place replacement (exercise step, clamps) invalidates the cache.
                    key = (morph.source_capability.name, morph.target_capability.name,
                           morph.direction.value, morph.fidelity,
                           frozenset((k, repr(v)) for k, v in morph.metadata.items()))
                    if i < len(cached) and cached[i][0] == key:
                        frags.append(cached[i][1])
                    else:
                        frag = json.dumps({
                            'source': morph.source_capability.name,
                            'target': morph.target_capability.name,
                            'direction': morph.direction.value,
                            'fidelity': morph.fidelity,
                            'metadata': morph.metadata,
                        })
                        if i < len(cached):
                            cached[i] = (key, frag)
                        else:
                            cached.append((key, frag))
                        frags.append(frag)
            with open(self.morphisms_path, 'w') as f:
                f.write('[' + ','.join(frags) + ']')
            self._disk_morphs_count = sum(len(v) for v in engine.transfer_engine.morphisms.values())

            # Refresh warm-start snapshot (caps objects + lambda-free morph tuples)
            try:
                snap_morphs = []
                for source_name, morph_list in engine.transfer_engine.morphisms.items():
                    for m in morph_list:
                        snap_morphs.append((m.source_capability.name, m.target_capability.name,
                                            m.direction.value, m.fidelity, m.metadata))
                with open(self.snapshot_path, 'wb') as f:
                    pickle.dump({'capabilities': engine.transfer_engine.capability_index,
                                 'morphs': snap_morphs}, f, protocol=pickle.HIGHEST_PROTOCOL)
                cs = os.stat(self.capabilities_path)
                ms = os.stat(self.morphisms_path)
                with open(self.snapshot_meta_path, 'w') as f:
                    f.write(json.dumps({'caps_size': cs.st_size, 'caps_mtime_ns': cs.st_mtime_ns,
                                        'morphs_size': ms.st_size, 'morphs_mtime_ns': ms.st_mtime_ns}))
            except Exception as e:
                print(f"[PERSIST] Snapshot write skipped: {e}")
            
            # Save excelsior seed AND convergence tracking
            exc = getattr(engine, '_excelsior_convergence', None)
            seed = getattr(engine, '_excelsior_seed', None)
            excelsior_data = {
                'generation': exc.generation if exc else (seed.generation if seed else 0),
                'seed_morphisms': len(exc.seed_morphisms) if exc else (len(seed.transfer_morphisms) if seed else 0),
                'best_fidelity': exc.best_fidelity if exc else (seed.max_fidelity() if seed else 0.0),
                # Save actual seed state for full restoration
                'seed': {
                    'generation': seed.generation if seed else 0,
                    'transfer_morphisms': [
                        {
                            'source': m.source_capability.name,
                            'target': m.target_capability.name,
                            'direction': m.direction.value,
                            'fidelity': m.fidelity,
                            'metadata': m.metadata,
                        }
                        for m in seed.transfer_morphisms
                    ] if seed else [],
                    'sub_seeds': [
                        {
                            'generation': s.generation,
                            'transfer_morphisms': [
                                {
                                    'source': m.source_capability.name,
                                    'target': m.target_capability.name,
                                    'direction': m.direction.value,
                                    'fidelity': m.fidelity,
                                    'metadata': m.metadata,
                                }
                                for m in s.transfer_morphisms
                            ],
                        }
                        for s in seed.sub_seeds
                    ] if seed else [],
                } if seed else None,
            }
            with open(self.excelsior_path, 'w') as f:
                f.write(json.dumps(excelsior_data))
            
            # Save meta-learner (private attribute _meta_learner)
            ml = getattr(engine, '_meta_learner', None)
            if ml and hasattr(ml, 'experience_buffer'):
                # Copy data to avoid "dictionary changed size during iteration" during async save
                experiences_copy = list(ml.experience_buffer) if ml.experience_buffer else []
                discovered_copy = dict(ml.discovered_programs) if hasattr(ml, 'discovered_programs') and ml.discovered_programs else {}
                ml_data = {
                    'experiences': experiences_copy,
                    'discovery_count': len(discovered_copy),
                }
                with open(self.meta_learner_path, 'w') as f:
                    f.write(json.dumps(ml_data))
            
            # Save recursive programs
            if hasattr(engine, 'recursive_programs'):
                rp_data = {}
                for name, prog in engine.recursive_programs.items():
                    rp_data[name] = {
                        'name': prog.name,
                        'base_morphism': prog.base_morphism.name if prog.base_morphism else None,
                        'compose_with': prog.compose_with.name if prog.compose_with else None,
                        'depth': prog.depth,
                        'transfer_function': str(prog.transfer_function) if prog.transfer_function else None,
                    }
                with open(self.recursive_programs_path, 'w') as f:
                    json.dump(rp_data, f)
            
            # Save cycle count
            with open(self.cycle_count_path, 'w') as f:
                json.dump({'cycle_count': engine.cycle_count}, f)
            
            # Save GodMode state if present
            god_mode = getattr(engine, '_god_mode', None)
            if god_mode and hasattr(god_mode, '_state'):
                state = god_mode._state
                gm_data = {
                    'cycles_completed': state.cycles_completed,
                    'treasures_discovered': state.treasures_discovered,
                    'monsters_resolved': state.monsters_resolved,
                    'excelsior_fidelity': state.excelsior_fidelity,
                    'last_cycle_time': state.last_cycle_time.isoformat() if state.last_cycle_time else None,
                    'treasure_monster_lineage': state.treasure_monster_lineage,
                }
                with open(self.god_mode_path, 'w') as f:
                    json.dump(gm_data, f)
                print(f"[PERSIST] Saved GodMode state: {state.cycles_completed} cycles, {len(state.treasure_monster_lineage)} lineage entries")

            assim_store = getattr(engine, '_assimilation_store', None)
            if assim_store:
                # atomic write: temp file + os.replace, so a reader or a racing writer never
                # sees a half-written store (two writers used to interleave and corrupt JSON)
                tmp = f"{self.assimilation_path}.{os.getpid()}.tmp"
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(assim_store, f, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.assimilation_path)
                print(f"[PERSIST] Saved assimilation store: {len(assim_store)} records")
            self._save_assimilation_cursor(engine)
            self._save_assimilation_enum(engine)
            self._flush_assimilation_path_index(engine)

            concept_dict = getattr(engine, '_concept_dictionary', None)
            if concept_dict:
                with open(self.concept_path, 'w', encoding='utf-8') as f:
                    json.dump(concept_dict.to_dict(), f, ensure_ascii=False)
                print(f"[PERSIST] Saved concept dictionary: {len(concept_dict.entries)} concepts, {len(concept_dict.relations)} relations, digest {concept_dict.digest()[:12]}")

            return True
        except Exception as e:
            print(f"[PERSIST] Save failed: {e}")
            return False
    
    def _snapshot_valid(self) -> bool:
        """True when snapshot.pkl exists and its meta matches the canonical JSON files."""
        try:
            if not (os.path.exists(self.snapshot_path) and os.path.exists(self.snapshot_meta_path)
                    and os.path.exists(self.capabilities_path) and os.path.exists(self.morphisms_path)):
                return False
            with open(self.snapshot_meta_path) as f:
                meta = json.load(f)
            cs = os.stat(self.capabilities_path)
            ms = os.stat(self.morphisms_path)
            return (meta.get('caps_size') == cs.st_size and meta.get('caps_mtime_ns') == cs.st_mtime_ns
                    and meta.get('morphs_size') == ms.st_size and meta.get('morphs_mtime_ns') == ms.st_mtime_ns)
        except Exception:
            return False

    def load_engine_state(self, engine) -> bool:
        """Load engine state from disk."""
        try:
            loaded = False
            snapshot_ok = False

            # Warm-start: use pickled snapshot when it matches the canonical JSON files
            if self._snapshot_valid():
                try:
                    with open(self.snapshot_path, 'rb') as f:
                        snap = pickle.load(f)
                    from Core.mathematics.transfer_learning import CapabilityMorphism as _CM, TransferDirection as _TD
                    engine.transfer_engine.capability_index = dict(snap['capabilities'])
                    # Fix: convert list faculty to string for hashability
                    for cap in engine.transfer_engine.capability_index.values():
                        if isinstance(cap.faculty, list):
                            object.__setattr__(cap, 'faculty', cap.faculty[0] if cap.faculty else 'core')
                    identity = lambda x: x  # only for legacy records without a spec
                    TD = _TD
                    CM = _CM
                    idx = engine.transfer_engine.capability_index
                    register = engine.transfer_engine.register_morphism
                    for s_name, t_name, d, fid, md in snap['morphs']:
                        source = idx.get(s_name)
                        target = idx.get(t_name)
                        if source and target:
                            register(_rehydrate_morphism(CM, TD, source, target, d, fid, md, identity))
                    loaded = True
                    snapshot_ok = True
                    print(f"[PERSIST] Snapshot restore: {len(idx)} capabilities, {len(snap['morphs'])} morphisms")
                except Exception as e:
                    print(f"[PERSIST] Snapshot restore failed, falling back to JSON: {e}")
                    engine.transfer_engine.capability_index = {}
                    engine.transfer_engine.morphisms = {}
                    invalidate = getattr(engine.transfer_engine, 'invalidate_target_index', None)
                    if invalidate:
                        invalidate()

            # Load capabilities into transfer_engine
            if not snapshot_ok and os.path.exists(self.capabilities_path):
                with open(self.capabilities_path, 'r') as f:
                    caps_data = json.load(f)
                for name, data in caps_data.items():
                    cap = Capability(
                        name=data['name'],
                        faculty=data['faculty'],
                        description=data['description'],
                        input_contract=data['input_contract'],
                        output_contract=data['output_contract'],
                        version=data['version'],
                        requires=tuple(data['requires']),
                        provides=tuple(data['provides']),
                    )
                    engine.transfer_engine.register_capability(cap)
                loaded = True
                print(f"[PERSIST] Loaded {len(caps_data)} capabilities")
            
            # Load morphisms (requires capabilities loaded first)
            if not snapshot_ok and os.path.exists(self.morphisms_path):
                with open(self.morphisms_path, 'r') as f:
                    morphs_data = json.load(f)
                for data in morphs_data:
                    source = engine.transfer_engine.capability_index.get(data['source'])
                    target = engine.transfer_engine.capability_index.get(data['target'])
                    if source and target:
                        from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection
                        morph = _rehydrate_morphism(
                            CapabilityMorphism, TransferDirection, source, target,
                            data['direction'], data['fidelity'], data.get('metadata', {}),
                            lambda x: x)
                        engine.transfer_engine.register_morphism(morph)
                loaded = True
                print(f"[PERSIST] Loaded {len(morphs_data)} morphisms")

            # Re-run independent acceptance on every rehydrated accepted claim.
            _revalidate_rehydrated(engine)
            
            # Load meta-learner
            if os.path.exists(self.meta_learner_path) and hasattr(engine, '_meta_learner'):
                with open(self.meta_learner_path, 'r') as f:
                    ml_data = json.load(f)
                # Meta-learner experiences would be restored here
                print(f"[PERSIST] Loaded meta-learner with {ml_data.get('discovery_count', 0)} discoveries")
                loaded = True
            
            # Load cycle count
            if os.path.exists(self.cycle_count_path):
                with open(self.cycle_count_path, 'r') as f:
                    cc_data = json.load(f)
                engine.cycle_count = cc_data.get('cycle_count', 0)
                print(f"[PERSIST] Restored cycle count: {engine.cycle_count}")
                loaded = True
            
            # Load excelsior state AND restore actual seed
            if os.path.exists(self.excelsior_path):
                with open(self.excelsior_path, 'r') as f:
                    exc_data = json.load(f)
                
                # Store excelsior data on engine for later application (convergence not created yet)
                engine._persisted_excelsior_data = exc_data
                
                # Restore actual seed if saved (seed can be created now)
                seed_data = exc_data.get('seed')
                if seed_data:
                    from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection
                    from Core.mathematics.deep_cross_transfer import TransferSeed
                    
                    # Reconstruct morphisms
                    def reconstruct_morphs(morph_list):
                        morphs = []
                        for m in morph_list:
                            source = engine.transfer_engine.capability_index.get(m['source'])
                            target = engine.transfer_engine.capability_index.get(m['target'])
                            if source and target:
                                morph = _rehydrate_morphism(
                                    CapabilityMorphism, TransferDirection, source, target,
                                    m['direction'], m['fidelity'], m.get('metadata', {}),
                                    lambda x: x)
                                morphs.append(morph)
                        return tuple(morphs)
                    
                    # Reconstruct sub-seeds
                    sub_seeds = []
                    for s_data in seed_data.get('sub_seeds', []):
                        sub_morphs = reconstruct_morphs(s_data.get('transfer_morphisms', []))
                        if sub_morphs:
                            sub_seed = TransferSeed(
                                essence=None,
                                transfer_morphisms=sub_morphs,
                                sub_seeds=(),
                                generation=s_data.get('generation', 0),
                                fidelity_threshold=0.0,
                            )
                            sub_seeds.append(sub_seed)
                    
                    # Reconstruct main seed
                    main_morphs = reconstruct_morphs(seed_data.get('transfer_morphisms', []))
                    if main_morphs:
                        engine._excelsior_seed = TransferSeed(
                            essence=None,
                            transfer_morphisms=main_morphs,
                            sub_seeds=tuple(sub_seeds),
                            generation=seed_data.get('generation', 0),
                            fidelity_threshold=0.0,
                        )
                        print(f"[PERSIST] Restored excelsior seed: gen={engine._excelsior_seed.generation}, morphs={len(main_morphs)}, sub_seeds={len(sub_seeds)}")
                
                print(f"[PERSIST] Restored excelsior: gen={exc_data.get('generation', 0)}, fid={exc_data.get('best_fidelity', 0.0)}")
                loaded = True
            
            # Load GodMode state if present
            if os.path.exists(self.god_mode_path):
                with open(self.god_mode_path, 'r') as f:
                    gm_data = json.load(f)
                # Store for later application when GodMode is created
                engine._persisted_god_mode_data = gm_data
                print(f"[PERSIST] Loaded GodMode state: {gm_data.get('cycles_completed', 0)} cycles, {len(gm_data.get('treasure_monster_lineage', []))} lineage entries")
                loaded = True

            # Restore distilled assimilation store (knowledge bodies, no code)
            if os.path.exists(self.assimilation_path):
                try:
                    with open(self.assimilation_path, 'r', encoding='utf-8') as f:
                        engine._assimilation_store = json.load(f)
                    print(f"[PERSIST] Loaded assimilation store: {len(engine._assimilation_store)} records")
                except Exception as ae:
                    print(f"[PERSIST] Assimilation store load failed (non-fatal): {ae}")
            # Restore sweep cursor so the rotating estate window resumes where it left off.
            # Stale offsets are harmless: enumeration is deterministic and assimilation is
            # idempotent by content hash, so a shifted window only re-scans known files.
            if os.path.exists(self.assimilation_cursor_path):
                try:
                    with open(self.assimilation_cursor_path, 'r', encoding='utf-8') as f:
                        cur = json.load(f)
                    engine._assimilation_sweep_offset = int(cur.get('sweep_offset', 0))
                    engine._assimilation_sweep_after = str(cur.get('sweep_after', '') or '')
                    engine._assimilation_enum_passes = int(cur.get('enum_passes', 0) or 0)
                    engine._assimilation_enum_roots_key = cur.get('enum_roots_key', '') or ''
                    print(f"[PERSIST] Restored assimilation sweep cursor: {engine._assimilation_sweep_offset}")
                except (OSError, ValueError, TypeError) as e:
                    print(f"[PERSIST] Assimilation cursor restore skipped: {e}")
            if os.path.exists(self.assimilation_enum_path):
                try:
                    with open(self.assimilation_enum_path, 'r', encoding='utf-8') as f:
                        enum_data = json.load(f)
                    cands = enum_data.get('candidates')
                    if isinstance(cands, list):
                        engine._assimilation_candidates = [str(c) for c in cands]
                    dir_cache = enum_data.get('dir_cache')
                    if isinstance(dir_cache, dict):
                        engine._assimilation_dir_cache = dir_cache
                    engine._assimilation_enum_dirty = False
                    print(f"[PERSIST] Restored assimilation candidates: {len(engine._assimilation_candidates or [])}")
                except (OSError, ValueError, TypeError) as e:
                    print(f"[PERSIST] Assimilation candidate cache restore skipped: {e}")
            if os.path.exists(self.assimilation_index_path):
                try:
                    idx = {}
                    with open(self.assimilation_index_path, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                row = json.loads(line)
                            except ValueError:
                                continue
                            path = row.get('path')
                            size = row.get('size')
                            mtime = row.get('mtime_ns')
                            content_hash = row.get('hash')
                            if (isinstance(path, str) and isinstance(size, int)
                                    and isinstance(mtime, int) and isinstance(content_hash, str)):
                                idx[path] = [size, mtime, content_hash]
                    engine._assimilation_path_index = idx
                    engine._assimilation_index_dirty = []
                    print(f"[PERSIST] Restored assimilation path index: {len(idx)} paths")
                except OSError as e:
                    print(f"[PERSIST] Assimilation path index restore skipped: {e}")
            # Restore the native-path composition sweep cursor (same rotation contract).
            if os.path.exists(self.composition_cursor_path):
                try:
                    with open(self.composition_cursor_path, 'r', encoding='utf-8') as f:
                        ccur = json.load(f)
                    engine._composition_sweep_offset = int(ccur.get('sweep_offset', 0))
                    print(f"[PERSIST] Restored composition sweep cursor: {engine._composition_sweep_offset}")
                except (OSError, ValueError, TypeError) as e:
                    print(f"[PERSIST] Composition cursor restore skipped: {e}")

            # Restore concept dictionary (deterministic SCM layer)
            if os.path.exists(self.concept_path):
                try:
                    from Core.concept_model import ConceptDictionary
                    with open(self.concept_path, 'r', encoding='utf-8') as f:
                        engine._concept_dictionary = ConceptDictionary.from_dict(json.load(f))
                    print(f"[PERSIST] Loaded concept dictionary: {len(engine._concept_dictionary.entries)} concepts")
                except Exception as ce:
                    print(f"[PERSIST] Concept dictionary load failed (non-fatal): {ce}")

            return loaded
        except Exception as e:
            print(f"[PERSIST] Load failed: {e}")
            return False
    
    def save_cycle_checkpoint(self, engine, cycle: int, stats: Dict[str, Any]) -> bool:
        """Save a checkpoint after each cycle."""
        checkpoint_path = os.path.join(self.state_dir, f"checkpoint_cycle_{cycle}.json")
        try:
            exc = getattr(engine, '_excelsior_convergence', None)
            data = {
                'cycle': cycle,
                'timestamp': datetime.now().isoformat(),
                'stats': stats,
                **publish_counts(len(engine.transfer_engine.capability_index)),
                'morphisms_count': sum(len(v) for v in engine.transfer_engine.morphisms.values()),
                'excelsior_generation': exc.generation if exc else 0,
                'excelsior_fidelity': exc.best_fidelity if exc else 0.0,
            }
            with open(checkpoint_path, 'w') as f:
                json.dump(data, f)
            # Prune old checkpoints, keep last 10
            try:
                cks = [fn for fn in os.listdir(self.state_dir) if fn.startswith("checkpoint_cycle_")]
                if len(cks) > 10:
                    cks.sort(key=lambda fn: int(fn.split('_')[2].split('.')[0]))
                    for fn in cks[:-10]:
                        os.remove(os.path.join(self.state_dir, fn))
            except Exception:
                pass
            return True
        except Exception as e:
            print(f"[PERSIST] Checkpoint failed: {e}")
            return False
