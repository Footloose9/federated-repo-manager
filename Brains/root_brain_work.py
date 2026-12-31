"""Root Brain work — composite brain inside the one root brain.

Owner-local Root Brain work lineage. The bulk (the ~533k-file ``Root Brain/work`` tree
and the 135 MB ``RootBrainLocalGit``) stays in custody; materialised here are the local
first README, the GitHub metadata export for soho-brain, and the soak summary that the
work tree wrote at its root.
"""
from ._model import ArtifactSet, BrainSpec

BRAIN = BrainSpec(
    id="root_brain_work",
    name="Root Brain work",
    role="owner-local Root Brain work lineage — composite brain inside the one root",
    locations=(
        "C:/Users/iamhu/Documents/ChatGPT/Root Brain",
        "C:/Users/iamhu/Documents/RootBrainLocalGit",
    ),
    repo_evidence=(
        "engine_state/estate_assimilation_manifest_batch1_root_brain.json",
        "engine_state/root_brain_catalog_batch1.json",
    ),
    artifact_sets=(
        ArtifactSet(source="C:/Users/iamhu/Documents/RootBrainLocalGit/README_LOCAL_FIRST.md", dest="."),
        ArtifactSet(
            source="C:/Users/iamhu/Documents/RootBrainLocalGit/github_metadata_export",
            dest="github_metadata_export",
        ),
        ArtifactSet(
            source="C:/Users/iamhu/Documents/ChatGPT/Root Brain/work",
            dest="work",
            files=("soak_summary.json", "soak_pulse.jsonl"),
        ),
    ),
)
