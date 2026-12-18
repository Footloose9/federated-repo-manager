"""Tests for Registry faculty."""
import unittest
from datetime import datetime
from Core.events import Event, EventKind, EventBus
from Faculties.registry import (
    Registry, ServiceRegistration, ServiceRecord, ServiceStatus, create_registry
)


class TestRegistry(unittest.TestCase):
    """Registry contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.registry = create_registry(self.bus)

    def test_register(self):
        reg = ServiceRegistration("svc1", "Service One", ["read", "write"])
        record = self.registry.register(reg)
        self.assertEqual(record.registration.service_id, "svc1")
        self.assertEqual(record.registration.name, "Service One")
        self.assertEqual(record.registration.capabilities, ["read", "write"])
        self.assertEqual(record.status, ServiceStatus.UNKNOWN)

    def test_unregister(self):
        reg = ServiceRegistration("svc1", "Service One", ["read"])
        self.registry.register(reg)
        result = self.registry.unregister("svc1")
        self.assertTrue(result)
        self.assertIsNone(self.registry.get("svc1"))

        # Unregister non-existent
        result = self.registry.unregister("nonexistent")
        self.assertFalse(result)

    def test_heartbeat(self):
        reg = ServiceRegistration("svc1", "Service One", ["read"])
        self.registry.register(reg)

        record = self.registry.heartbeat("svc1", ServiceStatus.HEALTHY)
        self.assertIsNotNone(record)
        self.assertEqual(record.status, ServiceStatus.HEALTHY)
        self.assertIsNotNone(record.last_heartbeat)

    def test_check(self):
        reg = ServiceRegistration("svc1", "Service One", ["read"])
        self.registry.register(reg)

        record = self.registry.check("svc1", ServiceStatus.DEGRADED)
        self.assertIsNotNone(record)
        self.assertEqual(record.status, ServiceStatus.DEGRADED)
        self.assertIsNotNone(record.last_check)

    def test_find_by_capability(self):
        reg1 = ServiceRegistration("svc1", "Service One", ["read", "write"])
        reg2 = ServiceRegistration("svc2", "Service Two", ["read"])
        reg3 = ServiceRegistration("svc3", "Service Three", ["delete"])
        self.registry.register(reg1)
        self.registry.register(reg2)
        self.registry.register(reg3)

        results = self.registry.find_by_capability("read")
        self.assertEqual(len(results), 2)
        self.assertEqual({r.registration.service_id for r in results}, {"svc1", "svc2"})

        results = self.registry.find_by_capability("delete")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].registration.service_id, "svc3")

    def test_find_healthy(self):
        reg1 = ServiceRegistration("svc1", "Service One", ["read"])
        reg2 = ServiceRegistration("svc2", "Service Two", ["read"])
        self.registry.register(reg1)
        self.registry.register(reg2)

        self.registry.heartbeat("svc1", ServiceStatus.HEALTHY)
        self.registry.heartbeat("svc2", ServiceStatus.UNHEALTHY)

        healthy = self.registry.find_healthy("read")
        self.assertEqual(len(healthy), 1)
        self.assertEqual(healthy[0].registration.service_id, "svc1")

    def test_all_services(self):
        self.registry.register(ServiceRegistration("svc1", "One", ["a"]))
        self.registry.register(ServiceRegistration("svc2", "Two", ["b"]))
        all_svc = self.registry.all_services()
        self.assertEqual(len(all_svc), 2)

    def test_healthy_services(self):
        reg1 = ServiceRegistration("svc1", "One", ["a"])
        reg2 = ServiceRegistration("svc2", "Two", ["b"])
        self.registry.register(reg1)
        self.registry.register(reg2)
        self.registry.heartbeat("svc1", ServiceStatus.HEALTHY)
        self.registry.heartbeat("svc2", ServiceStatus.DEGRADED)

        healthy = self.registry.healthy_services()
        self.assertEqual(len(healthy), 1)
        self.assertEqual(healthy[0].registration.service_id, "svc1")

    def test_capability_index_updated_on_unregister(self):
        reg1 = ServiceRegistration("svc1", "One", ["read"])
        reg2 = ServiceRegistration("svc2", "Two", ["read"])
        self.registry.register(reg1)
        self.registry.register(reg2)

        self.registry.unregister("svc1")
        results = self.registry.find_by_capability("read")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].registration.service_id, "svc2")


if __name__ == "__main__":
    unittest.main()
