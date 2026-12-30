# Eval CI Gate Demo

A code change triggers CI, and a failing quality gate blocks the merge.

Tests are chosen from the files a pull request changes. Commit messages are ignored.

| Changed file | Tests run |
|---|---|
| `experiment_alpha.txt` or `alpha_results.json` | alpha (faithfulness min 0.80) |
| `experiment_beta.txt` or `beta_results.json` | beta (faithfulness min 0.75) |
| the gate script, a workflow, or another file in `exp/` | both |
| anything else | none, the check passes |

Scores are read from `results/alpha_results.json` and `results/beta_results.json`.

## Try it

```bash
git switch main && git pull
git switch -c experiment
echo "demo change" >> module-7f/01-cicd/exp/experiment_beta.txt
git commit -am "update beta experiment"
git push -u origin experiment
gh pr create --base main --fill
```

## Token budget

Every pull request also sends 3 real requests to ShopBot and fails if any uses more than `MAX_TOKENS_PER_REQUEST` tokens (default 2000).

- Secrets: `OPENAI_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`
- Optional variables: `MAX_TOKENS_PER_REQUEST`, `LANGFUSE_BASE_URL`

Pull requests from forks do not receive secrets, so this step fails for them.

## Quality drift

Every pull request also asks ShopBot 5 fixed questions and fails if the average judge score drops more than `DRIFT_THRESHOLD` (default 0.15) below `module-7f/02-observability/drift_baseline.json`.

To record a new baseline, run `python module-7f/02-observability/record_baseline.py` with your keys set, then commit the file through a pull request. If the file is missing, CI records one, passes, and uploads it as an artifact.

The gate fails when a selected score in `results/` is below its minimum.
