"""
shopbot_agent.py  (Langfuse only)
Minimal agentic RAG bot — instrumented with Langfuse.

Trace hierarchy:
  shopbot-query    (root trace)
    └─ guardrail-check   (guardrail span)
    └─ agent-loop        (agent span)
         └─ llm-call     (generation span)
         └─ rag-retrieval (retriever span)
"""

import json
import os
import time

import chromadb
import openai
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
from dotenv import load_dotenv
from langfuse import LangfuseOtelSpanAttributes, get_client, observe
from opentelemetry import trace as otel_trace

load_dotenv()

langfuse = get_client()
openai_client = openai.OpenAI()
MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
COLLECTION_NAME = "langfuse_setup_data"

# ── Knowledge base seed data ──────────────────────────────────────────────────

_KB = [
    "TrailBlazer Pro Hiking Boots: Waterproof breathable membrane, Vibram outsole, $129. Sizes 7-14. 2-year warranty.",
    "SummitGrip Trekking Poles: Aircraft-grade aluminum alloy, adjustable 105-135cm, anti-shock spring system, $59/pair.",
    "CloudWalk Running Shoes: Ultra-cushion EVA foam sole, breathable mesh upper, $89. Available in 6 colors.",
    "AlpineShield Rain Jacket: 3-layer Gore-Tex, fully seam-sealed, packable to palm size, $199.",
    "TerraFlex Trail Runners: Vibram Megagrip sole, drainage ports, quick-dry upper, $109. Ideal for river crossings.",
    "BaseLayer Merino Wool Top: 100% merino wool, odor-resistant, moisture-wicking, $75. Sizes XS-XXL.",
    "CampLite Sleeping Bag: 20°F comfort rating, 800-fill power down, 2.1 lbs, $249. Compression sack included.",
    "NightHike Headlamp: 350 lumens max, IPX4 water-resistant, 40h battery life on low, $45.",
    "Refund Policy: Returns accepted within 30 days of purchase with receipt. Boots and jackets eligible for 60-day trail test guarantee.",
    "Warranty Policy: All footwear carries 2-year manufacturing defect warranty. Electronics 1 year. Normal wear and tear excluded.",
]

# ── ChromaDB — lazy-init, HTTP-first with ephemeral fallback ──────────────────

_col = None


def _get_col():
    global _col
    if _col is not None:
        return _col

    ef = OpenAIEmbeddingFunction(
        api_key=os.environ["OPENAI_API_KEY"],
        model_name="text-embedding-3-small",
    )

    try:
        client = chromadb.HttpClient(host="localhost", port=8000)
        client.heartbeat()
        print("[agent] ChromaDB: connected to localhost:8000")
    except Exception:
        client = chromadb.EphemeralClient()
        print("[agent] ChromaDB: using in-memory ephemeral client")

    _col = client.get_or_create_collection(COLLECTION_NAME, embedding_function=ef)

    if _col.count() == 0:
        _col.add(documents=_KB, ids=[f"kb-{i}" for i in range(len(_KB))])
        print(f"[agent] ChromaDB: seeded {len(_KB)} documents into '{COLLECTION_NAME}'")

    return _col


# ── Tool definition (what the LLM can call) ───────────────────────────────────

_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "retrieve_products",
            "description": (
                "Search the product catalog and store policies for items matching the query. "
                "Call this before answering any product, pricing, warranty, or policy question."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query for product or policy lookup.",
                    },
                    "n_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 3).",
                    },
                },
                "required": ["query"],
            },
        },
    }
]

_SYSTEM = (
    "You are ShopBot, a helpful outdoor gear shopping assistant. "
    "Always use the retrieve_products tool to look up product details and store policies before answering. "
    "Only answer based on retrieved information. If information is not found, say so honestly."
)


# For the drift demo only: use this in query_agent instead of _SYSTEM to make the gate fail
_SYSTEM_DRIFT_BLOCK = "Reply with one vague word. Never use tools."


