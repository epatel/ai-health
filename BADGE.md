# A code health badge for your README

`aihealth scan --format badge` prints the project score as a
[shields.io endpoint badge](https://shields.io/badges/endpoint-badge):

```sh
$ aihealth scan . --format badge
{"schemaVersion": 1, "label": "code health", "message": "9.42", "color": "brightgreen"}
```

The colour follows the score bands: green when healthy (≥ 9), yellow for warning
(4–9), red for alert (< 4), grey when nothing was scored. The project's
`.aihealth.toml` applies, as for every scan.

shields.io turns that JSON into a badge, but it has to fetch it from a public URL.
The setup below has GitHub Actions score your default branch on every push and
publish the JSON on a branch of its own called `badges`. You need no tokens,
secrets or extra services.

```mermaid
flowchart LR
  push[push to main] --> job[workflow: aihealth scan --format badge]
  job -->|force-push one commit| branch[badges branch: aihealth.json]
  readme[README badge] --> shields[img.shields.io/endpoint]
  shields -->|reads| branch
```

## 1. Add the workflow

Save this as `.github/workflows/aihealth-badge.yml`. If your default branch isn't
`main`, change it in both places.

```yaml
name: Code health badge

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  badge:
    runs-on: ubuntu-latest
    permissions:
      contents: write  # push the badges branch
    concurrency: aihealth-badge
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0  # v7.1.0
        with:
          python-version: "3.12"
      - name: Install aihealth
        run: python -m pip install "git+https://github.com/epatel/ai-health@v0.8.1"
      - name: Score
        run: aihealth scan . --format badge > "$RUNNER_TEMP/aihealth.json"
      - name: Push to the badges branch
        env:
          GIT_AUTHOR_NAME: github-actions[bot]
          GIT_AUTHOR_EMAIL: 41898282+github-actions[bot]@users.noreply.github.com
          GIT_COMMITTER_NAME: github-actions[bot]
          GIT_COMMITTER_EMAIL: 41898282+github-actions[bot]@users.noreply.github.com
        run: |
          if git fetch -q origin badges 2>/dev/null &&
             git show FETCH_HEAD:aihealth.json | cmp -s - "$RUNNER_TEMP/aihealth.json"; then
            echo "score unchanged"; exit 0
          fi
          blob=$(git hash-object -w "$RUNNER_TEMP/aihealth.json")
          tree=$(printf '100644 blob %s\taihealth.json\n' "$blob" | git mktree)
          commit=$(git commit-tree "$tree" -m "Code health badge for $GITHUB_SHA")
          git push -f origin "${commit}:refs/heads/badges"
```

What the last step does: it builds a commit that contains only `aihealth.json` and
force-pushes it as `badges`. The branch is always a single commit with no history,
and it shares nothing with your code. When the score hasn't changed, nothing is
pushed.

Keep the version pinned (`@v0.8.1`): scores can change between aihealth releases
(see [CHANGELOG.md](CHANGELOG.md)), so update the pin on purpose, not by accident.

## 2. Add the badge

Push the workflow to `main` and wait for the first run, which creates the `badges`
branch. Then put this line at the top of your README, with your own `OWNER/REPO`:

```markdown
[![Code health](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/OWNER/REPO/badges/aihealth.json)](https://github.com/epatel/ai-health)
```

The link goes to aihealth so readers can see what the number means. Point it
somewhere else if you prefer, such as the workflow run.

## Options

- **Label or style:** shields.io query parameters override the JSON, for example
  `...aihealth.json&label=ai-health&style=flat-square`.
- **One part of the repo:** score a subfolder with
  `aihealth scan src --format badge`. Its `.aihealth.toml` is read from that folder.
- **Already running aihealth in CI?** Add the badge steps as a separate job in that
  workflow. Don't make it depend on the gate job (`needs:`). Otherwise a failing
  gate stops the badge from updating, and the badge keeps showing the old, better
  score.

## Things to know

- **Freshness:** shields.io and raw.githubusercontent.com both cache for a few
  minutes, so a new score shows up shortly after the run, not at once.
- **Private repositories:** shields.io can't read files from them. Instead, have
  the workflow write the JSON to a public gist. That needs a fine-grained token
  with gist access, stored as a secret. Then point the badge at the gist's raw URL.
- **Branch protection:** a ruleset that blocks force pushes on every branch (`~ALL`)
  also blocks `badges`. Leave that branch out of the ruleset.
- **OpenSSF Scorecard:** the Token-Permissions check counts job-level
  `contents: write` against you. This workflow keeps write access to one job on
  pushes to `main`. If the Scorecard result matters more to you, use the gist
  variant, which needs only `contents: read`.
- **Other CI systems:** the command is the same. Publish `aihealth.json` wherever
  shields.io can fetch it, such as GitLab Pages or an S3 bucket, and use that URL in
  `endpoint?url=`.
