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

The gate fails when a selected score in `results/` is below its minimum.
