# DX Log

## Scores

Scores are 1–10, with the same bands as ai-health: **Healthy** ≥ 9, **Warning** 4 to < 9, **Alert** < 4. Each score is the average of Clarity, Effort, Speed, and Trust. **I** = inspected, **T** = tried. Add one column for each cycle.

Code health (ai-health): 10.00 (79 files, 15,281 LoC), C1 2026-12-05

| Journey | C1 2026-12-05 | C2 2026-12-05 | C3 2026-12-23 | Notes (evidence, in a few words) |
|---|---|---|---|---|
| Get started | 7.8 T | 8.5 T | | Fresh clone with an empty HOME: 3 commands, setup 11 s, tests 26 s. C1: README's macOS command `make setup PYTHON=python3.12` failed after `brew install python` (that installs 3.14), and the error was garbled. C2: README says `brew install python` then `make setup` (works, 11 s), clean one-line error |
| Understand the code | 8.0 I | | | CLAUDE.md, project-plan, cards, README "How the pieces fit". 2 cards are over the checker's 150 lines (909 and 604) |
| Make a change | 8.5 I | | | Post-edit hook formats the file and reports health at once. `delta` 0.1 s |
| Check it | 8.5 T | 8.8 T | | `make test`: 705 tests in 13 s. CI about 1 min. Before setup, `make test` said only "No such file or directory" (C1). C2: "is missing. Run: make setup". How to run one test is in CLAUDE.md, not in README |
| Debug it | 8.3 I | | | `-v`, `config --file` shows which override set a value, unknown keys fail with a clear message |
| Ship it | 7.0 I | 8.3 T | | C1: about 10 manual steps from CLAUDE.md "Version". C2: CHANGELOG section, `scripts/release.py prepare`, test, commit, `release.py publish` (`--dry-run` first). A test catches a missed pin |
| Keep it healthy | 7.8 I | 8.0 T | 7.5 T | ruff, CI on 3.11–3.14 (C1: 3.11–3.13), Dependabot, pip-audit, Scorecard, CodeQL. No lockfile, so a new opentelemetry release broke CI on 2026-12-04. C2: CI tests 3.14 on Linux and macOS (Homebrew's default). C3: 9 Dependabot PRs in 7 weeks, each merged by hand. codeql-action came split into 3 PRs twice: on 11-28 merging one at a time broke CodeQL on main twice, on 12-19 two PRs stayed red for 4 days until a hand fix |
| Work together | 7.3 I | 8.0 I | | Contributor PRs #5, #13 merged. README "Adding a language", SECURITY.md. C1: no CONTRIBUTING. C2: CONTRIBUTING.md (35 lines) links setup, checks, PR contents, approval. A contributor's CI waits for the owner's approval |

## Backlog

Priority = Frequency × Pain × Reach ÷ Cost. Each value is 1–3. **Cost** includes all new things that developers must learn or do after the fix. A fix that adds work after the change gets Cost 3.

| ID | Pain point (as the developer says it) | Journey | Source | Freq | Pain | Reach | Cost | Priority | Status |
|---|---|---|---|---|---|---|---|---|---|
| DX-1 | On macOS I did what README says, `make setup PYTHON=python3.12`, and it failed: Homebrew gave me 3.14, and plain `make setup` would have worked. The error read "is /bin/sh: python3.12: command not found / not found." | Get started | tried | 1 | 2 | 3 | 1 | 6 | done |
| DX-2 | To release, I must remember about 10 steps from CLAUDE.md, in order | Ship it | inspected | 2 | 2 | 1 | 2 | 2 | done |
| DX-3 | `make test` before `make setup` says ".venv/bin/pytest: No such file or directory", not "run make setup" | Check it | tried | 1 | 1 | 2 | 1 | 2 | done |
| DX-4 | Homebrew's default Python is 3.14, but CI tests only 3.11–3.13, so a 3.14 break shows up only on my machine | Keep it healthy | tried | 1 | 1 | 2 | 1 | 2 | done |
| DX-5 | As a contributor, I find the PR flow (approval wait, snapshot check, adding a language) spread over README, SECURITY.md and CLAUDE.md | Work together | inspected | 1 | 1 | 2 | 2 | 1 | done |
| DX-6 | Dependabot sends codeql-action's init, analyze and upload-sarif as separate PRs. Each one alone fails CodeQL, so I must fix the pins by hand or merge them all in one go | Keep it healthy | asked | 2 | 2 | 1 | 1 | 4 | done |
| DX-7 | Every action bump is its own PR with its own CI run to watch and merge: 4 PRs on 2026-11-28, 3 on 2026-12-19 | Keep it healthy | asked | 2 | 1 | 1 | 1 | 2 | done |
| DX-8 | I must merge each Dependabot PR myself, even when CI is green | Keep it healthy | asked | 2 | 1 | 1 | 3 | 0.7 | open |

Source: `asked`, `tried`, or `inspected`. Status: `open`, `picked`, `done`, or `dropped` (with the reason in History).

## History

Newest entry first. Write a few lines for each entry.

### 2026-12-23: One Dependabot PR per week (DX-7)
- Problem → change: each action update came as its own pull request with its own CI run (4 on 2026-11-28, 3 on 2026-12-19). The `codeql-action` group in `.github/dependabot.yml` now covers all actions (`"*"`), so a week's updates come as one pull request. It still keeps the codeql-action steps on one version (DX-6).
- Before → after: up to 4 PRs to watch and merge in a week → at most 1 (I, the grouping shows at Dependabot's next run with updates). Keep it healthy 7.5 → 8.3 (DX-6 and DX-7 together, expected)
- New for developers to know or do: if one update in the group breaks CI, Dependabot's `@dependabot ignore` comment on the group PR or a manual pin holds that action back

### 2026-12-23: Dependabot churn (C3, DX-6)
- The developer named Dependabot / CI churn. Evidence: 9 Dependabot PRs since 2026-11-07 (6 of them codeql-action), 7 failed CodeQL runs out of 50, 2 of them on main (2026-11-28), and PRs #15 and #16 red from 2026-12-19 to 2026-12-23.
- Problem → change (DX-6): CodeQL fails when its steps run different versions ("Loaded a configuration file for version '4.39.5', but running version '4.39.7'"), and Dependabot opened one PR per step. Commit f61c903 moved init and analyze to 4.39.7 (upload-sarif came with #14) and added a `codeql-action` group to `.github/dependabot.yml`. #15 and #16 closed.
- Before → after: 3 PRs per codeql-action release, each red alone → 1 PR (I, the grouping is not yet proven by a real release; Dependabot accepted the config on its run of 2026-12-23). Keep it healthy 8.0 → 7.5 (C3 is scored before the fix; the churn did not show up in C2)
- New for developers to know or do: nothing
- Recommended next: DX-7 (one group for all actions, one line). DX-8 (auto-merge) not recommended: it adds a workflow that writes to main, which Scorecard and the token permissions check, for 1–2 merges a month.

### 2026-12-05: CONTRIBUTING.md (DX-5)
- Problem → change: the pull request flow (checks, CHANGELOG line, snapshot comparison, config over flags, CI approval) was spread over README, SECURITY.md, CLAUDE.md and project-plan.md. Added a 35-line CONTRIBUTING.md that links to them instead of copying them. GitHub shows it when a pull request is opened.
- Before → after: 4 files to piece together → 1 page; every command and link on it checked. Work together 7.3 → 8.0
- New for developers to know or do: keep CONTRIBUTING.md in step when the checks or the release flow change (it links rather than copies, to keep that small)

### 2026-12-05: Release script (DX-2)
- Problem → change: a release was about 10 manual steps from CLAUDE.md (version, 3 docs' pins, tag, push, notes file, `gh release create`). Added `scripts/release.py`: `prepare X.Y.Z` checks the CHANGELOG section, sets the version and the pins; `publish X.Y.Z [--dry-run]` checks main, a clean tree and a new tag, then tags, pushes main and the tag atomically and creates the GitHub release. 7 tests in `tests/test_release.py`.
- Before → after: about 10 steps, 4 files edited by hand → CHANGELOG section + 2 commands + test + commit (T, a 0.8.2 dry run in a scratch clone gave the same file changes as the real 0.8.1 release). Ship it 7.0 → 8.3
- New for developers to know or do: the two commands, which replace the steps in CLAUDE.md "Version"

### 2026-12-05: `make test` before setup (DX-3)
- Problem → change: `make test`, `lint` and `fmt` without a venv said ".venv/bin/pytest: No such file or directory". They now depend on the venv's tools, and a missing tool says "is missing. Run: make setup".
- Before → after: unclear error → one line that says what to run (T, in a copy with no `.venv`). With a venv, nothing changes (712 tests in 13 s). Check it 8.5 → 8.8
- New for developers to know or do: nothing

### 2026-12-05: Python 3.14 in CI (DX-4)
- Problem → change: `brew install python` gives 3.14, but CI tested 3.11–3.13 (Linux) and 3.12 (macOS). Added 3.14 to the Linux matrix and moved the macOS job to 3.14.
- Before → after: 3.14 untested in CI → 6 jobs green, Linux 3.14 in 38 s, macOS 3.14 in 61 s (T, run 47464324014). One more CI job. Keep it healthy 7.8 → 8.0
- New for developers to know or do: nothing

### 2026-12-05: macOS setup line and missing-Python error (DX-1)
- Problem → change: README (and AGENT-INSTALL.md) told macOS users to run `make setup PYTHON=python3.12`, which fails when Homebrew installs 3.14. A missing interpreter printed "is /bin/sh: python3.12: command not found / not found." Now README says `brew install python`, then `make setup`. The Makefile hint says the same, and the error reads "'python3.12' is not installed."
- Before → after: the README command failed, plus one garbled error → works as written, `make setup` in 11 s (T, empty HOME, no terminal). Get started 7.8 → 8.5
- New for developers to know or do: nothing

### 2026-12-05: First audit (C1)
- The developer named no pain. Evidence: a fresh clone with an empty HOME, a minimal PATH and no terminal, local timings, and CI history.
- No journey is in Alert. The lowest are Ship it 7.0 and Work together 7.3.
- Recommended next: DX-1 (a README and Makefile message fix, nothing new to learn).
