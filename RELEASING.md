# Releasing

[release-please](https://github.com/googleapis/release-please) makes the releases. It reads the commit messages and works out the version, the changelog, the Git tag, and the GitHub Release. Don't edit those by hand.

Nothing goes to PyPI. A release is just the Git tag and the notes on GitHub.

## Flow

1. Open a PR with a Conventional Commit title. The table in [CONTRIBUTING.md](CONTRIBUTING.md) shows how the title sets the version.
2. When **Tests**, **Dependency review**, and **CodeQL** pass, squash-merge the PR into `main`.
3. release-please opens a Release PR titled `chore(main): release X.Y.Z`, with the new version in `.release-please-manifest.json`, `pyproject.toml`, and `src/homekit_map/__init__.py`, and the changes in `CHANGELOG.md`. If you merge more PRs first, it adds them to the same Release PR.
4. Approve the checks on the Release PR, then merge it. That creates the `vX.Y.Z` tag and the GitHub Release.

To choose the version yourself, put `Release-As: X.Y.Z` on a line of its own at the end of the squash commit message, after an empty line.

## Approving the Release PR checks

A bot opens the Release PR, so GitHub waits for someone with write access to approve its checks. Click **Approve and run** on the PR's Checks tab, or do it from the command line:

```bash
gh api "repos/tbaur/homekit-map/actions/runs?status=action_required" --jq '.workflow_runs[].id'
gh api -X POST repos/tbaur/homekit-map/actions/runs/RUN_ID/approve
```

You have to approve them again each time release-please updates the Release PR. If you merge without approving, the runs show up as `failure`, with no jobs in them. Nothing is broken. They just never ran.

## Repository settings

- Branch protection on `main`: require a pull request (0 approvals) that applies to administrators too, require the `Tests passed` and `Dependency review` checks from GitHub Actions on a branch that is up to date with `main`, require linear history, and block force-pushes and deletions. On the Release PR the checks stay pending until you approve them, so approve them before you merge it.
- Merging: squash merges only, with the PR title as the commit subject and an empty body, because release-please reads that subject. GitHub deletes head branches after a merge.
- Settings, Actions, General, Workflow permissions: choose **Read repository contents and packages permissions** and turn on **Allow GitHub Actions to create and approve pull requests**. Each workflow asks for any extra permissions it needs, and `release.yml` asks for `contents: write` and `pull-requests: write`. Without the second one, release-please can't open the Release PR.