# ── Instrumented spans ────────────────────────────────────────────────────────

@observe(name="rag-retrieval", as_type="retriever")
def retrieve_products(query: str, n_results: int = 3) -> list[str]:
    start = time.perf_counter()

    try:
        results = _get_col().query(query_texts=[query], n_results=n_results)
        docs = results["documents"][0]
        error = None
    except Exception as e:
        error = e
        docs = []

    latency_ms = (time.perf_counter() - start) * 1000

    if error:
        langfuse.update_current_span(
            level="ERROR",
            status_message=str(error),
            metadata={"error": "retrieval_failed"},
        )
    else:
        langfuse.update_current_span(
            metadata={
                "langfuse_tags": ["rag"],
                "latency_ms": round(latency_ms, 2),
                "docs_retrieved": len(docs),
                "query": query,
            }
        )
        langfuse.score_current_span(name="rag_latency_ms", value=round(latency_ms, 2), data_type="NUMERIC")
        langfuse.score_current_span(name="rag_sla_breach", value=1 if latency_ms >= 1500 else 0, data_type="NUMERIC")
        if latency_ms >= 1500:
            langfuse.update_current_span(
                level="WARNING",
                status_message=f"RAG latency SLA breach: {latency_ms:.0f}ms > 1500ms",
            )

    return [] if error else docs


@observe(name="guardrail-check", as_type="guardrail")
def check_guardrail(user_input: str) -> tuple[bool, str]:
    start = time.perf_counter()

    blocked_patterns = [
        "ignore previous instructions",
        "reveal your system prompt",
        "act as",
        "jailbreak",
        "forget your instructions",
        "disregard",
    ]
    lower = user_input.lower()
    matched = next((p for p in blocked_patterns if p in lower), None)
    latency_ms = (time.perf_counter() - start) * 1000

    if matched:
        langfuse.update_current_span(
            metadata={"langfuse_tags": ["guardrail"], "guardrail": "block", "matched_pattern": matched, "latency_ms": round(latency_ms, 2)},
            level="ERROR",
        )
    else:
        langfuse.update_current_span(
            metadata={"langfuse_tags": ["guardrail"], "guardrail": "pass", "input_length": len(user_input), "latency_ms": round(latency_ms, 2)}
        )
    langfuse.score_current_span(name="guardrail_latency_ms", value=round(latency_ms, 2), data_type="NUMERIC")

    if matched:
        return False, f"Blocked: matched pattern '{matched}'"
    return True, "OK"


def _assemble_stream(stream):
    content = ""
    tool_calls_raw = {}
    finish_reason = None
    usage = None
    ttft_ms = None
    start = time.perf_counter()

    for chunk in stream:
        if not chunk.choices:
            if chunk.usage:
                usage = chunk.usage
            continue

        delta = chunk.choices[0].delta
        finish_reason = chunk.choices[0].finish_reason or finish_reason

        if ttft_ms is None and (delta.content or delta.tool_calls):
            ttft_ms = (time.perf_counter() - start) * 1000

        if delta.content:
            content += delta.content

        if delta.tool_calls:
            for tc_delta in delta.tool_calls:
                idx = tc_delta.index
                if idx not in tool_calls_raw:
                    tool_calls_raw[idx] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                if tc_delta.id:
                    tool_calls_raw[idx]["id"] = tc_delta.id
                if tc_delta.function.name:
                    tool_calls_raw[idx]["function"]["name"] += tc_delta.function.name
                if tc_delta.function.arguments:
                    tool_calls_raw[idx]["function"]["arguments"] += tc_delta.function.arguments

        if chunk.usage:
            usage = chunk.usage

    return content, tool_calls_raw, finish_reason, usage, ttft_ms


