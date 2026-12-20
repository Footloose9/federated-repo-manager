"""Registry — service discovery and capability registry.

Maintains a registry of available capabilities, services, and their
health status. Does not execute services — only registers, discovers,
and reports. No authority over services — only to track availability.
"""
from dataclasses import dataclass
from typing import Any
from enum import Enum
from datetime import datetime
from Core.events import Event, EventKind, EventBus, Capability


class ServiceStatus(Enum):
    """Health status of a registered service."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ServiceRegistration:
    """A registered service or capability."""
    service_id: str
    name: str
    capabilities: list[str]  # What this service can do
    endpoint: str | None = None
    metadata: dict | None = None
    registered_at: datetime = None

    def __post_init__(self):
        if self.registered_at is None:
            object.__setattr__(self, 'registered_at', datetime.now())


@dataclass(frozen=True, slots=True)
class ServiceRecord:
    """Runtime record of a service."""
    registration: ServiceRegistration
    status: ServiceStatus
    last_heartbeat: datetime | None = None
    last_check: datetime | None = None
    metadata: dict | None = None


class Registry:
    """Service discovery and capability registry faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._services: dict[str, ServiceRecord] = {}  # service_id -> ServiceRecord
        self._capability_index: dict[str, set[str]] = {}  # capability -> set of service_ids


    def observe_local_inference(self, *, transport_timeout=None):
        """Observe the incumbent local provider without loading or invoking a model.

        Tags and residency are separate observations; matching before/after
        samples narrow, but do not eliminate, the non-atomic observation window.
        Provider allocation estimates are not independent dedicated VRAM.
        """
        import http.client
        import json
        import ctypes as C
        import ctypes.wintypes as W
        from Core.semantics import Observation
        from datetime import timezone

        def request(path, body=None):
            conn = http.client.HTTPConnection("127.0.0.1", 11434,
                                              timeout=transport_timeout)
            try:
                conn.request("GET" if body is None else "POST", path,
                             body=None if body is None else json.dumps(body),
                             headers={"Content-Type": "application/json"})
                response = conn.getresponse()
                if response.status != 200:
                    raise RuntimeError("Local provider HTTP " + str(response.status))
                value = json.loads(response.read())
                if type(value) is not dict:
                    raise ValueError("Expected provider object")
                return value
            finally:
                conn.close()

        def model_rows(path, fields):
            rows = request(path).get("models")
            if type(rows) is not list:
                raise ValueError("Provider model list unavailable")
            result = {}
            for row in rows:
                name = row.get("name") or row.get("model")
                if type(name) is not str or not name or name in result:
                    raise ValueError("Ambiguous provider model identity")
                result[name] = {field: row.get(field) for field in fields}
            return result

        def positive_int(value):
            return value if type(value) is int and value > 0 else None

        def windows_memory():
            # Assimilated from the recovered native Windows observer:
            # physical availability and commit are separate, overlapping
            # constraints. No static model-size-based free-memory prediction.
            class MEM(C.Structure):
                _fields_ = [("length", W.DWORD), ("load", W.DWORD)] + [
                    (name, C.c_ulonglong) for name in
                    ("total", "available", "page_total", "page_available",
                     "virtual_total", "virtual_available", "extended")]
            class PERF(C.Structure):
                _fields_ = [("cb", W.DWORD)] + [
                    (name, C.c_size_t) for name in
                    ("commit_total", "commit_limit", "commit_peak",
                     "physical_total", "physical_available", "system_cache",
                     "kernel_total", "kernel_paged", "kernel_nonpaged", "page_size")
                ] + [(name, W.DWORD) for name in
                     ("handles", "processes", "threads")]
            kernel = C.WinDLL("kernel32", use_last_error=True)
            psapi = C.WinDLL("psapi", use_last_error=True)
            kernel.GlobalMemoryStatusEx.argtypes = [C.POINTER(MEM)]
            kernel.GlobalMemoryStatusEx.restype = W.BOOL
            psapi.GetPerformanceInfo.argtypes = [C.POINTER(PERF), W.DWORD]
            psapi.GetPerformanceInfo.restype = W.BOOL
            kernel.CreateMemoryResourceNotification.argtypes = [C.c_int]
            kernel.CreateMemoryResourceNotification.restype = W.HANDLE
            kernel.QueryMemoryResourceNotification.argtypes = [W.HANDLE, C.POINTER(W.BOOL)]
            kernel.QueryMemoryResourceNotification.restype = W.BOOL
            kernel.CloseHandle.argtypes = [W.HANDLE]
            kernel.CloseHandle.restype = W.BOOL
            mem, perf, low = MEM(), PERF(), W.BOOL()
            mem.length, perf.cb = C.sizeof(mem), C.sizeof(perf)
            handle = kernel.CreateMemoryResourceNotification(0)
            if not handle:
                raise OSError("Windows memory notification unavailable")
            try:
                if not (kernel.GlobalMemoryStatusEx(C.byref(mem)) and
                        psapi.GetPerformanceInfo(C.byref(perf), C.sizeof(perf)) and
                        kernel.QueryMemoryResourceNotification(handle, C.byref(low))):
                    raise OSError("Windows memory readback unavailable")
                return {
                    "physical_total_bytes": int(mem.total),
                    "physical_available_bytes": int(mem.available),
                    "commit_available_bytes": max(0, int(
                        (perf.commit_limit - perf.commit_total) * perf.page_size)),
                    "commit_limit_bytes": int(perf.commit_limit * perf.page_size),
                    "low_memory_notification": bool(low.value),
                }
            finally:
                kernel.CloseHandle(handle)

        begin = datetime.now(timezone.utc).isoformat()
        errors = {}
        tags, resident, details = {}, {}, {}
        stable = False
        tag_fields = ("digest", "size")
        resident_fields = ("digest", "size", "size_vram", "context_length")
        try:
            tags = model_rows("/api/tags", tag_fields)
            resident = model_rows("/api/ps", resident_fields)
            # Metadata retrieval is not a generation request. Do not query
            # historical profiles, infer capability from a name, or load a tag.
            for name, row in resident.items():
                if not row["digest"] or tags.get(name, {}).get("digest") != row["digest"]:
                    continue
                try:
                    info = request("/api/show", {"model": name})
                    meta = info.get("model_info") or {}
                    architecture = meta.get("general.architecture")
                    capabilities = info.get("capabilities")
                    details[name] = {
                        "architecture": architecture if type(architecture) is str else None,
                        "native_context": positive_int(meta.get(
                            str(architecture) + ".context_length")),
                        "capabilities": sorted(set(capabilities))
                            if type(capabilities) is list and
                            all(type(c) is str for c in capabilities) else None,
                    }
                except Exception as exc:
                    errors[name] = type(exc).__name__ + ": " + str(exc)
            stable = (tags == model_rows("/api/tags", tag_fields) and
                      resident == model_rows("/api/ps", resident_fields))
        except Exception as exc:
            errors["provider"] = type(exc).__name__ + ": " + str(exc)
        try:
            memory = windows_memory()
        except Exception as exc:
            memory = None
            errors["host_memory"] = type(exc).__name__ + ": " + str(exc)
        rows = []
        for name in sorted(set(tags) | set(resident)):
            tag, loaded = tags.get(name), resident.get(name)
            joined = bool(tag and loaded and tag["digest"] and
                          tag["digest"] == loaded["digest"])
            rows.append({"name": name, "installed": tag is not None,
                         "digest": tag["digest"] if tag else loaded["digest"],
                         "stored_bytes": tag["size"] if tag else None,
                         "resident": joined,
                         "resident_identity_conflict": loaded is not None and not joined,
                         "resident_context": positive_int(loaded["context_length"])
                             if joined else None,
                         "provider_allocation_bytes": loaded["size"] if joined else None,
                         "provider_gpu_allocation_bytes": loaded["size_vram"]
                             if joined else None,
                         **details.get(name, {"architecture": None,
                                             "native_context": None,
                                             "capabilities": None})})
        observation = Observation("local_inference_resources:ollama",
            {"contract": "local_inference_resource_observation_v1",
             "provider_snapshot_stable": stable, "models": rows,
             "host_memory": memory,
             "allocation_semantics": "provider estimates; not additive to host RAM or commit"},
            source="Windows native memory APIs and local Ollama metadata",
            reporting={"begin_utc": begin, "end_utc": datetime.now(timezone.utc).isoformat(),
                       "errors": errors})
        self._bus.publish(Event(kind=EventKind.OBSERVED, subject=observation.subject,
            payload={"material_fingerprint": observation.material_fingerprint,
                     "provider_snapshot_stable": stable}, source_faculty="registry"))
        return observation


    def generate_resident(self, model, prompt, *, selected_observation,
                          required_context, think=None, transport_timeout=None, response_format=None):
        """Local generation through an already observed resident route.

        No tool dispatch, launch/replacement request, automatic retry or
        authority effect. Caller-provided model output remains an assertion.
        The existing allocated context is preserved, not reduced to a floor.
        """
        import http.client
        import json
        from Core.semantics import Observation
        from datetime import timezone
        if not isinstance(selected_observation, Observation) or (
            selected_observation.subject != "local_inference_resources:ollama"):
            raise TypeError("Native inference resource observation required")
        if type(prompt) is not str or not prompt.strip():
            raise ValueError("Nonempty explicit inference input required")
        if type(required_context) is not int or required_context <= 0:
            raise ValueError("Positive requested context required")
        if think is not None and type(think) is not bool:
            raise TypeError("Optional thinking preference must be boolean")
        requested = max(65536, required_context)
        def compatible(obs):
            d=obs.material
            if not d.get("provider_snapshot_stable"):
                raise RuntimeError("Provider observation changed or unavailable")
            m=d.get("host_memory")
            if not m or m.get("low_memory_notification") is not False or min(
                m.get("physical_available_bytes",0),m.get("commit_available_bytes",0))<=0:
                raise RuntimeError("Current host memory observation unavailable or pressured")
            rows=[x for x in d["models"] if x["name"]==model]
            if len(rows)!=1:
                raise RuntimeError("Model not uniquely identified")
            row=rows[0]
            if (not row.get("resident") or row.get("resident_identity_conflict") or
                "completion" not in (row.get("capabilities") or []) or
                (row.get("native_context") or 0)<requested or
                (row.get("resident_context") or 0)<requested):
                raise RuntimeError("Existing route cannot satisfy the requested context")
            return row
        chosen=compatible(selected_observation)
        before=self.observe_local_inference(transport_timeout=transport_timeout)
        actual=compatible(before)
        if (chosen["digest"],chosen["resident_context"])!=(actual["digest"],actual["resident_context"]):
            raise RuntimeError("Selected resident model identity or context changed")
        body={"model":model,"prompt":prompt,"stream":False,
              "options":{"num_ctx":actual["resident_context"]}}
        if think is not None: body["think"]=think
        if response_format is not None:
            if type(response_format) is not dict or response_format.get("type")!="object":
                raise ValueError("Explicit JSON object schema required")
            # Provider-native decoding constraint, not a correctness claim.
            body["format"]=json.loads(json.dumps(response_format,allow_nan=False))
        # No invented output-token ceiling, automatic context reduction, or
        # change to keep-alive policy. Provider defaults still apply.
        begin=datetime.now(timezone.utc).isoformat()
        response=None
        error=None
        conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=transport_timeout)
        try:
            conn.request("POST","/api/generate",body=json.dumps(body),
                         headers={"Content-Type":"application/json"})
            reply=conn.getresponse()
            if reply.status!=200:
                raise RuntimeError("Provider HTTP "+str(reply.status))
            response=json.loads(reply.read())
        except Exception as exc:
            error=type(exc).__name__+": "+str(exc)
        finally:
            conn.close()
        after=self.observe_local_inference(transport_timeout=transport_timeout)
        post=[x for x in after.material["models"] if x["name"]==model]
        identity_ok=(after.material["provider_snapshot_stable"] and len(post)==1
                     and post[0]["resident"] and post[0]["digest"]==actual["digest"]
                     and post[0]["resident_context"]==actual["resident_context"])
        completed=(isinstance(response,dict) and response.get("done") is True
                   and response.get("model")==model)
        material={"contract":"local_inference_result_v1","model":model,
                  "model_digest":actual["digest"],"requested_context":requested,
                  "requested_provider_context":actual["resident_context"],
                  "observed_context_after":post[0]["resident_context"] if len(post)==1 else None,
                  "provider_completed":completed,"resident_identity_context_verified":bool(identity_ok),
                  "response":response,"error":error,
                  "before_resource":before.material_fingerprint,
                  "after_resource":after.material_fingerprint,
                  "status":"COMPLETED_WITH_RESIDENT_READBACK" if completed and identity_ok
                           else "RESULT_OR_RESIDENCY_UNRESOLVED",
                  "interpretation":"Model assertion, not proof or execution authority"}
        if response_format is not None:
            material["response_format"]=body["format"]
        result=Observation("local_inference_result:"+model,material,
            source="Ollama /api/generate on local Windows",
            reporting={"begin_utc":begin,"end_utc":datetime.now(timezone.utc).isoformat()})
        self._bus.publish(Event(EventKind.OBSERVED,result.subject,
            {"material_fingerprint":result.material_fingerprint,
             "status":material["status"]},"registry"))
        return result

    def plan_local_context(self, observation, model, *, requested_context,
                           hermes_payload):
        """Consume the installed Hermes planner, without provisioning.

        The caller supplies the discovered installed package directory.
        Use an exact current manifest and GGUF header, no reclaim credit.
        A conservative fresh-launch estimate is not an in-place growth test.
        """
        import json, subprocess, sys
        from pathlib import Path
        from Core.semantics import Observation
        if not isinstance(observation,Observation) or observation.subject!="local_inference_resources:ollama":
            raise TypeError("Native resource observation required")
        if type(requested_context) is not int or requested_context<=0:
            raise ValueError("Positive context required")
        if not observation.material.get("provider_snapshot_stable"):
            raise ValueError("Provider observation unresolved")
        rows=[r for r in observation.material["models"] if r["name"]==model and r["installed"]]
        if len(rows)!=1: raise ValueError("Installed model identity unresolved")
        payload=Path(hermes_payload).resolve(strict=True)
        # The source is an installed application, not a model-provided path.
        import os
        apps=Path(os.environ["ProgramFiles"])/"WindowsApps"
        if not payload.is_relative_to(apps.resolve()) or "NousResearchInc.HermesAgent_" not in str(payload):
            raise ValueError("Expected installed Hermes application payload")
        code=r"""
import os,sys,json,hashlib,re
from pathlib import Path
from dataclasses import asdict
sys.path.insert(0,sys.argv[1])
from hermes_cli.local_runtime import hardware,gguf,estimator,context_policy as cp
from hermes_cli.local_runtime import __path__ as runtime_path
name,digest,requested=sys.argv[2],sys.argv[3],int(sys.argv[4])
result={"model":name,"requested_context":requested,"policy_floor":cp.FLOOR,
        "reclaim_credit_bytes":0,"scope":"fresh launch estimate, not provisioning or in-place growth"}
try:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+",name):
        raise ValueError("Model name requires explicit manifest resolution")
    model,tag=name.split(":")
    home=Path(os.environ.get("OLLAMA_MODELS",str(Path.home()/".ollama"/"models")))
    mf=home/"manifests"/"registry.ollama.ai"/"library"/model/tag
    raw=mf.read_bytes(); actual=hashlib.sha256(raw).hexdigest()
    result.update(manifest_digest=actual,provider_digest=digest)
    if actual!=digest: raise ValueError("Manifest and provider identity differ")
    layers=[x for x in json.loads(raw)["layers"] if x["mediaType"]=="application/vnd.ollama.image.model"]
    if len(layers)!=1 or not re.fullmatch(r"sha256:[0-9a-f]{64}",layers[0]["digest"]):
        raise ValueError("Model weight identity unresolved")
    layer=layers[0]
    blob=home/"blobs"/layer["digest"].replace(":","-")
    if blob.stat().st_size!=layer["size"]: raise ValueError("Model blob size mismatch")
    live=hardware.probe_budget(planning=False)
    budget=hardware.launch_budget(live,own_bytes=0)
    if budget is None and os.name=="nt" and live.uma:
        raise ValueError("Windows live commit budget unavailable")
    budget=budget or live
    p=estimator.as_loaded(estimator.profile_from_gguf(gguf.read_gguf_header(blob)),budget)
    if p.n_ctx_train<requested: raise ValueError("Native model context below requested context")
    plan=cp.plan_launch(p,budget,requested_window=requested)
    d=plan.decision
    result.update(budget=asdict(budget),weight_blob=layer["digest"],
                  architecture=p.architecture,native_context=p.n_ctx_train,
                  decision=asdict(d),decision_type=type(d).__name__,
                  requested_fit=bool(isinstance(d,cp.WindowDecision) and d.window>=requested),
                  status="ESTIMATE_ONLY")
except Exception as exc:
    result.update(status="UNRESOLVED",error=type(exc).__name__+": "+str(exc))
result["policy_sources"]={n:hashlib.sha256((Path(runtime_path[0])/n).read_bytes()).hexdigest()
    for n in ("hardware.py","estimator.py","gguf.py","context_policy.py")}
print(json.dumps(result))
"""
        proc=subprocess.run([sys.executable,"-I","-B","-X","utf8","-c",code,
            str(payload),model,rows[0]["digest"],str(max(65536,requested_context))],
            capture_output=True,text=True,encoding="utf-8")
        if proc.returncode:
            raise RuntimeError("Installed Hermes planner invocation failed: "+proc.stderr[-1200:])
        data=json.loads(proc.stdout.splitlines()[-1])
        result=Observation("local_context_plan:"+model,data,
            source="Installed Hermes context policy with current Windows resource probe")
        self._bus.publish(Event(EventKind.OBSERVED,result.subject,
            {"material_fingerprint":result.material_fingerprint,"status":data["status"]},"registry"))
        return result

    def register(self, registration: ServiceRegistration) -> ServiceRecord:
        """Register a new service."""
        record = ServiceRecord(
            registration=registration,
            status=ServiceStatus.UNKNOWN,
        )
        self._services[registration.service_id] = record

        # Update capability index
        for cap in registration.capabilities:
            self._capability_index.setdefault(cap, set()).add(registration.service_id)

        return record

    def unregister(self, service_id: str) -> bool:
        """Unregister a service."""
        record = self._services.pop(service_id, None)
        if record:
            # Remove from capability index
            for cap in record.registration.capabilities:
                if cap in self._capability_index:
                    self._capability_index[cap].discard(service_id)
                    if not self._capability_index[cap]:
                        del self._capability_index[cap]
            return True
        return False

    def heartbeat(self, service_id: str, status: ServiceStatus,
                  metadata: dict | None = None) -> ServiceRecord | None:
        """Update service health via heartbeat."""
        record = self._services.get(service_id)
        if not record:
            return None

        updated = ServiceRecord(
            registration=record.registration,
            status=status,
            last_heartbeat=datetime.now(),
            last_check=record.last_check,
            metadata=metadata or record.metadata,
        )
        self._services[service_id] = updated
        return updated

    def check(self, service_id: str, status: ServiceStatus,
              metadata: dict | None = None) -> ServiceRecord | None:
        """Update service health via active check."""
        record = self._services.get(service_id)
        if not record:
            return None

        updated = ServiceRecord(
            registration=record.registration,
            status=status,
            last_heartbeat=record.last_heartbeat,
            last_check=datetime.now(),
            metadata=metadata or record.metadata,
        )
        self._services[service_id] = updated
        return updated

    def get(self, service_id: str) -> ServiceRecord | None:
        """Get service by ID."""
        return self._services.get(service_id)

    def find_by_capability(self, capability: str) -> list[ServiceRecord]:
        """Find all services providing a capability."""
        service_ids = self._capability_index.get(capability, set())
        return [self._services[sid] for sid in service_ids if sid in self._services]

    def find_healthy(self, capability: str) -> list[ServiceRecord]:
        """Find healthy services providing a capability."""
        return [r for r in self.find_by_capability(capability)
                if r.status == ServiceStatus.HEALTHY]

    def all_services(self) -> list[ServiceRecord]:
        """Get all registered services."""
        return list(self._services.values())

    def healthy_services(self) -> list[ServiceRecord]:
        """Get all healthy services."""
        return [r for r in self._services.values() if r.status == ServiceStatus.HEALTHY]


