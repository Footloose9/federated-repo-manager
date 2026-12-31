"""Blueprint Genesis — composite brain inside the one root brain.

Genesis lineage: the R025 root-brain application install and its recovery custody on R:.
The R025 manifests and state file are materialised under
``Brains/artifacts/blueprint_genesis/R025/``; the install binaries (exe/ico/png) and the
1.6 GB R: custody are left in place.
"""
from ._model import ArtifactSet, BrainSpec

BRAIN = BrainSpec(
    id="blueprint_genesis",
    name="Blueprint Genesis",
    role="genesis lineage — composite brain inside the one root",
    locations=(
        "C:/Users/iamhu/BlueprintGenesisRootBrain-R025",
        "R:/BlueprintGenesis",
        "R:/Blueprint_Genesis_Root_Recovery",
        "R:/ROOT_GENESIS_RECOVERY_STAGING_NONCANONICAL",
    ),
    repo_evidence=(
        "engine_state/estate_assimilation_manifest_batch2_genesis_recovery.json",
        "Knowledge/LIVING_BLUEPRINT_GENEALOGY_R150_20261218.md",
    ),
    artifact_sets=(
        ArtifactSet(
            source="C:/Users/iamhu/BlueprintGenesisRootBrain-R025",
            dest="R025",
            files=(
                "app.manifest",
                "R025_APPLICATION_CONFIG.json",
                "R025_COMPLETION_MARKER.json",
                "R025_INSTALLATION_OWNER.json",
                "R025_INSTALLATION_RECEIPT.json",
                "R025_INSTALLATION_TRANSACTION.json",
                "R025_RELEASE_MANIFEST.json",
                "R025_SOURCE_PROVENANCE.json",
                "state/R025_APP_STATE.json",
            ),
        ),
    ),
)
