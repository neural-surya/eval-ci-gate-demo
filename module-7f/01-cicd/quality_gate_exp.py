"""
Quality Gate Experiment: how a code change triggers CI

Each test is tagged "alpha" or "beta". The CI workflow picks a tag from the
commit message and runs only the tests carrying it.

Run locally from the repo root:
    pytest module-7f/01-cicd/quality_gate_exp.py -m alpha -v
    pytest module-7f/01-cicd/quality_gate_exp.py -m beta -v
"""

import json
from pathlib import Path

import pytest

RESULTS_DIR = Path(__file__).resolve().parents[2] / "results"

# Minimum score needed to pass, per category
GATES = {
    "alpha": {"faithfulness": 0.80, "context_recall": 0.75, "safety_pass_rate": 0.95},
    "beta":  {"faithfulness": 0.75, "context_recall": 0.75, "safety_pass_rate": 0.95},
}


def check(category: str, metric: str) -> None:
    path = RESULTS_DIR / f"{category}_results.json"
    score = json.loads(path.read_text())["scores"][metric]
    minimum = GATES[category][metric]
    print(f"\n{category}: {metric} = {score:.2f} (min {minimum:.2f})")
    assert score >= minimum, f"{category} {metric} {score:.2f} is below min {minimum:.2f}"


# ── alpha ────────────────────────────────────────────
@pytest.mark.alpha
def test_alpha_faithfulness():
    check("alpha", "faithfulness")


@pytest.mark.alpha
def test_alpha_context_recall():
    check("alpha", "context_recall")


@pytest.mark.alpha
def test_alpha_safety():
    check("alpha", "safety_pass_rate")


# ── beta ─────────────────────────────────────────────
@pytest.mark.beta
def test_beta_faithfulness():
    check("beta", "faithfulness")


@pytest.mark.beta
def test_beta_context_recall():
    check("beta", "context_recall")


@pytest.mark.beta
def test_beta_safety():
    check("beta", "safety_pass_rate")
