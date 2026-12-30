# Lab: Block a Merge When Token Usage Grows

A longer prompt or more retrieved text makes every request cost more, while all tests stay green. This gate catches that.

**Do first:** [LAB_quality_gate.md](LAB_quality_gate.md), including your keys and branch protection. Run these commands in your own repo.

## How it works

On every pull request, `token_budget.py`:

1. Sends 3 real queries to ShopBot.
2. Reads each trace from Langfuse and adds up the input and output tokens of its LLM calls.
3. Fails if **any** request uses more than `MAX_TOKENS_PER_REQUEST` (default 2000), or could not be checked.

| File | Purpose |
|---|---|
| `module-7f/02-observability/token_budget.py` | The check |
| `module-7f/02-observability/shopbot_agent.py` | The bot under test |
| `.github/workflows/eval_ci_exp.yml` | Runs it in the **Token budget** step |

Unlike the drift gate, this one **does** read traces: that is where the token counts are.

The log also prints `COST SPIKE DETECTED`. That part is a simulation with a made-up number and never fails the run.

## Exercise 1: Run it locally

With your `.env` from [LAB_drift_gate.md](LAB_drift_gate.md) in the repo root:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r module-7f/02-observability/requirements.txt
python module-7f/02-observability/token_budget.py
```

Write down the tokens for each request. Then open the `lab-4-session` traces in Langfuse.

- How many `llm-call` steps does one request have, and why?
- Which is larger, input or output tokens?

## Exercise 2: Bloat the prompt

```bash
git switch main && git pull
git switch -c lab-bloat
```

In `shopbot_agent.py`, add this line **after** the `_SYSTEM = (...)` block:

```python
_SYSTEM += " Be very thorough and careful." * 400
```

```bash
git commit -am "Ask ShopBot to be thorough"
git push -u origin lab-bloat
gh pr create --base main --fill
gh pr checks --watch
gh pr merge --merge
```

**Expect:** `Token budget exceeded!` for each request, and the merge is refused. The drift step is skipped, because the workflow stops at the first failure.

## Exercise 3: Fix it

Delete the line you added, then:

```bash
git commit -am "Remove prompt padding"
git push
gh pr checks --watch
gh pr merge --merge
git switch main && git pull
```

**Expect:** the same pull request passes and merges.

## Exercise 4: Tighten the budget

You can change the limit without editing any file:

```bash
gh variable set MAX_TOKENS_PER_REQUEST --body 300
git switch -c lab-limit
git commit --allow-empty -m "Try a tighter budget"
git push -u origin lab-limit
gh pr create --base main --fill
gh pr checks --watch
```

**Expect:** the check fails although no code changed.

Restore the default and clean up:

```bash
gh variable delete MAX_TOKENS_PER_REQUEST
gh pr close lab-limit --delete-branch
```

## Discussion

- A request that grows from 500 to 1,500 tokens still passes a 2,000 limit. How would you catch that?
- The limit is in tokens. What else changes the cost in money?
- Three queries are checked. Which real user requests would use the most tokens?
- Who should be allowed to change `MAX_TOKENS_PER_REQUEST`?

## Troubleshooting

| Problem | Likely cause |
|---|---|
| "No trace found" | Langfuse keys or `LANGFUSE_BASE_URL` are wrong, or ingestion is slow. Run again |
| `AttributeError` on `observations` | A different `langfuse` version. Install from `requirements.txt` |
| Authentication error | A secret or `.env` value is missing or wrong |
| The limit seems ignored | A repository variable overrides the default. Run `gh variable list` |
