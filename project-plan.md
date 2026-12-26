# Project plan — aihealth

## Goal

A code-health tool that gives an AI coding agent fast, actionable feedback on
its changes (delta mode) and gives humans an overview of where an existing
codebase needs improvement (scan mode). Scores are on a CodeScene-inspired
1–10 scale, derived from explainable code smells. Languages: **Python**,
**Dart (Flutter)**, **Swift (SwiftUI)**, **Rust**, **Go**, **Java**, **Kotlin (Compose)**, **TypeScript/TSX**,
**JavaScript/JSX**, **C**, **C++**, **Objective-C(++)**, **shell scripts** (bash, zsh),
**Makefiles** and **CMake**
(more via the adapter layer:
README "Adding a language").

Delivered as three faces over one engine:

1. CLI — `aihealth delta` / `aihealth scan`, exit codes usable as a gate.
2. MCP server — tools an agent calls to review its own diff.
3. Web dashboard (Python server) — hotspots, file drill-down, trends.

## Non-goals

- Reproducing CodeScene's exact numbers. We borrow the *model* (smells →
  penalties → 1–10, LoC-weighted aggregation), not their calibration.
- Behavioural/git-history analysis (hotspots by change frequency, knowledge
  loss, team coupling) in v1. Change frequency may be added later as a
  hotspot weight only.
- Auto-fixing code. We explain and hint; the agent refactors.
- A JS build step for the dashboard.

## Design principles

aihealth runs regularly but not often (a gate in CI, a hook, an agent's
check), so nobody remembers a flag between runs: a committed file does.
Check new features and issue requests against these.

1. **Policy in the file, invocation on the command line.** What is
   measured and what fails (weights, thresholds, excludes, overrides,
   language switches, tolerances, gates) lives in `.aihealth.toml`. What
   to look at this time and how to show it (path, revisions, format,
   verbosity, output file, `--db`) are options. Test: would CI, a
   teammate, the hooks and the MCP agent need the same value to get the
   same answer? Then it goes in the file. Known exception: `--fail-under`
   is policy but only a flag.
2. **One file for every interface.** CLI, MCP tools and hooks read the
   same config; none gets a policy option the others lack, so an agent
   and CI reach the same verdict.
3. **Nothing ignored silently.** An unknown config key fails; an unknown
   name in `aihealth: disable=` or a file left unscored is reported.
4. **A config key over a new command or flag**, off by default when it
   changes scores.

## Milestones

Status: `todo` / `wip` / `done`.

| # | Milestone | Status | Done when |
|---|---|---|---|
| M0–M23 | Engine, delta, MCP, dashboard, hooks, calibration, and every language in the goal | done | one row each in `cards/milestone-history.md` |
| M24 | Next language | todo | which one is the user's call: ask first (see handoff) |

## Decisions

- **Parsing:** tree-sitter (`tree-sitter` + `tree-sitter-language-pack`)
  for all languages, not per-language native ASTs — one traversal model, Dart
  has no usable Python-side parser otherwise. See `cards/parser-choice.md`.
- **Scoring model:** smell-based penalties, 1–10, LoC-weighted aggregation,
  bands Healthy ≥ 9, Warning 4–9, Alert < 4. See `cards/code-health-model.md`.
- **Delta gate default:** fail when a touched file's new and worse
  smells, minus the fixed ones, add a penalty of at least
  `delta.min_regression` (1.0), new files too. Smaller regressions are listed
  only. With no smell new or worse, a score drop over `delta.tolerance`
  (0.25) fails. Calibrated on 88 labelled commits (scoring card).
- **Storage:** SQLite per analysed repo at `<repo>/.aihealth/health.db`
  (self-gitignored, `--db` to override), dependency-free migration runner
  (standing default). Settled in M8, no central DB.
- **Dashboard:** server-rendered (FastAPI + Jinja), charts via a pinned CDN
  library (ECharts) — no frontend build.
- **MCP:** official `mcp` Python SDK 2.x (`MCPServer`, formerly FastMCP), stdio
  transport, plain-text tool results (`structured_output=False`).