def create_registry(event_bus: EventBus) -> Registry:
    """Factory for creating a Registry instance."""
    return Registry(event_bus)



def get_capabilities() -> list[Capability]:
    """Return Registry Faculty capabilities for registration in TransferEngine."""
    return [
        Capability(
            name="registry.service_registration",
            faculty="registry",
            input_contract="ServiceSpec",
            output_contract="RegistrationRecord",
            description="Register services and capabilities for discovery",
            version="1.0.0",
            provides=("service_registration", "capability_registration"),
        ),
        Capability(
            name="registry.service_discovery",
            faculty="registry",
            input_contract="DiscoveryQuery",
            output_contract="ServiceList",
            description="Discover available services by name, capability, or health status",
            version="1.0.0",
            provides=("service_discovery", "capability_lookup"),
        ),
        Capability(
            name="registry.health_monitoring",
            faculty="registry",
            input_contract="ServiceHeartbeat",
            output_contract="HealthReport",
            description="Monitor and report service health status",
            version="1.0.0",
            provides=("health_monitoring", "status_reporting"),
        ),
        Capability(
            name="registry.capability_index",
            faculty="registry",
            input_contract="CapabilitySet",
            output_contract="CapabilityIndex",
            description="Maintain index of all registered capabilities across faculties",
            version="1.0.0",
            provides=("capability_index", "cross_faculty_discovery"),
        ),
    ]


__all__ = [
    "ServiceStatus",
    "ServiceRegistration",
    "ServiceRecord",
    "Registry",
    "create_registry",
    "get_capabilities",
]
