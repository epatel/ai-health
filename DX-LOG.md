# DX Log

## Scores

Scores are 1–10, with the same bands as ai-health: **Healthy** ≥ 9, **Warning** 4 to < 9, **Alert** < 4. Each score is the average of Clarity, Effort, Speed, and Trust. **I** = inspected, **T** = tried. Add one column for each cycle.

Code health (ai-health): 10.00 (79 files, 15,281 LoC), C1 2026-12-05

| Journey | C1 2026-12-05 | C2 2026-12-05 | Notes (evidence, in a few words) |
|---|---|---|---|
| Get started | 7.8 T | 8.5 T | Fresh clone with an empty HOME: 3 commands, setup 11 s, tests 26 s. C1: README's macOS command `make setup PYTHON=python3.12` failed after `brew install python` (that installs 3.14), and the error was garbled. C2: README says `brew install python` then `make setup` (works, 11 s), clean one-line error |
| Understand the code | 8.0 I | | CLAUDE.md, project-plan, cards, README "How the pieces fit". 2 cards are over the checker's 150 lines (909 and 604) |
| Make a change | 8.5 I | | Post-edit hook formats the file and reports health at once. `delta` 0.1 s |
| Check it | 8.5 T | | `make test`: 705 tests in 13 s. CI about 1 min. Before setup, `make test` says only "No such file or directory". How to run one test is in CLAUDE.md, not in README |
| Debug it | 8.3 I | | `-v`, `config --file` shows which override set a value, unknown keys fail with a clear message |
| Ship it | 7.0 I | | About 10 manual steps from CLAUDE.md "Version": version, CHANGELOG, 3 files' pins, commit, tag, push, notes, `gh release`. A test catches a missed pin |
| Keep it healthy | 7.8 I | 8.0 T | ruff, CI on 3.11–3.14 (C1: 3.11–3.13), Dependabot, pip-audit, Scorecard, CodeQL. No lockfile, so a new opentelemetry release broke CI on 2026-12-04. C2: CI tests 3.14 on Linux and macOS (Homebrew's default) |
| Work together | 7.3 I | | Contributor PRs #5, #13 merged. README "Adding a language", SECURITY.md. No CONTRIBUTING. A contributor's CI waits for the owner's approval |

## Backlog

Priority = Frequency × Pain × Reach ÷ Cost. Each value is 1–3. **Cost** includes all new things that developers must learn or do after the fix. A fix that adds work after the change gets Cost 3.

| ID | Pain point (as the developer says it) | Journey | Source | Freq | Pain | Reach | Cost | Priority | Status |
|---|---|---|---|---|---|---|---|---|---|
| DX-1 | On macOS I did what README says, `make setup PYTHON=python3.12`, and it failed: Homebrew gave me 3.14, and plain `make setup` would have worked. The error read "is /bin/sh: python3.12: command not found / not found." | Get started | tried | 1 | 2 | 3 | 1 | 6 | done |
| DX-2 | To release, I must remember about 10 steps from CLAUDE.md, in order | Ship it | inspected | 2 | 2 | 1 | 2 | 2 | open |
| DX-3 | `make test` before `make setup` says ".venv/bin/pytest: No such file or directory", not "run make setup" | Check it | tried | 1 | 1 | 2 | 1 | 2 | open |
| DX-4 | Homebrew's default Python is 3.14, but CI tests only 3.11–3.13, so a 3.14 break shows up only on my machine | Keep it healthy | tried | 1 | 1 | 2 | 1 | 2 | done |
| DX-5 | As a contributor, I find the PR flow (approval wait, snapshot check, adding a language) spread over README, SECURITY.md and CLAUDE.md | Work together | inspected | 1 | 1 | 2 | 2 | 1 | open |

Source: `asked`, `tried`, or `inspected`. Status: `open`, `picked`, `done`, or `dropped` (with the reason in History).

## History

Newest entry first. Write a few lines for each entry.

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