- **Per language** (what is a unit, idiom exemptions, source rewrites, user
  decisions): `cards/milestone-history.md`.
- **Dependencies** (after the re-assessment): tree-sitter and the
  grammar pack pinned to the tested minor version, other runtime
  dependencies below their next major, ruff to a minor. CI
  (`.github/workflows/ci.yml`): ruff, tests and the self-scan on Python
  3.11–3.14 (Linux) and 3.14 (macOS), weekly too. No lockfile: users
  install with pip, so the ranges are what they get.
- **Generated Dart files** (`*.g.dart`, `*.freezed.dart`, `*.mocks.dart`)
  excluded by default.

## Current state / handoff

Released: 0.8.1 (2026-12-04). Earlier handoffs are in
`cards/milestone-history.md`, user-visible changes in `CHANGELOG.md`.

**2026-12-23.** Reassessment; unreleased, planned as 0.9.0 (verdicts
differ): new suppressions and broken syntax no longer count as
improvements, the hooks report an invalid config, and the delta gate is
calibrated on real commits (`[delta] min_regression`, scoring card).
2026-12-24: delta finds copies across files (`copies.py`). Next from the
reassessment, before M24: a small trial of whether the hooks improve an
agent's code.

**What exists:** every language in the goal, 13 generic smells plus Makefile
`missing_phony`, calibrated on 127 corpora plus distribution checks on
Makefiles and CMake files. Interfaces: `cards/architecture.md`.

**Next task (M24): ask the user which language.** Candidates: C#,
Kotlin `.kts` (Gradle scripts, after a distribution check).
Follow README "Adding a language". `lang/cfamily.py` shows several
grammars in one adapter and source preparation; `lang/swift.py` a grammar
without an `alternative` field; `lang/rust.py` a wrapped else-if, tests in
the same file, and cohesion idiom exclusions; `lang/go.py` an idiom
exemption with a config switch; `lang/java.py` source rewrites for syntax
newer than the grammar, and accessors left out of cohesion;
`lang/kotlin.py` layout closures and a wrapped else-if without fields. Prove existing languages are unaffected
with `scripts/snapshot.py` before and after; the corpora and commands are
in `cards/calibration-corpora.md`.

**Refactoring:** no file below 10 is left. The method that worked:
snapshot, refactor with small handlers / named predicates / parameter
objects, then compare.

**Environment notes:**
- The agent can't install packages (not even `.venv/bin/pip`): edit
  `pyproject.toml`, then ask the user to run `! make setup`.
- Auto mode blocks running downloaded scripts.
- Hooks are active: every Edit/Write of a supported file reports
  regressions (fix them), and the Stop hook nudges once. The post-edit
  hook formats `.py`/`.dart` only; `tests/fixtures/sample.swift` line
  numbers are pinned by tests, so don't reformat it.
- Never write into repos you don't own: `scan --save` writes
  `<path>/.aihealth/`, so use `--db` with a scratch path.
- `.aihealth.toml` excludes `tests/fixtures/*` from this repo's scans.
- Contributors' pull requests: CI waits for the owner's approval
  (`action_required`), and auto mode won't run their code until the user
  asks. Read the whole diff first (tests, workflows, `pyproject.toml`),
  then run it in a scratch worktree with `PYTHONPATH=<worktree>/src`.
- CI runs on pushes to `main` only, but `gh workflow run ci.yml --ref
  BRANCH` runs it on a branch: use that before tagging a release whose
  fix can't be tested locally (e.g. a dependency change).
- Only some calibration corpora are on disk under their default paths
  (`~/Development/go-corpora`, `java-corpora`, the Go toolchain, cargo
  registry, pub cache, Flutter, pico-sdk, flipper, Xcode checkouts); the
  TS, JS, Kotlin, Swift, C and shell clones are not.

## Open questions

- When fastapi supports opentelemetry-api 1.46, drop the
  `opentelemetry-api<1.46` cap in `pyproject.toml` (a patch release).
  The weekly CI run uses the newest versions in range, so it shows when
  the cap is no longer needed only after the cap is lifted on a branch.
