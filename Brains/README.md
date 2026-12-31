# Brains — the composite brains inside the one root brain

Fabrica Ultima is the one sovereign root brain (declared by `Core/recomposition/one_root.py`
in `engine_state/one_root.json`). This package holds its **composite brains** as real modules
of the one tree; they are not separate roots.

| Module | Brain | Lineage |
|---|---|---|
| `project_brain.py` | Project Brain | constituent-engineering handoffs and local shell state |
| `blueprint_genesis.py` | Blueprint Genesis | R025 root-brain application manifests, recovery custody on R: |
| `root_brain_work.py` | Root Brain work | owner-local Root Brain work: local-first README, GitHub metadata export, soak summary |

Each module is a `BrainSpec` (`_model.py`): identity, the custody locations that hold the
lineage, and the small authoritative artifact set materialised here.

- `artifacts/<id>/` — verbatim copies (never moves) written by
  `python -B -m Core.recomposition brains --action run`; hashed per file.
- `catalogs/<id>.json` — the deterministic catalog: source path, sha256, bytes for every
  copy, plus the custody locations and any skipped files.

Custody stays where the estate keeps it (C:, F:, R:). The bulk — the ~533k-file Root Brain
work tree, the 1.6 GB Blueprint Genesis custody on R:, RootBrainLocalGit — is not copied.

Consumers: `Core.recomposition.one_root` reads `BRAINS` so the one-root snapshot and these
modules cannot disagree; `Core.recomposition.brains` materialises and verifies the artifacts;
benchmark criterion `composite_brains_consolidated`, trace-gap rule G08 and the steward
action `brains` (after `one_root`) grade it.
