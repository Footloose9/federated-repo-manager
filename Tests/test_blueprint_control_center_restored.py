import unittest

from Core.control_plane.blueprint_control_center import build_blueprint_genesis_control_center


class BlueprintControlCenterTests(unittest.TestCase):
    def root(self):
        return {
            "schema": "PB_PRIVATE_ROOT_PORTFOLIO_MODEL_V25",
            "status": "ACTIVE_CURRENT_PROJECTION",
            "model_id": "ROOT:25",
            "root_brain": {"brain_instance_id": "PB_INSTANCE:BLUEPRINT_GENESIS:001"},
            "operational_control_plane": {"source_of_truth": "LOCAL_PROJECT_BRAIN_RUNTIME"},
            "currentness": {
                "observed_main_ref": "main@abc",
                "checkpoint_ref": "CHECKPOINT:ROOT",
            },
            "managed_projects": [
                {
                    "project_id": "PB_PROJECT:PROJECT_BRAIN_PLATFORM:001",
                    "project_role": "PLATFORM",
                    "relation_to_root": "MANAGED_PROJECT",
                    "state": "ACTIVE",
                },
                {
                    "project_id": "PB_PROJECT:HYPERFABRIC_EVOLUTION:001",
                    "project_role": "DOMAIN",
                    "relation_to_root": "MANAGED_PROJECT",
                    "state": "ACTIVE",
                },
            ],
        }

    def catalog(self):
        return {
            "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
            "status": "ACTIVE_CURRENT_PROJECTION",
            "observed_main_ref": "main@abc",
            "source_state_ref": "SOURCE:1",
            "work_records": [
                {
                    "work_id": "W:LOW",
                    "title": "Lower",
                    "domain_id": "PROJECT_BRAIN_PLATFORM",
                    "managed_project_ref": "PB_PROJECT:PROJECT_BRAIN_PLATFORM:001",
                    "readiness": "READY",
                    "dependency_state": "SATISFIED",
                    "occupation_state": "FREE",
                    "authority_state": "ALLOW",
                    "authority_refs": ["AUTH:1"],
                    "collision_scope": ["SCOPE:LOW"],
                    "blocker_scope": [],
                    "selection_vector": {"dimensions": ["priority"], "values": [10]},
                    "service_function": "IMPLEMENTATION",
                },
                {
                    "work_id": "W:HIGH",
                    "title": "Higher",
                    "domain_id": "BLUEPRINT_GENESIS_ROOT",
                    "managed_project_ref": "PB_INSTANCE:BLUEPRINT_GENESIS:001",
                    "readiness": "READY",
                    "dependency_state": "SATISFIED",
                    "occupation_state": "FREE",
                    "authority_state": "ALLOW",
                    "authority_refs": ["AUTH:2"],
                    "collision_scope": ["SCOPE:HIGH"],
                    "blocker_scope": [],
                    "selection_vector": {"dimensions": ["priority"], "values": [20]},
                    "service_function": "IMPLEMENTATION",
                },
                {
                    "work_id": "W:BLOCKED",
                    "title": "Blocked",
                    "domain_id": "PROJECT_BRAIN_PLATFORM",
                    "readiness": "BLOCKED",
                    "dependency_state": "BLOCKED",
                    "occupation_state": "FREE",
                    "authority_state": "ALLOW",
                    "authority_refs": ["AUTH:3"],
                    "collision_scope": ["SCOPE:B"],
                    "blocker_scope": ["BLOCKER:1"],
                    "depends_on": ["W:HIGH"],
                    "selection_vector": {"dimensions": ["priority"], "values": [30]},
                },
            ],
        }

    def runtime(self):
        return {
            "runtime_status": "CURRENT",
            "current_runtime_epoch_ref": "PB_RUNTIME_EPOCH_CURRENT:1",
            "scheduler_observation_ref": "PB_CURRENT_SCHEDULER_OBSERVATION:1",
            "limitations": ["LIMIT:1"],
        }

    def test_exposes_root_operational_surfaces_without_authority(self):
        out = build_blueprint_genesis_control_center(
            root_portfolio=self.root(),
            ready_work_catalog=self.catalog(),
            runtime_health=self.runtime(),
            human_gates=[
                {
                    "gate_id": "GATE:1",
                    "reason": "AUTHORITY",
                    "state": "OPEN",
                    "source_refs": ["SRC:GATE"],
                }
            ],
            stale_leases=[
                {
                    "lease_id": "LEASE:STALE",
                    "task_id": "TASK:1",
                    "lease_status": "STALE",
                    "liveness_state": "ORPHANED_UNBOUNDED",
                    "checkpoint_ref": "CHECKPOINT:1",
                }
            ],
        )
        self.assertEqual(out["status"], "PASS")
        self.assertEqual([row["work_id"] for row in out["ready_work"]], ["W:HIGH", "W:LOW"])
        self.assertEqual(out["blockers"][0]["work_id"], "W:BLOCKED")
        self.assertEqual(out["human_gates"][0]["gate_id"], "GATE:1")
        self.assertEqual(out["stale_leases"][0]["lease_id"], "LEASE:STALE")
        self.assertFalse(out["authority_boundaries"]["visibility_grants_authority"])
        self.assertFalse(out["authority_boundaries"]["cross_project_mutation_authority"])
        self.assertFalse(out["mutation_performed"])

    def test_project_detail_is_withheld_without_compartment_projection(self):
        out = build_blueprint_genesis_control_center(
            root_portfolio=self.root(),
            ready_work_catalog=self.catalog(),
            runtime_health=self.runtime(),
        )
        self.assertEqual(
            out["project_details"]["PB_PROJECT:HYPERFABRIC_EVOLUTION:001"]["status"],
            "WITHHELD",
        )

    def test_project_detail_requires_scope_and_provenance(self):
        out = build_blueprint_genesis_control_center(
            root_portfolio=self.root(),
            ready_work_catalog=self.catalog(),
            runtime_health=self.runtime(),
            project_detail_projections={
                "PB_PROJECT:HYPERFABRIC_EVOLUTION:001": {
                    "projection_status": "ALLOWED",
                    "compartment_scope_ref": "SCOPE:HF",
                    "provenance_refs": ["HF:STATE:1"],
                    "detail": {"status": "HEALTHY", "private_secret": "not-filtered-by-model"},
                }
            },
        )
        detail = out["project_details"]["PB_PROJECT:HYPERFABRIC_EVOLUTION:001"]
        self.assertEqual(detail["status"], "VISIBLE")
        self.assertEqual(detail["compartment_scope_ref"], "SCOPE:HF")
        self.assertEqual(detail["provenance_refs"], ["HF:STATE:1"])

    def test_allowed_projection_missing_provenance_fails_closed(self):
        out = build_blueprint_genesis_control_center(
            root_portfolio=self.root(),
            ready_work_catalog=self.catalog(),
            runtime_health=self.runtime(),
            project_detail_projections={
                "PB_PROJECT:HYPERFABRIC_EVOLUTION:001": {
                    "projection_status": "ALLOWED",
                    "compartment_scope_ref": "SCOPE:HF",
                    "provenance_refs": [],
                    "detail": {"status": "HEALTHY"},
                }
            },
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "PROJECT_DETAIL_PROVENANCE_OR_SCOPE_REQUIRED")

    def test_stale_root_projection_fails_closed(self):
        root = self.root()
        root["status"] = "STALE"
        out = build_blueprint_genesis_control_center(
            root_portfolio=root,
            ready_work_catalog=self.catalog(),
            runtime_health=self.runtime(),
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "ROOT_PORTFOLIO_NOT_CURRENT")

    def test_runtime_currentness_refs_are_required(self):
        runtime = self.runtime()
        runtime["scheduler_observation_ref"] = ""
        out = build_blueprint_genesis_control_center(
            root_portfolio=self.root(),
            ready_work_catalog=self.catalog(),
            runtime_health=runtime,
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "RUNTIME_HEALTH_FIELDS_REQUIRED")


if __name__ == "__main__":
    unittest.main()
