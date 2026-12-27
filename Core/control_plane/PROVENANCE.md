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
