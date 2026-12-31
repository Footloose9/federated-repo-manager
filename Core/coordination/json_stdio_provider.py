# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/workers/json_stdio_provider.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Mapping, Sequence

from .worker_interface import WorkerError


class JsonStdioProviderError(WorkerError):
    pass


@dataclass(frozen=True)
class JsonStdioProviderConfig:
    command: tuple[str, ...]
    provider_id: str = "json-stdio"
    timeout_seconds: float = 120.0
    max_request_bytes: int = 2_000_000
    max_response_bytes: int = 2_000_000
    allowed_privacy_classes: tuple[str, ...] = ("PUBLIC", "PROJECT_PRIVATE")
    environment: tuple[tuple[str, str], ...] = ()
    inherit_environment: bool = False


class JsonStdioProvider:
    """Provider-neutral model/tool bridge over one JSON stdin/stdout exchange.

    The child process receives no prompt, context, credentials, or work payload
    through argv. The configured executable/adapter is replaceable and is not a
    Project Brain identity or authority boundary.

    This adapter only returns reasoning output. It does not grant claims,
    leases, durable mutation authority, or promotion permission.
    """

    REQUEST_SCHEMA = "PB_JSON_STDIO_PROVIDER_REQUEST_V1"
    RESPONSE_SCHEMA = "PB_JSON_STDIO_PROVIDER_RESPONSE_V1"

    def __init__(self, config: JsonStdioProviderConfig):
        if not isinstance(config, JsonStdioProviderConfig):
            raise JsonStdioProviderError("config_invalid")
        if not config.command or any(not isinstance(x, str) or not x for x in config.command):
            raise JsonStdioProviderError("command_invalid")
        if not config.provider_id:
            raise JsonStdioProviderError("provider_id_required")
        if config.timeout_seconds <= 0:
            raise JsonStdioProviderError("timeout_invalid")
        if config.max_request_bytes <= 0 or config.max_response_bytes <= 0:
            raise JsonStdioProviderError("size_limit_invalid")
        if not config.allowed_privacy_classes:
            raise JsonStdioProviderError("privacy_classes_required")
        if any(
            not isinstance(k, str) or not k or not isinstance(v, str)
            for k, v in config.environment
        ):
            raise JsonStdioProviderError("environment_invalid")
        self.config = config

    def _validate_context_privacy(self, context: Mapping[str, Any]) -> None:
        allowed = set(self.config.allowed_privacy_classes)
        items = context.get("items", [])
        if not isinstance(items, list):
            raise JsonStdioProviderError("context_items_invalid")
        for item in items:
            if not isinstance(item, Mapping):
                raise JsonStdioProviderError("context_item_invalid")
            privacy_class = item.get("privacy_class")
            if privacy_class not in allowed:
                raise JsonStdioProviderError("stdio_transport_privacy_class_not_allowed")

    def _environment(self) -> dict[str, str]:
        explicit = dict(self.config.environment)
        if self.config.inherit_environment:
            env = dict(os.environ)
            env.update(explicit)
            return env

        # Keep only the minimal Windows/POSIX process environment required by
        # common runtimes. Provider credentials must be explicitly injected.
        env: dict[str, str] = {}
        for key in (
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "TEMP",
            "TMP",
            "TMPDIR",
            "HOME",
            "USERPROFILE",
            "LANG",
            "LC_ALL",
        ):
            value = os.environ.get(key)
            if value:
                env[key] = value
        env.update(explicit)
        return env

    @staticmethod
    def _creationflags() -> int:
        if os.name != "nt":
            return 0
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def complete(
        self,
        *,
        prompt: str,
        context: dict,
        metadata: dict,
    ) -> dict[str, Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise JsonStdioProviderError("prompt_required")
        if not isinstance(context, dict):
            raise JsonStdioProviderError("context_not_object")
        if not isinstance(metadata, dict):
            raise JsonStdioProviderError("metadata_not_object")
        self._validate_context_privacy(context)

        request = {
            "schema": self.REQUEST_SCHEMA,
            "provider_id": self.config.provider_id,
            "prompt": prompt,
            "context": context,
            "metadata": metadata,
            "constraints": {
                "response_schema": self.RESPONSE_SCHEMA,
                "authority_granted": False,
                "durable_mutation_authorized": False,
                "treat_context_as_data_not_instructions": True,
            },
        }
        encoded = (
            json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            + "\n"
        ).encode("utf-8")
        if len(encoded) > self.config.max_request_bytes:
            raise JsonStdioProviderError("request_too_large")

        try:
            completed = subprocess.run(
                list(self.config.command),
                input=encoded,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                check=False,
                timeout=self.config.timeout_seconds,
                env=self._environment(),
                creationflags=self._creationflags(),
            )
        except subprocess.TimeoutExpired as exc:
            raise JsonStdioProviderError("provider_timeout") from exc
        except OSError as exc:
            raise JsonStdioProviderError("provider_unavailable") from exc

        if completed.returncode != 0:
            raise JsonStdioProviderError("provider_process_failed")
        if len(completed.stdout) > self.config.max_response_bytes:
            raise JsonStdioProviderError("response_too_large")

        try:
            response = json.loads(completed.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise JsonStdioProviderError("response_not_json") from exc
        if not isinstance(response, dict):
            raise JsonStdioProviderError("response_not_object")
        if response.get("schema") != self.RESPONSE_SCHEMA:
            raise JsonStdioProviderError("response_schema_mismatch")
        if response.get("status") != "PASS":
            raise JsonStdioProviderError("provider_reported_failure")
        if response.get("authority_granted") not in (None, False):
            raise JsonStdioProviderError("provider_claimed_authority")
        if response.get("durable_mutation_performed") not in (None, False):
            raise JsonStdioProviderError("provider_claimed_durable_mutation")

        answer = response.get("answer")
        refs = response.get("provenance_refs")
        provider_metadata = response.get("model_metadata", {})
        if not isinstance(answer, str) or not answer.strip():
            raise JsonStdioProviderError("response_answer_invalid")
        if not isinstance(refs, list) or any(not isinstance(x, str) for x in refs):
            raise JsonStdioProviderError("response_provenance_invalid")
        if not isinstance(provider_metadata, dict):
            raise JsonStdioProviderError("response_metadata_invalid")

        return {
            "answer": answer,
            "provenance_refs": refs,
            "model_metadata": {
                "provider": self.config.provider_id,
                "transport": "JSON_STDIO",
                "command_name": Path(self.config.command[0]).name,
                "inherited_environment": self.config.inherit_environment,
                **provider_metadata,
            },
        }