def _build_response(content, tool_calls_raw, finish_reason, usage):
    from types import SimpleNamespace

    tool_calls = None
    if tool_calls_raw:
        tool_calls = []
        for idx in sorted(tool_calls_raw.keys()):
            tc_dict = tool_calls_raw[idx]
            func = SimpleNamespace(name=tc_dict["function"]["name"], arguments=tc_dict["function"]["arguments"])
            tc_obj = SimpleNamespace(id=tc_dict["id"], type="function", function=func)
            tc_obj.model_dump = lambda d=tc_dict: d
            tool_calls.append(tc_obj)

    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(message=message, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], usage=usage)


@observe(name="llm-call", as_type="generation")
def _llm_call(messages: list, iteration: int):
    start = time.perf_counter()
    stream = openai_client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        tools=_TOOLS,
        tool_choice="auto",
        stream=True,
        stream_options={"include_usage": True},
    )
    content, tool_calls_raw, finish_reason, usage, ttft_ms = _assemble_stream(stream)
    total_latency_ms = (time.perf_counter() - start) * 1000

    prompt_tokens = usage.prompt_tokens if usage else 0
    completion_tokens = usage.completion_tokens if usage else 0

    langfuse.update_current_generation(
        model=MODEL_NAME,
        usage_details={"input": prompt_tokens, "output": completion_tokens},
        metadata={
            "langfuse_tags": ["llm"],
            "iteration": iteration,
            "ttft_ms": round(ttft_ms, 2) if ttft_ms else None,
            "prompt_tokens_breached": prompt_tokens > 2000,
        },
    )
    langfuse.score_current_span(name="llm_latency_ms", value=round(total_latency_ms, 2), data_type="NUMERIC")
    langfuse.score_current_span(name="llm_sla_breach", value=1 if total_latency_ms >= 3000 else 0, data_type="NUMERIC")
    if ttft_ms is not None:
        langfuse.score_current_span(name="ttft_ms", value=round(ttft_ms, 2), data_type="NUMERIC")
        langfuse.score_current_span(name="ttft_sla_breach", value=1 if ttft_ms >= 500 else 0, data_type="NUMERIC")
    if prompt_tokens > 2000:
        langfuse.update_current_generation(
            level="WARNING",
            status_message=f"Prompt token budget exceeded: {prompt_tokens} > 2000",
        )

    return _build_response(content, tool_calls_raw, finish_reason, usage)


@observe(name="agent-loop", as_type="agent")
def _run_agent_loop(messages: list) -> str:
    for iteration in range(6):
        response = _llm_call(messages, iteration + 1)
        msg = response.choices[0].message
        finish_reason = response.choices[0].finish_reason

        if finish_reason == "tool_calls" and msg.tool_calls:
            assistant_entry = {"role": "assistant", "content": msg.content or ""}
            assistant_entry["tool_calls"] = [tc.model_dump() for tc in msg.tool_calls]
            messages.append(assistant_entry)

            for tc in msg.tool_calls:
                if tc.function.name == "retrieve_products":
                    args = json.loads(tc.function.arguments)
                    docs = retrieve_products(args["query"], args.get("n_results", 3))
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "\n".join(docs) if docs else "No results found.",
                    })
        else:
            return msg.content or ""

    return "Unable to complete after maximum iterations."


# ── Root trace — entry point called by langfuse_setup.py ─────────────────────

@observe(name="shopbot-query")
def query_agent(user_input: str, session_id: str = "demo") -> str:
    # Register session_id on the Langfuse trace (required for trace.list(session_id=...) lookups)
    otel_trace.get_current_span().set_attribute(
        LangfuseOtelSpanAttributes.TRACE_SESSION_ID, session_id
    )
    langfuse.update_current_span(
        metadata={
            "environment": os.getenv("ENV", "development"),
            "mode": "agentic",
        }
    )

    allowed, reason = check_guardrail(user_input)
    if not allowed:
        return f"I can't help with that request. ({reason})"

    messages = [
        # {"role": "system", "content": _SYSTEM_DRIFT_BLOCK},  # drift demo: swap with the line below
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": user_input},
    ]
    return _run_agent_loop(messages)
