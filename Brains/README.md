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

## Woven into the one operating system

`engine_state/weave_build.py` reads `catalogs/<id>.json` (and only the catalogs: no Core
import, no live probing) and writes the brains into the one-OS weave
(`engine_state/fabrica_ultima_weave.json`):

- layer **L1B** "Composite brains inside the one root" (`thread_count` = 3);
- the block `composite_brains` — parent root `FABRICA_ULTIMA_M001`, per brain: id, name,
  role, module, catalog sha256, materialized count/bytes, custody locations;
- one `brain.*` thread per package module (`brain.project_brain`, …), `kind: "brain"`.

The catalogs are weave inputs (`Core.recomposition.weave.INPUT_FILES`), so a changed catalog
moves the weave digest and the projection refreshes. `Core.recomposition.brains.woven()`
compares the weave document with this registry and the catalog bytes on disk.

Consumers: `Core.recomposition.one_root` reads `BRAINS` so the one-root snapshot and these
modules cannot disagree (check `composite_brains_in_weave`); `Core.recomposition.brains`
materialises and verifies the artifacts and reports `woven()`; benchmark criteria
`composite_brains_consolidated` and `composite_brains_in_weave`, trace-gap rules G08 and G09,
and the steward actions `brains` (after `one_root`) and `weave` (first) grade it.
