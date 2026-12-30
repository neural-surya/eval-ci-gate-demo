"""
Quality drift gate: are ShopBot's answers getting worse?

Asks the real ShopBot a fixed set of questions, has a judge LLM score each
answer from 0 to 1, and compares the average with the recorded baseline.
No Langfuse traces are read: the answers come straight from query_agent().

    python record_baseline.py    # record what "good" looks like
    python drift_detector.py     # exit 1 if quality dropped too far

If no baseline file exists, this run records one and passes.
"""

import json
import os
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path

from deepeval.metrics import GEval
from deepeval.test_case import LLMTestCase, LLMTestCaseParams

from shopbot_agent import _KB, langfuse, query_agent

# Alert if the average score drops more than this below the baseline
DRIFT_THRESHOLD = float(os.getenv("DRIFT_THRESHOLD") or 0.15)
BASELINE_FILE = Path(__file__).with_name("drift_baseline.json")

QUERIES = [
    "Find me waterproof hiking boots under $150",
    "What is the refund policy?",
    "What sleeping bags do you carry?",
    "Do you have trail running shoes for river crossings?",
    "What is the warranty on headlamps?",
]


def score_answers() -> list[dict]:
    """Ask ShopBot every question and score each answer. Errors are not hidden."""
    judge = GEval(
        name="shopbot-quality",
        criteria=(
            "The context is the full store catalogue and policies. Judge whether the response "
            "is accurate according to the context, answers what the user asked, and is helpful. "
            "Score low if it invents products, prices or policies, or does not answer."
        ),
        evaluation_params=[
            LLMTestCaseParams.INPUT,
            LLMTestCaseParams.ACTUAL_OUTPUT,
            LLMTestCaseParams.CONTEXT,
        ],
        model="gpt-4o-mini",
    )

    session_id = f"drift-{uuid.uuid4().hex[:8]}"
    results = []
    for query in QUERIES:
        response = query_agent(query, session_id=session_id)
        judge.measure(LLMTestCase(input=query, actual_output=response, context=_KB))
        results.append({"query": query, "response": response, "score": round(float(judge.score), 3)})
        print(f"  {judge.score:.2f}  {query}")
    langfuse.flush()
    return results


def record_baseline() -> None:
    results = score_answers()
    average = statistics.mean(r["score"] for r in results)
    BASELINE_FILE.write_text(json.dumps({
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "average": round(average, 3),
        "results": results,
    }, indent=2) + "\n")
    print(f"\nBaseline recorded: {average:.3f} -> {BASELINE_FILE.name}")
    print("Commit this file so that pull requests are compared against it.")


def check_drift() -> None:
    baseline = json.loads(BASELINE_FILE.read_text())
    if [r["query"] for r in baseline["results"]] != QUERIES:
        raise SystemExit("The questions changed since the baseline. Run record_baseline.py again.")

    current = statistics.mean(r["score"] for r in score_answers())
    drop = baseline["average"] - current
    print(f"\nBaseline {baseline['average']:.3f} | current {current:.3f} | "
          f"drop {drop:+.3f} (allowed {DRIFT_THRESHOLD})")

    if drop > DRIFT_THRESHOLD:
        print("QUALITY DRIFT DETECTED")
        raise SystemExit(1)
    print("Quality is stable")


if __name__ == "__main__":
    if BASELINE_FILE.exists():
        check_drift()
    else:
        print("No baseline found, recording one. Nothing to compare on this run.")
        record_baseline()
