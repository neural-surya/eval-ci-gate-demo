# Lab: Protect Secrets and Pull Requests in a Public Repo

Your gate uses real API keys in a public repo. In this lab you check what others can see, and limit who can open pull requests.

**Do first:** [LAB_quality_gate.md](LAB_quality_gate.md). Use your own `my-gate-lab` repo, and replace `YOUR_USERNAME` below.

## What is visible

| Item | Who can see it |
|---|---|
| Code, commit history, pull requests | anyone |
| Workflow logs | anyone signed in to GitHub |
| Secret names | people with write access |
| Secret values | nobody can read them back; workflows receive them when they run |

## Exercise 1: Check your secrets

```bash
gh secret list --repo YOUR_USERNAME/my-gate-lab
```

**Expect:** names and dates, no values.

Then open a **Token budget** step in the Actions tab and find the `env:` block.

**Expect:** each secret shows as `***`. Masking only hides exact matches, so it is not a protection against code that wants to leak a key.

## Exercise 2: Check that no key was committed

```bash
git log --all --name-only --format= | grep -E '(^|/)\.env' || echo "no .env in history"
```

If a key was ever committed, **revoke it** at OpenAI or Langfuse. Deleting the file or commit is not enough.

## Exercise 3: Limit who can open pull requests

By default anyone can fork a public repo and open a pull request. They cannot merge it.

In **Settings → General → Features**, under **Pull requests**, choose **collaborators only**. Check the result:

```bash
gh api repos/YOUR_USERNAME/my-gate-lab --jq .pull_request_creation_policy
```

**Expect:** `collaborators_only`

To test it, ask a classmate who is not a collaborator to fork your repo and try to open a pull request. **Expect:** GitHub does not let them.

## Exercise 4: Approve outside workflow runs

This matters if you later allow pull requests from everyone again.

In **Settings → Actions → General**, require approval for **all external contributors**. Check the result:

```bash
gh api repos/YOUR_USERNAME/my-gate-lab/actions/permissions/fork-pr-contributor-approval
```

**Expect:** `"approval_policy": "all_external_contributors"`

## Discussion

1. A pull request from a fork gets no secrets. What happens to the token budget step, and why is that a good thing?
2. A pull request can edit the workflow so that a required check passes. Why is a green check not enough to merge?
3. A collaborator can change a workflow to use your secrets. Who should have write access?
4. `CODEOWNERS` with required reviews can protect `.github/`. Why would that be awkward if you are the only maintainer?

## Before and after class

- Use a separate OpenAI key with a low spending limit.
- Do not add students as collaborators. They use their own repos and keys.
- Delete or revoke the demo keys afterwards:

```bash
gh secret delete OPENAI_API_KEY --repo YOUR_USERNAME/my-gate-lab
gh secret delete LANGFUSE_PUBLIC_KEY --repo YOUR_USERNAME/my-gate-lab
gh secret delete LANGFUSE_SECRET_KEY --repo YOUR_USERNAME/my-gate-lab
```

Removing a secret from GitHub does not revoke the key at the provider.
