# Control-plane restoration provenance

The Blueprint Genesis control-center read model was restored from the
authoritative `ROOT_NATIVE_CONTINUITY_R001_20261106` candidate release and
matches the earlier Fabrica Ultima raw-material catalog entry byte for byte.

| Item | Value |
| --- | --- |
| Source module | `candidate-release/project-brain-mcp/114726535615584c/src/product/blueprint_control_center.py` |
| Source module SHA-256 | `d7776a599067ee6d63d9459440f61befb145e070968b1dddf9fe71e3d16fedf5` |
| Catalog entry | `Knowledge/raw_material/raw_blueprint_control_center.py_261225.json` |
| Catalog hash | `d7776a599067ee6d` |
| Source tests | `candidate-release/project-brain-mcp/114726535615584c/tests/product/test_blueprint_control_center.py` |
| Restored test | `Tests/test_blueprint_control_center_restored.py` |

The module has no third-party imports and exposes only a visibility read model:
`authority_effect` is `NONE`, `mutation_performed` is `False`, and project
detail remains compartment-gated by the source contract.

## Epistemic integrity projection

| Item | Value |
| --- | --- |
| Source module | `candidate-release/project-brain-mcp/114726535615584c/src/core/epistemic_integrity.py` |
| Source module SHA-256 | `20439acefed79067ceab817817b541651548ed3d6b83b4abf9d8e17c66030cbb` |
| Catalog entry | `Knowledge/raw_material/raw_epistemic_integrity.py_261225.json` |
| Catalog hash | `20439acefed79067` |
| Source tests | `candidate-release/project-brain-mcp/114726535615584c/tests/core/test_epistemic_integrity.py` |
| Restored test | `Tests/test_epistemic_integrity_restored.py` |

This deterministic projection validates analysis traces only. It returns
`authority_effect` `NONE` and `control_plane_effect` `ANALYSIS_ONLY`, and it
never decides truth, belief, or preferred ideology.


## F-09 quarantine chain

The candidate quarantine chain is the eight-module closure rooted at
`candidate_quarantine.py`: failure discovery, transition assurance, trace-gap
hashing, evidence custody, capability convergence, durable learning continuity,
root-cause/effect projection and state synthesis.  The two modules that do not
appear in that closure (`portfolio_intent_liveness`, `resource_fabric`) were
removed rather than carried without tests.  Candidate `src.core.*` imports were
rewritten to `Core.control_plane.*`; the only store-layer import needed was the
pure `canonical_json` serializer, mirrored at `Core/control_plane/canonical_json.py`.
The relocated files remain evidence and analysis only (`authority_effect` NONE,
no candidate execution, no Store access).

| Module | Source SHA-256 (raw bytes) | Relocated SHA-256 | Source test | Restored test |
| --- | --- | --- | --- | --- |
| `candidate_quarantine` | `8118d567908ae2f936d5c7067ad85b87a24e9cbf4bf725ae1e079e8de24035ae` | `b71adafe34e8ca1a9688ecb985e6a9c37cb5c3c94fc6b957c1cb14d507feef4e` | `tests/core/test_candidate_quarantine.py` | `Tests/test_pb_candidate_quarantine_restored.py` |
| `capability_convergence` | `617a97057444e9ebdab4dc07cd8e782181237885fbe92a472f0cd56c7e7c91e2` | `617a97057444e9ebdab4dc07cd8e782181237885fbe92a472f0cd56c7e7c91e2` | `tests/core/test_capability_convergence.py` | `Tests/test_pb_capability_convergence_restored.py` |
| `durable_learning_continuity` | `107c973c3ab0f8d6e766f797687d6ea2c60414e5eea4152cf344cec27560399a` | `107c973c3ab0f8d6e766f797687d6ea2c60414e5eea4152cf344cec27560399a` | `tests/core/test_durable_learning_continuity_r024.py` | `Tests/test_pb_durable_learning_continuity_restored.py` |
| `evidence_custody` | `af9e7855573a0e1b4f9f1d3f65db9861c81589edc99914b2f427a779b2aeb59e` | `af9e7855573a0e1b4f9f1d3f65db9861c81589edc99914b2f427a779b2aeb59e` | `tests/core/test_evidence_custody.py` | `Tests/test_pb_evidence_custody_restored.py` |
| `root_cause_effect_projection` | `6671cbf2c91b08cb57b796a35db3014340f8a1e3875f4682a27bfc900fb646f7` | `05ff29bdd5e77183613444b8f6cfa961932dc5f50bd4b5868b2a818d9bccae74` | `tests/core/test_root_cause_effect_projection.py` | `Tests/test_pb_root_cause_effect_projection_restored.py` |
| `state_synthesis` | `b6a6189dc5706531d921889e8249e9a106e55f015cc867cfbbb5ced4228133a3` | `b6a6189dc5706531d921889e8249e9a106e55f015cc867cfbbb5ced4228133a3` | `tests/core/test_state_synthesis.py` | `Tests/test_pb_state_synthesis_restored.py` |
| `trace_gap` | `a63ab754e3c80dab13e08fbaf0b6a88fa303680521f74528bfd5c5682e875bae` | `6a4bbf1020302153201e257b6f697d2e6bb00c551ba18886067d9a2d7c8a72e6` | `tests/core/test_trace_gap.py` | `Tests/test_pb_trace_gap_restored.py` |
| `resource_fabric` | `63725c0ed04de27794b0e328f37768d43a2d2a7a9fb3359746fb7fb9b634aaad` | `63725c0ed04de27794b0e328f37768d43a2d2a7a9fb3359746fb7fb9b634aaad` | `tests/core/test_warehouse_resource_fabric.py` (not copied; other deps) | `-` |
| `portfolio_intent_liveness` | `84eac8a54e4edb0f1f7c9fe4642ae63dac88d5d49d5fd71c62ef2082a7b66cc2` | `84eac8a54e4edb0f1f7c9fe4642ae63dac88d5d49d5fd71c62ef2082a7b66cc2` | `tests/core/test_portfolio_intent_liveness.py` | `Tests/test_pb_portfolio_intent_liveness_restored.py` |
| `transition_assurance` | `13e2b4db236e141e8730ce42d35a5b29731055a614c9e30f5d352d8e1f8c3508` | `f9a5b1a5c175f5e2ef8d3c3379caa589baea9fb02f8d1b53b0b4ffe22224d179` | `tests/core/test_transition_assurance.py` | `Tests/test_pb_transition_assurance_restored.py` |

`Core/control_plane/candidate_admission.py` is new Fabrica Ultima code, not a
candidate copy.  It reads the verified quarantine evidence and admits only a
unique current tip in `PROMOTABLE`, `PROMOTED` or `CONVERGED`; missing,
failed, superseded, ambiguous or tampered evidence denies.  `Core/effect_guard.py`
evaluates that admission itself for `execute.legacy_code` and
`apply.restoration_to_live` before asking the witness engine, so candidate
execution or restoration without reviewed evidence fails closed.  Tested by
`Tests/test_candidate_admission.py`.  The candidate fixture
`tests/fixtures/transition_assurance_historical_watcher.json` is copied to
`fixtures/` unchanged for the restored historical-watcher test.
