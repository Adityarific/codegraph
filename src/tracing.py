"""Tracing to LangSmith, so every agent step, model call and tool call can be replayed.

Tracing is on only when LANGSMITH_API_KEY is set. A trace is a log, so every input and
output is masked for secrets (src/masking.py) before it leaves this machine: the
LangSmith client is built with mask_trace as its hide_inputs and hide_outputs hook.
LANGSMITH_TRACING is never set, so LangChain does not send unmasked traces on its own;
only runs given this tracer as a callback are sent.
"""

from langchain_core.tracers import LangChainTracer
from langsmith import Client

from src.config import Settings
from src.masking import mask_all

mask_trace = mask_all  # every string in a trace is masked, at any depth


def build_tracer(settings: Settings, project: str | None = None) -> LangChainTracer | None:
    """A LangSmith tracer that masks everything, or None when no key is set."""
    if not settings.langsmith_api_key:
        return None
    client = Client(api_key=settings.langsmith_api_key, hide_inputs=mask_trace,
                    hide_outputs=mask_trace)
    return LangChainTracer(project_name=project or settings.langsmith_project, client=client)
