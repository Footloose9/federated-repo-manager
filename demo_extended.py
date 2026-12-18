#!/usr/bin/env python
"""Fabrica Ultima — Extended Demonstration.

Demonstrates Treasury (ledger), Mediator (conflict resolution), 
Scheduler (policies), and Registry (services).
"""

from datetime import datetime, timedelta
from Core.events import EventKind
from system import create_system
from Faculties.mediator import ResolutionMethod, ConflictStatus
from Faculties.scheduler import ScheduledWork
from Faculties.registry import ServiceRegistration, ServiceStatus


def demo_treasury(system):
    print("=" * 50)
    print("TREASURY DEMONSTRATION")
    print("=" * 50)
    
    # Credit accounts (implicitly creates them)
    system.treasury.credit("alice", 1000, "initial_deposit")
    system.treasury.credit("bob", 500, "initial_deposit")
    system.treasury.credit("carol", 0, "initial_deposit")
    print("Credited: alice(1000), bob(500), carol(0)")
    
    # Transfer
    system.treasury.transfer("alice", "bob", 200, "payment")
    print("Transferred 200 from alice to bob")
    
    # Credit/Debit
    system.treasury.credit("carol", 300, "bonus")
    system.treasury.debit("alice", 100, "fee")
    print("Credited 300 to carol, debited 100 from alice")
    
    # Show state
    state = system.treasury.all_accounts()
    print("\nFinal balances:")
    for name, balance in state.items():
        print(f"  {name}: {balance}")


def demo_mediator(system):
    print("\n" + "=" * 50)
    print("MEDIATOR DEMONSTRATION")
    print("=" * 50)
    
    # Register a conflict
    conflict = system.mediator.register_conflict(
        conflict_id="conflict_001",
        subject="resource_allocation",
        parties=["proposal_a", "proposal_b"],
        method=ResolutionMethod.STRONGER_EVIDENCE,
        metadata={"alice": "needs 60%", "bob": "needs 40%"}
    )
    print(f"Registered conflict: {conflict.conflict_id}")
    print(f"  Subject: {conflict.subject}")
    print(f"  Parties: {conflict.parties}")
    print(f"  Method: {conflict.method.value}")
    
    # Resolve the conflict
    resolution = system.mediator.resolve(
        conflict_id="conflict_001",
        winning_party="proposal_a",
        rationale="Stronger evidence provided by proposal_a",
        requires_human=False
    )
    print(f"\nResolution: {resolution.conflict_id}")
    print(f"  Resolved: {resolution.resolved}")
    print(f"  Winning party: {resolution.winning_party}")
    print(f"  Method used: {resolution.method_used.value}")
    print(f"  Rationale: {resolution.rationale}")
    print(f"  Requires human: {resolution.requires_human}")


def demo_scheduler(system):
    print("\n" + "=" * 50)
    print("SCHEDULER DEMONSTRATION")
    print("=" * 50)
    
    now = datetime.now()
    
    # Schedule work
    result1 = system.scheduler.schedule(
        work_id="audit_001",
        subject="daily_audit",
        when=now + timedelta(hours=1),
        priority=10,
        metadata={"scope": "full"}
    )
    print(f"Scheduled: {result1.work_id} at {result1.scheduled_for} (priority {10})")
    
    result2 = system.scheduler.schedule(
        work_id="health_check_001",
        subject="health_check",
        when=now + timedelta(minutes=30),
        priority=5,
        metadata={}
    )
    print(f"Scheduled: {result2.work_id} at {result2.scheduled_for} (priority {5})")
    
    result3 = system.scheduler.schedule(
        work_id="backup_001",
        subject="database_backup",
        when=now + timedelta(hours=6),
        priority=1,
        metadata={"type": "incremental"}
    )
    print(f"Scheduled: {result3.work_id} at {result3.scheduled_for} (priority {1})")
    
    # Get upcoming
    upcoming = system.scheduler.upcoming(limit=5)
    print(f"\nUpcoming work ({len(upcoming)}):")
    for work in upcoming:
        print(f"  {work.work_id}: {work.subject} at {work.scheduled_for} (priority {work.priority})")


def demo_registry(system):
    print("\n" + "=" * 50)
    print("REGISTRY DEMONSTRATION")
    print("=" * 50)
    
    # Register services
    reg1 = ServiceRegistration(
        service_id="db_primary",
        name="Primary Database",
        capabilities=["postgresql", "sql", "acid"],
        endpoint="postgres://localhost:5432/fabrica",
        metadata={"version": "15", "pool": 20}
    )
    reg2 = ServiceRegistration(
        service_id="cache_redis",
        name="Redis Cache",
        capabilities=["redis", "caching", "pubsub"],
        endpoint="redis://localhost:6379",
        metadata={"ttl": 300}
    )
    reg3 = ServiceRegistration(
        service_id="mq_rabbit",
        name="RabbitMQ",
        capabilities=["amqp", "messaging", "queues"],
        endpoint="rabbitmq://localhost:5672",
        metadata={"vhost": "fabrica"}
    )
    
    system.registry.register(reg1)
    system.registry.register(reg2)
    system.registry.register(reg3)
    print("Registered services: db_primary, cache_redis, mq_rabbit")
    
    # Heartbeat
    system.registry.heartbeat("db_primary", ServiceStatus.HEALTHY)
    system.registry.heartbeat("cache_redis", ServiceStatus.HEALTHY)
    system.registry.heartbeat("mq_rabbit", ServiceStatus.DEGRADED)
    print("Updated heartbeats: db_primary=HEALTHY, cache_redis=HEALTHY, mq_rabbit=DEGRADED")
    
    # Query
    db = system.registry.get("db_primary")
    print(f"\nDatabase service: {db.registration.endpoint}")
    print(f"Status: {db.status.value}")
    print(f"Capabilities: {db.registration.capabilities}")
    
    # Find by capability
    sql_services = system.registry.find_by_capability("sql")
    print(f"\nServices with 'sql' capability: {len(sql_services)}")
    for svc in sql_services:
        print(f"  {svc.registration.service_id}: {svc.status.value}")
    
    # Healthy services
    healthy = system.registry.healthy_services()
    print(f"\nHealthy services: {len(healthy)}")
    for svc in healthy:
        print(f"  {svc.registration.service_id}: {svc.registration.name}")


def main():
    print("=" * 70)
    print("FABRICA ULTIMA — EXTENDED FACULTY DEMONSTRATION")
    print("=" * 70)
    
    system = create_system()
    
    demo_treasury(system)
    demo_mediator(system)
    demo_scheduler(system)
    demo_registry(system)
    
    print("\n" + "=" * 70)
    print("ALL EXTENDED FACULTIES OPERATIONAL")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    exit(main())
