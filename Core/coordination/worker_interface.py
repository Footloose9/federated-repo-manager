# Provenance: copied verbatim from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/workers/interface.py
from dataclasses import dataclass, field
from typing import Protocol, Any

class WorkerError(Exception):
    pass

@dataclass(frozen=True)
class WorkerScope:
    worker_id: str
    subject_id: str
    domain_id: str
    allowed_privacy_classes: tuple[str, ...]
    authority_ceiling: tuple[str, ...] = field(default_factory=tuple)

@dataclass(frozen=True)
class WorkerRequest:
    task_id: str
    prompt: str
    context: dict
    scope: WorkerScope

@dataclass(frozen=True)
class WorkerResult:
    task_id: str
    worker_id: str
    answer: str
    provenance_refs: tuple[str, ...]
    model_metadata: dict

class ModelProvider(Protocol):
    def complete(self, *, prompt: str, context: dict, metadata: dict) -> dict[str, Any]:
        ...

def validate_context(context, scope: WorkerScope):
    if not isinstance(context, dict):
        raise WorkerError("context_not_object")
    for item in context.get("items", []):
        if item.get("domain_id") != scope.domain_id:
            raise WorkerError("context_domain_scope_violation")
        if item.get("privacy_class") not in set(scope.allowed_privacy_classes):
            raise WorkerError("context_privacy_scope_violation")
        if not item.get("source_ids"):
            raise WorkerError("context_missing_provenance")
    return True

def run_worker(provider: ModelProvider, request: WorkerRequest) -> WorkerResult:
    if not request.task_id:
        raise WorkerError("missing_task_id")
    if not request.scope.worker_id:
        raise WorkerError("missing_worker_id")
    validate_context(request.context, request.scope)

    provider_out = provider.complete(
        prompt=request.prompt,
        context=request.context,
        metadata={
            "task_id":request.task_id,
            "worker_id":request.scope.worker_id,
            "subject_id":request.scope.subject_id,
            "domain_id":request.scope.domain_id,
            "authority_ceiling":list(request.scope.authority_ceiling)
        }
    )
    if not isinstance(provider_out, dict):
        raise WorkerError("provider_result_not_object")
    answer = provider_out.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise WorkerError("provider_missing_answer")

    context_sources=sorted({
        source_id
        for item in request.context.get("items", [])
        for source_id in item.get("source_ids", [])
    })
    claimed=provider_out.get("provenance_refs", context_sources)
    if not isinstance(claimed, list):
        raise WorkerError("invalid_provenance_refs")
    unknown=set(claimed)-set(context_sources)
    if unknown:
        raise WorkerError("provider_claimed_unknown_provenance")

    return WorkerResult(
        task_id=request.task_id,
        worker_id=request.scope.worker_id,
        answer=answer,
        provenance_refs=tuple(sorted(set(claimed))),
        model_metadata=dict(provider_out.get("model_metadata") or {})
    )

class EchoProvider:
    """Deterministic non-AI provider for local proof/testing."""
    def complete(self, *, prompt, context, metadata):
        refs=sorted({
            s for item in context.get("items", []) for s in item.get("source_ids", [])
        })
        return {
            "answer":f"{prompt} | context_items={len(context.get('items', []))}",
            "provenance_refs":refs,
            "model_metadata":{"provider":"echo","deterministic":True}
        }
