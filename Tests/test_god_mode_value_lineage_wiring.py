"""Regression: value/lineage signals must cross into the canonical SQLite store.

Causal defect (Grand Synthesis 2026-12-18, R052 global_review principle 1 & 3):
ActorValueHierarchy.score_component writes the computed score to
``comp.metadata['value_score']`` but ``GodModeContinuous._persist_component``
persisted the never-assigned ``comp.value_score`` attribute (default 0.0), so the
SQLite ``components.value_score`` column was structurally always zero even though
the live JSON catalog carried 8,531 non-zero scores. Likewise the
``capability_morphisms`` table was created but never populated from
``engine_state/morphisms.json`` (owned by Core.persistence_manager).

These tests exercise an ISOLATED scratch database (never the live production DB)
and assert cold readback: computed value, populated lineage, synced morphisms.
"""
import json
import sqlite3

import pytest

from god_mode_continuous import (
    GodModeContinuous, EstateComponent, ComponentStatus,
)


def _component(cid="c1", name="alpha.py", score=0.87):
    c = EstateComponent(
        id=cid, path="C:/estate/alpha.py", name=name, category="faculty",
        subcategory="", file_type=".py", size=10, sha256="deadbeef",
    )
    c.metadata["value_score"] = score
    return c


@pytest.fixture()
def gm(tmp_path):
    db = str(tmp_path / "isolated_state.db")
    engine = GodModeContinuous(roots=[], db_path=db)
    yield engine


def _read(db, sql):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_computed_value_score_persists_nonzero(gm):
    comp = _component(score=0.87)
    gm._persist_component(comp)
    rows = _read(gm.db_path, "SELECT value_score FROM components WHERE id='c1'")
    assert rows, "component row missing"
    assert rows[0][0] == pytest.approx(0.87), (
        "computed metadata value_score must reach the DB column, not the "
        "never-assigned attribute (was structurally 0.0)"
    )


def test_supersedes_lineage_persists(gm):
    comp = _component(cid="canon")
    comp.supersedes = ["dup1", "dup2"]
    comp.superseded_by = []
    gm._persist_component(comp)
    rows = _read(gm.db_path, "SELECT supersedes FROM components WHERE id='canon'")
    assert json.loads(rows[0][0]) == ["dup1", "dup2"]


def test_morphisms_sync_populates_table(gm, tmp_path):
    fixture = tmp_path / "morphisms.json"
    fixture.write_text(json.dumps([
        {"source": "A", "target": "B", "direction": "forward", "fidelity": 0.75,
         "metadata": {"auto_generated": True}},
        {"source": "B", "target": "C", "direction": "reverse", "fidelity": 0.5,
         "metadata": {}},
    ]), encoding="utf-8")
    n = gm.sync_morphisms_to_db(str(fixture))
    assert n == 2
    rows = _read(gm.db_path, "SELECT source_capability_id,target_capability_id,morphism_type,strength FROM capability_morphisms ORDER BY source_capability_id")
    assert rows == [("A", "B", "forward", 0.75), ("B", "C", "reverse", 0.5)]
    gm.sync_morphisms_to_db(str(fixture))
    cnt = _read(gm.db_path, "SELECT COUNT(*) FROM capability_morphisms")[0][0]
    assert cnt == 2


def test_production_paths_invoke_morphisms_bridge():
    """Grand Synthesis adoption guard (R052 global_review [09]): the bridge must
    be invoked by native production paths, not only by direct test calls.
    Publication of a tested method is not native adoption."""
    import inspect
    from god_mode_continuous import GodModeContinuous
    assert 'self.sync_morphisms_to_db()' in inspect.getsource(GodModeContinuous.scan_all)
    assert 'self.sync_morphisms_to_db()' in inspect.getsource(GodModeContinuous._run_maintenance_cycle)


def test_maintenance_cycle_calls_bridge(tmp_path, monkeypatch):
    """Behavioral guard: _run_maintenance_cycle actually invokes the bridge."""
    from god_mode_continuous import GodModeContinuous
    gm = GodModeContinuous(db_path=str(tmp_path / 'm.db'))
    calls = []
    monkeypatch.setattr(gm, '_reconcile_duplicates', lambda: None)
    monkeypatch.setattr(gm, '_sync_canonical_stores', lambda: None)
    monkeypatch.setattr(gm, '_cleanup_change_log', lambda: None)
    monkeypatch.setattr(gm, '_report_state', lambda: None)
    monkeypatch.setattr(gm, 'sync_morphisms_to_db', lambda: calls.append(1) or 0)
    gm.reconciliation_engine = None
    gm._run_maintenance_cycle()
    assert calls == [1]


def test_legacy_db_schema_migration_and_persist(tmp_path):
    """Legacy live DBs lack capabilities_extracted/_new. CREATE TABLE IF NOT EXISTS
    cannot migrate them, so every INSERT failed silently and value lineage stayed
    structurally zero. _init_db must ALTER TABLE the missing columns in, and
    _persist_component must then actually persist a scored component."""
    import sqlite3, dataclasses, typing
    import god_mode_continuous as gmc
    EstateComponent = gmc.EstateComponent
    db = str(tmp_path / 'legacy.db')
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE components (id TEXT PRIMARY KEY, path TEXT, name TEXT, "
                 "category TEXT, subcategory TEXT, file_type TEXT, size INTEGER, sha256 TEXT, "
                 "metadata TEXT, status TEXT, value_score REAL, assimilated_at TEXT, retired_at TEXT, "
                 "supersedes TEXT, superseded_by TEXT, canonical_path TEXT, drive TEXT, "
                 "scan_time TEXT, last_change TEXT, change_type TEXT)")
    conn.commit(); conn.close()
    GodModeContinuous(db_path=db)
    cols = {r[1] for r in sqlite3.connect(db).execute('PRAGMA table_info(components)')}
    assert 'capabilities_extracted' in cols and 'capabilities_new' in cols
    hints = typing.get_type_hints(EstateComponent)
    kwargs = {}
    for f in dataclasses.fields(EstateComponent):
        if f.default is not dataclasses.MISSING:
            kwargs[f.name] = f.default
        elif f.default_factory is not dataclasses.MISSING:
            kwargs[f.name] = f.default_factory()
    for req, val in (('id', 'legacy1'), ('path', 'x.py'), ('name', 'x.py'), ('category', 'code'),
                     ('subcategory', ''), ('file_type', '.py'), ('size', 1), ('sha256', '0' * 64)):
        if kwargs.get(req) in (None, ''):
            kwargs[req] = val
    if kwargs.get('status') is None:
        status_enum = hints.get('status')
        if status_enum is not None and hasattr(status_enum, 'ACTIVE'):
            kwargs['status'] = status_enum.ACTIVE
    kwargs['metadata'] = {'value_score': 0.75}
    comp = EstateComponent(**kwargs)
    gm2 = GodModeContinuous(db_path=db)
    gm2._persist_component(comp)
    row = sqlite3.connect(db).execute(
        "SELECT value_score, capabilities_extracted FROM components WHERE id='legacy1'").fetchone()
    assert row == (0.75, 0), row
