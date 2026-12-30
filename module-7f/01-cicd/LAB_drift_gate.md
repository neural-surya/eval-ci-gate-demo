# Lab: Block a Merge When Answer Quality Drifts

A code or prompt change can leave every unit test green and still make ShopBot's answers worse. This gate catches that.

**Do first:** [LAB_quality_gate.md](LAB_quality_gate.md), including your keys and branch protection. Run these commands in your own repo.

## How it works

1. ShopBot answers 5 fixed questions.
2. A judge model (`gpt-4o-mini`, DeepEval G-Eval) scores each answer from 0 to 1 against the store catalogue.
3. The average is compared with the recorded baseline.
4. A drop of more than 0.15 fails the pull request.

Langfuse traces are recorded but not read. The judge uses the answers returned by `query_agent()`.

| File in `module-7f/02-observability/` | Purpose |
|---|---|
| `shopbot_agent.py` | The bot under test |
| `drift_detector.py` | Scores answers and compares them with the baseline |
| `record_baseline.py` | Records a new baseline |
| `drift_baseline.json` | What "good" looks like |

## Exercise 1: Record your own baseline

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r module-7f/02-observability/requirements.txt
```

Create `.env` in the repo root. Git ignores it, so never add it with `-f`:

```
OPENAI_API_KEY=...
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
LANGFUSE_BASE_URL=https://us.cloud.langfuse.com
```

```bash
git switch main && git pull
git switch -c lab-baseline
python module-7f/02-observability/record_baseline.py
```

Open `drift_baseline.json` and read the answers, not only the scores. **Would you accept each answer as "good"?**

```bash
git commit -am "Record drift baseline"
git push -u origin lab-baseline
gh pr create --base main --fill
gh pr checks --watch
gh pr merge --merge
git switch main && git pull
```

**Expect:** the check passes, because ShopBot has not changed.

## Exercise 2: Break the prompt

```bash
git switch -c lab-drift
```

In `shopbot_agent.py`, find `messages = [` in `query_agent`. Uncomment the `_SYSTEM_DRIFT_BLOCK` line and comment out the `_SYSTEM` line:

```python
{"role": "system", "content": _SYSTEM_DRIFT_BLOCK},
# {"role": "system", "content": _SYSTEM},
```

```bash
git commit -am "Shorter answers"
git push -u origin lab-drift
gh pr create --base main --fill
gh pr checks --watch
gh pr merge --merge
```

**Expect:** `QUALITY DRIFT DETECTED` in the drift step, and the merge is refused. The token budget step still passes: short answers are cheap, but not good.

## Exercise 3: Fix it

Swap the two lines back, then:

```bash
git commit -am "Restore system prompt"
git push
gh pr checks --watch
gh pr merge --merge
git switch main && git pull
```

**Expect:** the same pull request passes and merges.

## Exercise 4: Predict first

Write down your prediction, then try each on a new branch.

1. Change `_SYSTEM` to add "Answer in French."
2. Change one price in `_KB`. Does the judge notice? Why or why not?
3. Run `gh variable set DRIFT_THRESHOLD --body 0.01` and open a pull request that changes nothing important. Run it a few times. Delete the variable afterwards with `gh variable delete DRIFT_THRESHOLD`.

## Discussion

- Judge scores vary between runs. How would you choose a threshold?
- An average can hide one very bad answer among good ones. What extra rule would catch it?
- A pull request can replace `drift_baseline.json` with a worse one. Who should approve that file?
- When is recording a new baseline the right response to a failure, and when is it cheating?

## Troubleshooting

| Problem | Likely cause |
|---|---|
| "The questions changed since the baseline" | `QUERIES` was edited. Record a new baseline |
| "No baseline found" in CI | `drift_baseline.json` is not committed, so nothing was compared |
| Authentication error | A secret or `.env` value is missing or wrong |
| Every pull request fails | The baseline was recorded with different catalogue or prompt text |
