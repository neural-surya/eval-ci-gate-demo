# Eval CI Gate Demo

A code change triggers CI, and a failing quality gate blocks the merge.

| Latest commit message | Experiment file changed | Tests run | Result |
|---|---|---|---|
| contains `alpha` | any | alpha (faithfulness min 0.80) | passes |
| contains `beta` | any | beta (faithfulness min 0.75) | fails |
| neither word | `experiment_alpha.txt` | alpha | passes |
| neither word | `experiment_beta.txt` | beta | fails |

Scores are read from `results/alpha_results.json` and `results/beta_results.json`.

## Try it

```bash
git switch main && git pull
git switch -c experiment
echo "demo change" >> module-7f/01-cicd/exp/experiment_beta.txt
git commit -am "test beta change"
git push -u origin experiment
gh pr create --base main --fill
```
