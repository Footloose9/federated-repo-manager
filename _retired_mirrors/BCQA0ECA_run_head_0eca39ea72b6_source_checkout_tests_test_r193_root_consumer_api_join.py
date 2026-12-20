from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from root_facing_consumer_adapter import ConsumerRefused, RootFacingConsumer


def test_initialize_exposes_bounded_api_consumer():
    with TemporaryDirectory(dir=SRC.parent, prefix=".r193-") as raw:
        consumer = RootFacingConsumer(Path(raw))
        result = consumer.handle({"method": "initialize", "params": {}})
        assert "root_local_api_bounded_review" in result["methods"]
        assert "root_local_api_bounded_poll" in result["methods"]
        assert "root_local_api_bounded_read" in result["methods"]


def test_root_consumer_binds_review_to_owner_local_approval_boundary():
    with TemporaryDirectory(dir=SRC.parent, prefix=".r193-") as raw:
        consumer = RootFacingConsumer(Path(raw))
        token = consumer.handle({"method": "initialize", "params": {}})["session_token"]
        fake = {"job": "root-review-demo", "status": "queued", "response_id": "resp_demo12345678", "authority_effect": "NONE"}
        with patch("root_facing_consumer_adapter.submit_bounded_request", return_value=fake) as submit:
            result = consumer.handle({
                "method": "root_local_api_bounded_review",
                "params": {
                    "session_token": token,
                    "job": "root-review-demo",
                    "model": "gpt-6.1-sol",
                    "input": "Review one bounded source edge.",
                },
            })
        assert result["status"] == "OWNER_LOCAL_API_REVIEW_ACCEPTED"
        assert result["provider_transfer_approval"] == "OWNER_LOCAL_SCOPED_METHOD"
        assert submit.call_args.kwargs["provider_transfer_approved"] is True
        assert "provider_transfer_approved" not in submit.call_args.args[1]
        assert "job" not in submit.call_args.args[1]


def test_root_consumer_passes_bounded_reasoning_without_exposing_approval():
    with TemporaryDirectory(dir=SRC.parent, prefix=".r193-") as raw:
        consumer = RootFacingConsumer(Path(raw))
        token = consumer.handle({"method": "initialize", "params": {}})["session_token"]
        fake = {"job": "root-review-reasoning", "status": "queued", "response_id": "resp_reason12345678", "authority_effect": "NONE"}
        with patch("root_facing_consumer_adapter.submit_bounded_request", return_value=fake) as submit:
            result = consumer.handle({
                "method": "root_local_api_bounded_review",
                "params": {
                    "session_token": token,
                    "job": "root-review-reasoning",
                    "model": "gpt-6.1-sol",
                    "input": "Review one bounded source edge.",
                    "reasoning": {"effort": "low"},
                },
            })
        assert result["status"] == "OWNER_LOCAL_API_REVIEW_ACCEPTED"
        assert submit.call_args.args[1]["reasoning"] == {"effort": "low"}
        assert submit.call_args.kwargs["provider_transfer_approved"] is True
        assert "provider_transfer_approved" not in submit.call_args.args[1]


@pytest.mark.parametrize("params", [
    {"job": "other-review", "model": "gpt-6.1-sol", "input": "x"},
    {"job": "root-review-demo", "model": "gpt-6.1-sol", "input": "x", "provider_transfer_approved": True},
])
def test_root_consumer_refuses_unscoped_or_caller_supplied_approval(params):
    with TemporaryDirectory(dir=SRC.parent, prefix=".r193-") as raw:
        consumer = RootFacingConsumer(Path(raw))
        token = consumer.handle({"method": "initialize", "params": {}})["session_token"]
        params = {"session_token": token, **params}
        with pytest.raises(ConsumerRefused):
            consumer.handle({"method": "root_local_api_bounded_review", "params": params})
