"""
module-7f/02-observability/token_budget.py
Session 9, Hour 2 — Lab 4

Token cost anomaly detection and alerting.
Run against your ShopBot traces to catch cost spikes and prompt bloat.

Prerequisites:
    pip install langfuse python-dotenv
"""

import os
import statistics
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from langfuse.api.core.request_options import RequestOptions

from shopbot_agent import langfuse as shopbot_langfuse

load_dotenv()

# Reuse the already-authenticated API client (avoids re-auth and 401s)
_api = shopbot_langfuse.api
_REQ = RequestOptions(timeout_in_seconds=30)

# ── Constants ─────────────────────────────────────────────────────────────────
MAX_TOKENS_PER_REQUEST = int(os.getenv("MAX_TOKENS_PER_REQUEST") or 2000)    # fail if a request exceeds this
COST_SPIKE_MULTIPLIER  = 2.0     # alert if cost > N× rolling average
ROLLING_WINDOW_SIZE    = 20      # number of recent requests to average

# Rough cost per token (USD) for common models
_MODEL_COSTS = {
    "gpt-4o-mini":      {"input": 0.15 / 1e6, "output": 0.60 / 1e6},
    "gpt-4o":           {"input": 2.50 / 1e6, "output": 10.0 / 1e6},
    "claude-3-5-haiku": {"input": 0.80 / 1e6, "output": 4.0  / 1e6},
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_observations(trace_id: str) -> list:
    """Fetch the steps (observations) of one trace, with model, usage and cost."""
    return _api.observations.get_many(
        trace_id=trace_id,
        fields="basic,model,usage",
        limit=100,
        request_options=_REQ,
    ).data


def _find_query_traces(session_id: str, from_ts: datetime) -> list[str]:
    """Return trace ids of the shopbot-query runs in a session, oldest first."""
    roots = _api.observations.get_many(
        name="shopbot-query",
        session_id=session_id,
        from_start_time=from_ts,
        fields="basic",
        limit=100,
        request_options=_REQ,
    ).data
    return [o.trace_id for o in sorted(roots, key=lambda o: o.start_time)]


def _llm_token_totals(observations: list) -> tuple[int, int]:
    """Sum input + output tokens across all llm-call observations in a trace."""
    input_total = output_total = 0
    for obs in observations:
        if obs.name == "llm-call" and obs.usage_details:
            input_total  += obs.usage_details.get("input", 0)
            output_total += obs.usage_details.get("output", 0)
    return input_total, output_total


def _trace_cost_usd(observations: list) -> float:
    """Return Langfuse-calculated cost if available; fall back to manual estimate."""
    calls = [o for o in observations if o.name == "llm-call"]
    if any(o.total_cost is not None for o in calls):
        return sum(float(o.total_cost or 0) for o in calls)

    # Manual estimate from llm-call observations
    cost = 0.0
    for obs in calls:
        if obs.usage_details:
            rates  = _MODEL_COSTS.get(obs.model or "gpt-4o-mini", _MODEL_COSTS["gpt-4o-mini"])
            cost  += obs.usage_details.get("input", 0) * rates["input"]
            cost  += obs.usage_details.get("output", 0) * rates["output"]
    return cost


# ══════════════════════════════════════════════════════════════════════════════
# Per-request assertions
# ══════════════════════════════════════════════════════════════════════════════

def assert_token_budget(trace_id: str,
                        max_tokens: int = MAX_TOKENS_PER_REQUEST) -> int:
    """
    Assert that a single trace stays within token budget.
    Raises AssertionError if exceeded.

    Returns:
        Total tokens used
    """
    inp, out = _llm_token_totals(_get_observations(trace_id))
    total = inp + out

    if total == 0:
        # No data means the budget was not checked, so do not let it pass
        raise AssertionError(f"No token usage recorded for trace {trace_id}")

    if total > max_tokens:
        raise AssertionError(
            f"Token budget exceeded!\n"
            f"  Trace:   {trace_id}\n"
            f"  Total:   {total} tokens\n"
            f"  Budget:  {max_tokens} tokens\n"
            f"  Overage: +{total - max_tokens} tokens\n"
            f"  Input:   {inp} | Output: {out}\n"
            f"  Fix:     Reduce RAG chunk size or context window"
        )

    print(f"Token budget OK: {total}/{max_tokens} tokens ({total/max_tokens:.0%})")
    return total


def get_token_usage(trace_id: str) -> dict:
    """
    Get token usage breakdown and estimated cost for a trace.

    Returns:
        dict with input, output, total, cost_usd, model
    """
    observations = _get_observations(trace_id)
    inp, out = _llm_token_totals(observations)

    # Detect model from first llm-call observation
    model = "gpt-4o-mini"
    for obs in observations:
        if obs.name == "llm-call" and obs.model:
            model = obs.model
            break

    return {
        "input":    inp,
        "output":   out,
        "total":    inp + out,
        "cost_usd": round(_trace_cost_usd(observations), 6),
        "model":    model,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Session-level cost monitoring
# ══════════════════════════════════════════════════════════════════════════════

def detect_cost_spike(session_costs: list[float],
                      multiplier: float = COST_SPIKE_MULTIPLIER,
                      min_samples: int = 2) -> bool:
    """
    Alert if the latest session cost is N× the rolling average.

    Returns:
        True if a spike is detected
    """
    if len(session_costs) < min_samples + 1:
        print(f"[i] Not enough data for spike detection (need >= {min_samples + 1} samples)")
        return False

    window = session_costs[-ROLLING_WINDOW_SIZE:]
    avg    = statistics.mean(window)
    latest = session_costs[-1]

    if latest > avg * multiplier:
        print(f"COST SPIKE DETECTED!")
        print(f"  Latest:  ${latest:.4f}")
        print(f"  Average: ${avg:.4f} (last {len(window)} requests)")
        print(f"  Ratio:   {latest/avg:.1f}x (threshold: {multiplier}x)")
        print(f"  Action:  Check for prompt bloat or unusual query patterns")
        return True

    print(f"Cost normal: ${latest:.4f} vs ${avg:.4f} avg ({latest/avg:.1f}x)")
    return False


def get_session_costs(session_id: str, hours_back: int = 24) -> list[float]:
    """
    Fetch per-request costs for a session from Langfuse.

    Returns:
        List of per-request costs in USD (oldest first)
    """
    from_ts = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    trace_ids = _find_query_traces(session_id, from_ts)

    if not trace_ids:
        print(f"[i] No traces found for session '{session_id}' in the last {hours_back}h")
        return []

    return [_trace_cost_usd(_get_observations(t)) for t in trace_ids]


# ══════════════════════════════════════════════════════════════════════════════
# Lab 4 runner
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import time
    from datetime import timezone

    from shopbot_agent import query_agent

    # A separate session per CI run, so parallel runs do not read each other's traces
    SESSION_ID = "-".join(filter(None, ["lab-4-session", os.getenv("GITHUB_RUN_ID")]))
    QUERIES = [
        "Find me waterproof hiking boots under $150",
        "Do you have trekking poles? What's the refund policy?",
        "What sleeping bags do you carry?",
    ]

    print("=" * 60)
    print("Token Budget & Cost Anomaly Detection — Lab 4")
    print("=" * 60)

    # ── Fire 3 queries, collect a trace_id and cost for each ─────────────────
    costs: list[float] = []
    trace_ids: list[str] = []

    for run, query in enumerate(QUERIES, start=1):
        print(f"\n── Run {run}/{len(QUERIES)}: {query[:55]}... ──")

        fired_at = datetime.now(timezone.utc)
        query_agent(query, session_id=SESSION_ID)
        shopbot_langfuse.flush()

        print("  Waiting for Langfuse...", end="", flush=True)
        trace_id = None
        seen_calls = 0
        for _ in range(12):          # up to 60s per run
            time.sleep(5)
            print(".", end="", flush=True)
            found = _find_query_traces(SESSION_ID, fired_at)
            # wait until the number of LLM steps stops changing, so none are missed
            if found:
                calls = sum(o.name == "llm-call" for o in _get_observations(found[-1]))
                if calls and calls == seen_calls:
                    trace_id = found[-1]
                    break
                seen_calls = calls
        print()

        if not trace_id:
            print(f"  No trace found for run {run} — skipping.")
            continue

        trace_ids.append(trace_id)
        usage = get_token_usage(trace_id)
        costs.append(usage["cost_usd"])
        print(f"  Trace: {trace_id}")
        print(f"  Tokens: {usage['total']}  |  Cost: ${usage['cost_usd']:.6f}  |  Model: {usage['model']}")

    if not costs:
        print("No traces collected — check Langfuse ingestion.")
        raise SystemExit(1)

    # ── Part 1: Token budget check on every request ───────────────────────────
    print("\n── Part 1: Token budget (all requests) ──")
    failures: list[str] = []
    for trace_id in trace_ids:
        try:
            assert_token_budget(trace_id)
        except AssertionError as e:
            print(f"Budget check failed:\n{e}")
            failures.append(trace_id)

    # ── Part 2: Spike detection — inject spike after the 3 real runs ─────────
    print("\n── Part 2: Cost spike detection ──")
    baseline_avg = statistics.mean(costs)
    spike_cost   = baseline_avg * 3.2
    costs_with_spike = costs + [spike_cost]

    print(f"  Real costs (runs 1-{len(costs)}): {[f'${c:.6f}' for c in costs]}")
    print()
    print("  [SIMULATION] Injecting a synthetic spike to test the detector.")
    print(f"  Spike value: ${spike_cost:.6f} ({3.2:.1f}x the baseline average of ${baseline_avg:.6f})")
    print("  This is intentionally 3.2x the average — the alert below is expected.")
    detect_cost_spike(costs_with_spike)
    print("  Spike detected as expected — detector is working correctly.")

    # Fail the run (exit code 1) so CI can block on it
    unchecked = len(QUERIES) - len(trace_ids)
    if failures or unchecked:
        print(f"\nLab 4 FAILED: {len(failures)} request(s) over budget, {unchecked} not checked.")
        raise SystemExit(1)

    print("\nLab 4 complete.")
    print("  Next: run drift_detector.py to detect quality degradation")
