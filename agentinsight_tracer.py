"""
AgentInsight Integration Module - Universal Tracer

Drop this file into any Python agentic project to enable real-time observability
via AgentInsight's WebSocket ingestion endpoint.

SETUP:
  1. Copy this file into your project root or app/ directory
  2. pip install websockets
  3. Set environment variables (or use defaults):
       AGENTINSIGHT_WS_URL=ws://localhost:8001/ws/traces
       AGENTINSIGHT_AGENT_NAME=<your-agent-name>
       AGENTINSIGHT_FRAMEWORK=<framework-name>
       AGENTINSIGHT_MODEL=<llm-model-name>
  4. Wrap your endpoints/functions with the trace_request context manager
  5. Pass the collector to your LLM wrapper to capture token usage

USAGE:
  from agentinsight_tracer import trace_request, traced_llm_call

  @app.post("/api/analyze")
  async def analyze(req: Request):
      async with trace_request("/api/analyze", user_query="...", agent_name="My Agent") as collector:
          collector.add_tool_call("scrape_page", {"url": url}, {"reviews": 42})
          collector.add_thought("Preparing LLM prompt", action="build_prompt")

          # Wrap your LLM call
          response, tokens = await traced_llm_call(collector, client, model, messages)

          return {"result": response}

SYNC SUPPORT:
  For synchronous projects (no async), use sync_emit_trace() after building the payload.
"""
import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Optional

logger = logging.getLogger("agentinsight_tracer")

# ── Configuration ────────────────────────────────────────────────────
AGENTINSIGHT_WS_URL = os.getenv("AGENTINSIGHT_WS_URL", "ws://localhost:8001/ws/traces")
AGENTINSIGHT_HTTP_URL = os.getenv("AGENTINSIGHT_HTTP_URL", "http://localhost:8001/api/v1/traces/ingest")
AGENT_NAME = os.getenv("AGENTINSIGHT_AGENT_NAME", "Default Agent")
AGENT_FRAMEWORK = os.getenv("AGENTINSIGHT_FRAMEWORK", "custom")
AGENT_MODEL = os.getenv("AGENTINSIGHT_MODEL", "unknown")
AGENT_VERSION = os.getenv("AGENTINSIGHT_VERSION", "1.0")
AGENT_ENVIRONMENT = os.getenv("AGENTINSIGHT_ENVIRONMENT", "production")


# ── Trace Collector ──────────────────────────────────────────────────
class TraceCollector:
    """Collects trace data for a single request/operation lifecycle."""

    def __init__(self, endpoint: str, user_query: str = "", agent_name: str = ""):
        self.trace_id = str(uuid.uuid4())
        self.endpoint = endpoint
        self.user_query = user_query
        self.agent_name = agent_name or AGENT_NAME
        self.start_time = time.time()
        self.tool_calls: list[dict] = []
        self.thought_steps: list[dict] = []
        self.tokens_used = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        self.status = "success"
        self.error_message: Optional[str] = None
        self._step_counter = 0

    def add_thought(self, reasoning: str, action: str = "", observation: str = ""):
        """Record a reasoning/thought step in the agent's chain-of-thought."""
        self._step_counter += 1
        self.thought_steps.append({
            "step": self._step_counter,
            "reasoning": reasoning,
            "action": action,
            "observation": observation,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })

    def add_tool_call(self, tool_name: str, input_data: dict, output_data: dict = None, duration_ms: float = 0):
        """Record a tool/function call made by the agent."""
        self.tool_calls.append({
            "tool_name": tool_name,
            "input": input_data,
            "output": output_data or {},
            "duration_ms": duration_ms,
        })

    def record_llm_call(self, prompt: str, response: str, tokens: dict = None, duration_ms: float = 0):
        """Record an LLM call with prompt, response, token usage, and latency."""
        if tokens:
            self.tokens_used["prompt_tokens"] += tokens.get("prompt_tokens", 0)
            self.tokens_used["completion_tokens"] += tokens.get("completion_tokens", 0)
            self.tokens_used["total_tokens"] += tokens.get("total_tokens", 0)
        # Store as a tool call for visibility
        self.tool_calls.append({
            "tool_name": "llm_call",
            "input": {"prompt_preview": prompt[:500]},
            "output": {"response_preview": response[:500], "tokens": tokens or {}},
            "duration_ms": duration_ms,
        })

    def set_error(self, error: str):
        """Mark this trace as failed."""
        self.status = "error"
        self.error_message = error

    def build_payload(self) -> dict:
        """Build the trace payload for AgentInsight ingestion."""
        duration_ms = (time.time() - self.start_time) * 1000
        return {
            "trace_id": self.trace_id,
            "metadata": {
                "agent_name": self.agent_name,
                "framework": AGENT_FRAMEWORK,
                "version": AGENT_VERSION,
                "environment": AGENT_ENVIRONMENT,
                "model_name": AGENT_MODEL,
            },
            "tool_calls": self.tool_calls,
            "thought_steps": self.thought_steps,
            "context": {
                "messages": [
                    {"role": "system", "content": f"Endpoint: {self.endpoint}"},
                    {"role": "user", "content": self.user_query[:1000] if self.user_query else ""},
                ],
                "context_window_max_tokens": 128000,
                "context_tokens_used": self.tokens_used.get("prompt_tokens", 0),
            },
            "status": self.status,
            "error_message": self.error_message,
            "total_duration_ms": duration_ms,
            "tokens_used": self.tokens_used,
        }


