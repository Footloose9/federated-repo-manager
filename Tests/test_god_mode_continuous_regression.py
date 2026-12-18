"""REGRESSION tests for GodModeContinuous scan/assimilation catalog binding."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _fixture(tmp_path):
    (tmp_path / "alpha_module.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (tmp_path / "beta_module.py").write_text("class Beta:\n    pass\n", encoding="utf-8")
    (tmp_path / "note.md").write_text("# Note\n\nSome knowledge.\n", encoding="utf-8")
    return tmp_path


def test_scan_all_rebinds_engine_and_reconciler_catalog(tmp_path):
    # REGRESSION: scan_all() reassigned GodMode.catalog but engine.catalog,
    # engine.reconciler.catalog and god.reconciler.catalog remained bound to
    # the original empty catalog -> run_assimilation_cycle processed 0 (--scan).
    from god_mode_continuous import GodModeContinuous
    root = _fixture(tmp_path)
    god = GodModeContinuous(roots=[str(root)], db_path=str(tmp_path / "iso.db"),
                            enable_reconciliation_engine=False)
    god.scan_all()
    assert len(god.catalog.components) > 0
    assert god.engine.catalog is god.catalog
    assert god.reconciler.catalog is god.catalog
    assert god.engine.reconciler.catalog is god.catalog
    res = god.engine.run_assimilation_cycle(max_components=5)
    assert res["total_processed"] > 0
    assert res["assimilated"] + res["retired"] > 0


def test_repeated_scan_then_assimilate_stays_bound(tmp_path):
    # REGRESSION: a second scan_all() must again re-bind the engine catalog.
    from god_mode_continuous import GodModeContinuous
    root = _fixture(tmp_path)
    god = GodModeContinuous(roots=[str(root)], db_path=str(tmp_path / "iso2.db"),
                            enable_reconciliation_engine=False)
    god.scan_all()
    god.scan_all()
    assert god.engine.catalog is god.catalog
    res = god.engine.run_assimilation_cycle(max_components=5)
    assert res["total_processed"] > 0


def test_sync_canonical_stores_writes_to_drives(tmp_path):
    # REGRESSION: _sync_canonical_stores referenced engine.store_canonical_copy
    # which did not exist, so assimilated components were never stored to F:/R:.
    from god_mode_continuous import GodModeContinuous
    from streaming_assimilation import StreamingAssimilationEngine
    root = _fixture(tmp_path)
    god = GodModeContinuous(roots=[str(root)], db_path=str(tmp_path / "iso3.db"),
                            enable_reconciliation_engine=False)
    god.engine._store_engine = StreamingAssimilationEngine(
        f_drive=str(tmp_path / "F"), r_drive=str(tmp_path / "R"), fast_mode=True)
    god.scan_all()
    god.engine.run_assimilation_cycle(max_components=3)
    god._sync_canonical_stores()
    fcanon = tmp_path / "F" / "canonical"
    rcanon = tmp_path / "R" / "canonical_encrypted"
    assert fcanon.exists() and any(p.is_file() for p in fcanon.rglob("*"))
    assert rcanon.exists() and any(p.is_file() for p in rcanon.rglob("*"))


def test_from_dict_tolerates_schema_drift():
    # REGRESSION: from_dict did blind cls(**d) and crashed on the canonical_path
    # field present in saved state, blocking load_state resume of the census.
    from god_mode_continuous import EstateComponent
    d = dict(id="x", path="p", name="n", category="code", subcategory="",
             file_type=".py", size=1, sha256="h", status="active",
             canonical_path="F:/x", unknown_future_field=123)
    comp = EstateComponent.from_dict(d)
    assert comp.id == "x"
    assert comp.canonical_path == "F:/x"
