"""LangSmith tracing: off without a key, and everything sent is masked first."""

import time
import uuid

import pytest
from langchain_core.messages import HumanMessage
from langchain_core.tracers import LangChainTracer

from src.config import load_settings
from src.masking import MASK
from src.tracing import build_tracer, mask_trace

SECRET = 'password = "hunter2-very-secret"'


def test_mask_trace_masks_strings_at_any_depth():
    data = {"question": SECRET, "list": [SECRET, {"deep": (SECRET,)}], "n": 3, "none": None}
    masked = mask_trace(data)
    assert "hunter2-very-secret" not in str(masked)
    assert masked["n"] == 3 and masked["none"] is None
    assert MASK in masked["list"][1]["deep"][0]


def test_mask_trace_masks_message_objects():
    masked = mask_trace({"messages": [HumanMessage(SECRET)]})
    assert "hunter2-very-secret" not in str(masked)


def test_no_key_means_no_tracer(fake_env):
    assert build_tracer(load_settings(fake_env)) is None


def test_tracer_uses_the_project_and_masks(fake_env, monkeypatch):
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    fake_env["LANGSMITH_API_KEY"] = "lsv2_pt_fake"
    tracer = build_tracer(load_settings(fake_env))
    assert isinstance(tracer, LangChainTracer)
    assert tracer.project_name == "codegraph"
    # the client's input and output hooks are the masking function
    assert tracer.client._hide_inputs is mask_trace
    assert tracer.client._hide_outputs is mask_trace


@pytest.mark.integration
def test_trace_arrives_in_langsmith_masked():
    """Sends one tiny run with a fake secret to LangSmith and reads it back."""
    settings = load_settings()
    if not settings.langsmith_api_key:
        pytest.skip("LANGSMITH_API_KEY is not set")
    tracer = build_tracer(settings, project="codegraph-tests")
    client = tracer.client
    run_id = uuid.uuid4()
    client.create_run("masking check", {"question": SECRET}, "chain", id=run_id,
                      project_name="codegraph-tests")
    client.update_run(run_id, outputs={"answer": SECRET}, end_time=None)
    client.flush()
    for _ in range(30):
        try:
            run = client.read_run(run_id)
            if run.outputs:
                break
        except Exception:
            pass
        time.sleep(1)
    else:
        pytest.fail("the run never showed up in LangSmith")
    assert "hunter2-very-secret" not in str(run.inputs)
    assert "hunter2-very-secret" not in str(run.outputs)
    assert MASK in str(run.inputs)