# ── WebSocket Transport ──────────────────────────────────────────────
class _WSConnection:
    """Persistent WebSocket connection to AgentInsight."""

    def __init__(self):
        self._ws = None
        self._lock = asyncio.Lock()
        self._connected = False

    async def send_trace(self, payload: dict):
        async with self._lock:
            if not self._connected:
                await self._connect()
            if not self._connected:
                logger.warning("AgentInsight WS not connected, trace dropped")
                return
            try:
                import websockets
                await self._ws.send(json.dumps(payload))
                resp = await asyncio.wait_for(self._ws.recv(), timeout=5)
                logger.info(f"Trace accepted: {json.loads(resp).get('trace_id', 'unknown')}")
            except Exception as e:
                logger.warning(f"Failed to send trace: {e}")
                self._connected = False

    async def _connect(self):
        try:
            import websockets
            self._ws = await websockets.connect(AGENTINSIGHT_WS_URL)
            self._connected = True
            logger.info(f"Connected to AgentInsight at {AGENTINSIGHT_WS_URL}")
        except Exception as e:
            self._connected = False
            logger.warning(f"Failed to connect to AgentInsight: {e}")

    async def close(self):
        if self._ws:
            await self._ws.close()
            self._connected = False


_ws_conn = _WSConnection()


# ── HTTP Transport (for sync projects) ───────────────────────────────
def sync_emit_trace(payload: dict):
    """Send trace via HTTP POST (for synchronous/non-async projects)."""
    import urllib.request
    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            AGENTINSIGHT_HTTP_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            logger.info(f"Trace sent via HTTP: {resp.status}")
    except Exception as e:
        logger.warning(f"Failed to send trace via HTTP: {e}")


# ── Context Managers ─────────────────────────────────────────────────
@asynccontextmanager
async def trace_request(endpoint: str, user_query: str = "", agent_name: str = ""):
    """Async context manager — wraps a request and auto-emits trace on exit.

    Usage:
        async with trace_request("/api/analyze", "query", "My Agent") as collector:
            collector.add_tool_call(...)
            collector.add_thought(...)
    """
    collector = TraceCollector(endpoint=endpoint, user_query=user_query, agent_name=agent_name)
    try:
        yield collector
    except Exception as e:
        collector.set_error(str(e))
        raise
    finally:
        asyncio.create_task(_emit_async(collector))


@contextmanager
def trace_request_sync(endpoint: str, user_query: str = "", agent_name: str = ""):
    """Sync context manager — wraps a function and emits trace via HTTP on exit.

    Usage:
        with trace_request_sync("/analyze", "query", "My Agent") as collector:
            collector.add_tool_call(...)
    """
    collector = TraceCollector(endpoint=endpoint, user_query=user_query, agent_name=agent_name)
    try:
        yield collector
    except Exception as e:
        collector.set_error(str(e))
        raise
    finally:
        sync_emit_trace(collector.build_payload())


async def _emit_async(collector: TraceCollector):
    """Send trace via WebSocket."""
    await _ws_conn.send_trace(collector.build_payload())


# ── LLM Call Wrapper ─────────────────────────────────────────────────
async def traced_llm_call(
    collector: TraceCollector,
    client: Any,
    model: str,
    messages: list[dict],
    **kwargs,
) -> tuple[str, dict]:
    """Wrap an OpenAI-compatible LLM call with tracing.

    Returns (response_text, usage_dict).
    Automatically records token usage and latency in the collector.
    """
    start = time.time()
    resp = client.chat.completions.create(model=model, messages=messages, **kwargs)
    duration_ms = (time.time() - start) * 1000

    content = resp.choices[0].message.content or ""
    usage = {}
    if hasattr(resp, "usage") and resp.usage:
        usage = {
            "prompt_tokens": resp.usage.prompt_tokens or 0,
            "completion_tokens": resp.usage.completion_tokens or 0,
            "total_tokens": resp.usage.total_tokens or 0,
        }

    prompt_preview = messages[-1].get("content", "")[:500] if messages else ""
    collector.record_llm_call(prompt_preview, content, usage, duration_ms)

    return content, usage


def traced_llm_call_sync(
    collector: TraceCollector,
    client: Any,
    model: str,
    messages: list[dict],
    **kwargs,
) -> tuple[str, dict]:
    """Synchronous version of traced_llm_call."""
    start = time.time()
    resp = client.chat.completions.create(model=model, messages=messages, **kwargs)
    duration_ms = (time.time() - start) * 1000

    content = resp.choices[0].message.content or ""
    usage = {}
    if hasattr(resp, "usage") and resp.usage:
        usage = {
            "prompt_tokens": resp.usage.prompt_tokens or 0,
            "completion_tokens": resp.usage.completion_tokens or 0,
            "total_tokens": resp.usage.total_tokens or 0,
        }

    prompt_preview = messages[-1].get("content", "")[:500] if messages else ""
    collector.record_llm_call(prompt_preview, content, usage, duration_ms)

    return content, usage


# ── Shutdown ─────────────────────────────────────────────────────────
async def shutdown_tracer():
    """Call on app shutdown to close the WebSocket connection."""
    await _ws_conn.close()
