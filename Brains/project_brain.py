"""Project Brain — composite brain inside the one root brain.

Constituent-engineering lineage. Its custody stays where it is; the handoff documents
and the local shell state are the small authoritative set materialised under
``Brains/artifacts/project_brain/`` by ``Core.recomposition.brains``.
"""
from ._model import ArtifactSet, BrainSpec

BRAIN = BrainSpec(
    id="project_brain",
    name="Project Brain",
    role="constituent project-brain lineage — composite brain inside the one root",
    locations=(
        "C:/Users/iamhu/Documents/ChatGPT/Project Brain — Constituent Engineering",
        "C:/Users/iamhu/Documents/ProjectBrain",
        "C:/Users/iamhu/.project-brain",
    ),
    repo_evidence=(
        "engine_state/root_brain_catalog_batch1.json",
        "Knowledge/R281_ESTATE_ASSIMILATION_SCOPE_DRAFT_20261228.md",
    ),
    artifact_sets=(
        ArtifactSet(source="C:/Users/iamhu/Documents/ProjectBrain/handoffs", dest="handoffs"),
        ArtifactSet(
            source="C:/Users/iamhu/.project-brain",
            dest="state",
            # brain.sqlite there is an empty schema (0 rows in every table) and is left
            # in place; the JSON shell state is the readable part of this location.
            files=("PB_LOCAL_ALPHA_PRODUCT_STATE.json", "PB_LOCAL_ALPHA_SHELL_HEARTBEAT.json"),
        ),
    ),
)
