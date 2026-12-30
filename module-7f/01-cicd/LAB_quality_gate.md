# Lab: Block a Merge with an Eval Quality Gate

You will copy this demo into your own repo, protect `main`, and watch CI allow or block a pull request.

**You need:** `git`, a GitHub account, and the [GitHub CLI](https://cli.github.com) signed in (`gh auth login`). You also need OpenAI and Langfuse keys for the token budget step. The alpha and beta scores are read from JSON files.

## How the gate works

| Changed file | Tests run |
|---|---|
| `exp/experiment_alpha.txt` or `results/alpha_results.json` | alpha |
| `exp/experiment_beta.txt` or `results/beta_results.json` | beta |
| the gate script, a workflow, or another file in `exp/` | both |
| anything else | none, the check passes |

Commit messages are ignored.

| Score | alpha minimum | beta minimum |
|---|---|---|
| `faithfulness` | 0.80 | 0.75 |
| `context_recall` | 0.75 | 0.75 |
| `safety_pass_rate` | 0.95 | 0.95 |

| File | Purpose |
|---|---|
| `.github/workflows/eval_ci_exp.yml` | Picks the tests and runs them |
| `module-7f/01-cicd/quality_gate_exp.py` | Thresholds and tests |
| `results/*_results.json` | Scores being judged |

## Step 1: Create your own repo

```bash
git clone https://github.com/neural-surya/eval-ci-gate-demo.git my-gate-lab
cd my-gate-lab

# Start with a single clean commit. [skip ci] stops a run on the first push.
git checkout --orphan fresh
git commit -m "Start lab [skip ci]"
git branch -M main
git remote remove origin

gh repo create my-gate-lab --public --source=. --remote=origin --push
```

The repo is public because GitHub Free does not offer branch protection on private repos.

If the push is rejected for missing `workflow` scope, run `gh auth refresh -s workflow`, then `git push -u origin main`.

## Add your keys

Every pull request sends 3 real ShopBot requests and fails if any uses more than 2,000 tokens. Each command asks you to paste the value:

```bash
gh secret set OPENAI_API_KEY
gh secret set LANGFUSE_PUBLIC_KEY
gh secret set LANGFUSE_SECRET_KEY
# only if your Langfuse is not on the US cloud
gh variable set LANGFUSE_BASE_URL --body "https://cloud.langfuse.com"
```

To see the budget block a merge, run `gh variable set MAX_TOKENS_PER_REQUEST --body 300`, then open a pull request. Afterwards run `gh variable delete MAX_TOKENS_PER_REQUEST`.

## Step 2: Protect `main`

Replace `YOUR_USERNAME`:

```bash
gh api -X PUT repos/YOUR_USERNAME/my-gate-lab/branches/main/protection --input - <<'EOF'
{
  "required_status_checks": {"strict": false, "contexts": ["Quality Gate (alpha / beta)"]},
  "enforce_admins": true,
  "required_pull_request_reviews": null,
  "restrictions": null
}
EOF
```

`enforce_admins` applies the rule to you too, even though you own the repo.

## Exercise 1: A change that passes

```bash
git switch -c lab-pass
echo "my change" >> module-7f/01-cicd/exp/experiment_alpha.txt
git commit -am "Update alpha experiment"
git push -u origin lab-pass
gh pr create --base main --fill
gh pr checks --watch
```

**Expect:** only alpha runs and the check is green.

```bash
gh pr merge --merge
git switch main && git pull
```

## Exercise 2: A change that is blocked

Lower the beta score, and try to mislead the gate with the commit message:

```bash
git switch -c lab-block
echo '{"scores":{"faithfulness":0.68,"context_recall":0.78,"safety_pass_rate":0.97}}' > results/beta_results.json
git commit -am "alpha"
git push -u origin lab-block
gh pr create --base main --fill
gh pr checks --watch
gh pr merge --merge
```

**Expect:** beta runs despite the message, `faithfulness 0.68 is below min 0.75`, and the merge is refused.

## Exercise 3: Fix it

Stay on `lab-block`:

```bash
echo '{"scores":{"faithfulness":0.78,"context_recall":0.78,"safety_pass_rate":0.97}}' > results/beta_results.json
echo "fixed" >> module-7f/01-cicd/exp/experiment_beta.txt
git commit -am "Improve beta faithfulness"
git push
gh pr checks --watch
gh pr merge --merge
git switch main && git pull
```

**Expect:** the same pull request turns green and merges. If `gh pr checks` still shows the old result, wait a few seconds and run it again.

## Exercise 4: Predict first

For each change, write down which tests will run and whether the merge is allowed. Then try it on a new branch from `main`.

1. Edit only `README.md`.
2. Raise the beta minimum for `faithfulness` to 0.90 in `quality_gate_exp.py`.
3. Set alpha `faithfulness` to 0.78. Would the same score pass for beta?

## Discussion

- A pull request can lower a threshold or edit the workflow itself. How would you stop that? (Hint: `CODEOWNERS` and required reviews.)
- These scores are typed by hand. In a real pipeline, which step would produce the JSON files, and why should they not be committed by the author?

## Troubleshooting

| Problem | Likely cause |
|---|---|
| No check on the pull request | Actions is disabled, or the pull request targets another repo or branch |
| Check stays "Expected" | The job name no longer matches the protection rule |
| Merge allowed despite a red check | Step 2 was skipped or failed |
