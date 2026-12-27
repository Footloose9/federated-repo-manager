import _test_state  # noqa: F401  R231: isolate engine_state in tests
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from Core.content_store import ContentStore
from Core.events import EventBus

from Core import autonomous_integration as ai
import god_mode as gm

def test_same_named_donor_remains_census_only(tmp_path):
    clean=tmp_path/"clean"
    donor=tmp_path/"quarantine"
    clean.mkdir();donor.mkdir()
    a=clean/"module.py";b=donor/"module.py"
    a.write_text("def actual(): return 1\n")
    b.write_text("raise RuntimeError('DONOR MUST NOT RUN')\ndef actual(): return 2\n")
    scanner=ai.EstateScanner([str(clean),str(donor)])
    scanner.scan()
    assert len(scanner.components)==2
    extractor=ai.CapabilityExtractor(scanner,source_roots=[clean])
    projected=extractor.extract_all()
    assert set(projected)=={str(a)}
    assert extractor.reference_paths=={str(b)}
    assert scanner.components[str(a)].content_hash!=scanner.components[str(b)].content_hash
    assert scanner.coverage["body_dispositions"]["descriptor_observed"]==2

def test_engine_scope_is_installed_source_not_estate_roots(tmp_path):
    donor=tmp_path/"autonomous_integration.py"
    donor.write_text("def donor(): return 1\n")
    engine=ai.AutonomousReconciliationEngine([str(tmp_path)],EventBus(),ledger_path=str(tmp_path/"ledger.jsonl"))
    engine.scanner.scan()
    assert str(donor) in engine.scanner.components
    assert str(donor) not in engine.extractor.extract_all()
    assert engine.extractor.reference_paths=={str(donor)}
    assert engine.get_status()["reference_descriptors"]==1
    # Scope follows actual module location, not a fixed machine path.
    assert Path(ai.__file__).resolve().parent in engine.extractor.source_roots

def make_god():
    g=object.__new__(gm.GodMode)
    g.state=gm.GodModeState()
    return g

def test_quarantine_verifies_without_republishing(tmp_path):
    source=ContentStore(tmp_path/"donor_store")
    for i in range(12):
        f=tmp_path/f"fixture{i}.txt"
        f.write_text(f"reference {i}")
        source.put(f)
    g=make_god()
    g.quarantine_store=source
    g.quarantine_root=str(source.root)
    def forbidden(*args):raise AssertionError("donor republished into clean content store")
    g.content_store=SimpleNamespace(put=forbidden)
    g.assimilate_quarantine()
    assert g.state.quarantine_blobs_indexed==12
    assert not g.state.errors
    g.assimilate_quarantine(max_blobs=2)
    assert g.state.quarantine_blobs_indexed==2

def test_reference_mismatch_is_reported_not_imported(tmp_path):
    source=ContentStore(tmp_path/"donor")
    f=tmp_path/"payload";f.write_text("original")
    key=source.put(f)
    source.path_for(key).write_text("altered")
    g=make_god();g.quarantine_store=source;g.quarantine_root=str(source.root)
    g.content_store=SimpleNamespace(put=lambda p:pytest.fail("republish"))
    g.assimilate_quarantine()
    assert g.state.quarantine_blobs_indexed==0 and len(g.state.errors)==1

def test_default_full_sequence_does_not_duplicate_census():
    g=make_god()
    seen=[]
    for name in ("bootstrap","assimilate_knowledge","run_reconciliation_cycle","achieve_self_actualization","save_state","print_status"):
        setattr(g,name,lambda name=name:seen.append(name))
    g.assimilate_quarantine=lambda **kw:seen.append(("review",kw))
    g.run_full_assimilation()
    assert seen==["bootstrap","assimilate_knowledge","run_reconciliation_cycle","achieve_self_actualization","run_reconciliation_cycle","save_state","print_status"]
    seen.clear()
    g.run_full_assimilation(review_quarantine=True)
    assert ("review",{"max_quarantine_blobs":None}) in seen
    seen.clear()
    g.run_full_assimilation(max_quarantine_blobs=3)
    assert ("review",{"max_quarantine_blobs":3}) in seen

def test_actualization_queries_all_distinct_capability_pairs():
    names=[f"cap_{i}" for i in range(12)]
    seen=[]
    math=SimpleNamespace(_capability_registry=SimpleNamespace(capabilities={n:n for n in names}),
        create_excelsior_system=lambda caps:(object(),object()),converge_transfer=lambda *a:{},
        discover_transfer_path=lambda a,b:seen.append((a,b)),synthesize=lambda ids:[])
    g=make_god();g.system=SimpleNamespace(mathematics=math)
    g.achieve_self_actualization()
    assert set(seen)=={(a,b) for a in names for b in names if a!=b}
    assert len(seen)==132 and not g.state.errors

def test_default_operational_roots_exclude_historical_estate():
    with patch.object(gm.signal,"signal"):
        assert gm.GodMode().estate_roots==gm.DEFAULT_ESTATE_ROOTS
        assert gm.GodMode(estate_roots=[]).estate_roots==[]
        assert gm.GodMode(estate_roots=gm.EXTENDED_ESTATE_ROOTS).estate_roots==gm.EXTENDED_ESTATE_ROOTS
