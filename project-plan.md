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
| M0 | Agentic setup (CLAUDE.md, cards, plan, hooks) | done | this file exists, checker passes |
| M1 | Skeleton + parser spike | done | `.venv`, `pyproject.toml`, `Makefile`, `aihealth --help`, pytest green; tree-sitter parses a real Flutter widget file and a Python module |
| M2 | Language adapters | done | Python + Dart adapters return a uniform `Module → Class → Function` model with spans, params, body nodes |
| M3 | Function metrics | done | LoC, cyclomatic, cognitive, max nesting, bumps, args, complex conditionals, widget-tree depth (Dart) — golden-file tests per language |
| M4 | Smells + scoring | done | smell detectors, penalty table, file score 1–10, LoC-weighted project score, `.aihealth.toml` overrides, duplication detector |
| M5 | Delta mode | done | before/after scoring for working tree, staged, or `base..head`; per-function new/worsened/fixed smells; verdict + exit code |
| M6 | Output formats | done | `text`, `json`, `markdown` (agent-oriented, concise with refactor hints) |
| M7 | MCP server | done | stdio server exposing `review_changes`, `score_file`, `scan_project`, `explain_smell`; registered in `.mcp.json` and smoke-tested from Claude Code |
| M8 | Storage + migrations | done | SQLite at `<repo>/.aihealth/health.db`, `PRAGMA user_version` migration runner, scans persisted |
| M9 | Dashboard | done | FastAPI + Jinja: project overview, treemap (size=LoC, colour=score), file view with smells per function, score trend |
| M10 | Agent loop integration | done | optional Claude Code hook / skill that runs delta after edits; dogfooded on this repo |
| M11 | Calibration | done | run on open-source Python and Flutter code, tune thresholds/weights so scores spread sensibly; results in the scoring card |
| M12 | Makefile adapter | done | Makefiles scored (rules/recipes via bash, conditionals, defines), Missing .PHONY smell, validated on 2,190 real Makefiles |
| M13 | Swift adapter | done | Swift scored (types, accessors, `#Preview`, Quick closures, SwiftUI view depth), 99.96 % of 46k bodies on 5.6k files, calibrated on 9 corpora |
| M14 | Rust adapter | done | Rust scored (impl/trait blocks, let-else, let-chains, labeled loops), `#[cfg(test)]` modules left out by default, 99.99 % of 56k bodies on 4.8k files, calibrated on 13 crates |
| M15 | TypeScript adapter | done | `.ts`/`.mts`/`.cts`/`.tsx` scored, named function values and test closures as units, JSX depth, 100 % of 18k declarations/methods on 12.7k files, calibrated on 10 repos |
| M16 | JavaScript adapter | done | `.js`/`.mjs`/`.cjs`/`.jsx` via the TypeScript adapter, assigned functions (CommonJS, prototypes) as units, 100 % of 26k declarations/methods on 22.7k files, calibrated on 7 repos |
| M17 | CMake adapter | done | `CMakeLists.txt`/`*.cmake` scored (functions, macros, top-level blocks, `AND`/`OR`), all 639 definitions on 956 files, 90 % of 566 hand-written files healthy |
| M18 | C, C++, Objective-C(++) | done | one adapter, three grammars (`.h` routed by content), source prepared against macros, units recovered from ERROR nodes; Objective-C++ via the objc grammar with `::` rewritten; calibrated on 18 repos |
| M19 | Shell scripts | done | `.sh`/`.bash` and shebang scripts scored (functions + top-level blocks), bash roles shared with the Makefile adapter, 0 crashes on 5.5k scripts, calibrated on 11 repos |
| M20 | zsh | done | `.zsh`/`.zsh-theme`, zsh shebangs and `#compdef` functions via the shell adapter: zsh grammar guarded against endless loops and compared with the bash tree per file, 0 crashes on 1,158 files, calibrated on 9 repos |
| M21 | Go adapter | done | `.go` scored (receiver types as classes, named func values and `t.Run` subtests as units, error propagation exempt), 137,188 of 137,189 bodies on 10.6k files, calibrated on 14 corpora |
| M22 | Java adapter | done | `.java` scored (records, sealed types, pattern switches, anonymous-class and enum-constant methods as units, accessors left out of cohesion), Java 25 syntax rewritten before parsing, 100 % of 390k bodies on 32k files, calibrated on 12 corpora |
| M23 | Kotlin adapter | done | `.kt` scored (extensions, objects and companions, accessors, named lambdas, Kotest closures as units; Compose layout lambdas add no nesting, capitalised calls feed widget depth; defaulted params count half), 100 % of 62k bodies on 9.1k files, calibrated on 11 corpora |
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
- **Flutter `build()`** (settled in M11): keep both the higher Large Method
  limit for `build` (120 lines, about p97 of Flutter's own `build()`
  methods) and the Deep Widget Tree smell (> 8, about p95). Flutter corpora
  land in the target band with them.
- **Dart test closures** passed to `group`/`test`/`testWidgets`/`setUp`/…
  are scored as their own units (option (a), user decision 2026-11-07).
  Configurable via `[dart] test_closure_calls`.
- **Swift** (M13): every `class_declaration` kind (struct/class/enum/actor/
  extension) is a `Class`; labelled params count half; SwiftUI `body` keeps
  the generic Large Method limit (only 6 % exceed 70 LoC, p97 = 91) and
  view-call nesting feeds Deep Widget Tree. Parse errors stay reported
  (app code 0–2 % of files). See the Swift sections of both cards.
- **Rust** (M14): `#[cfg(test)]` modules are left out of scores by default
  (`[rust] score_test_modules`), because unit tests share the production
  file; builder setters and traits are not judged for cohesion. See the
  Rust sections of both cards.
- **TypeScript** (M15): units are declarations, class members, functions
  bound to a name and test closures; inline callbacks stay in their
  function. JSX nesting feeds Deep Widget Tree. Calibration corpora
  exclude test files kept in `src/`. See the TypeScript sections of both
  cards.
- **JavaScript** (M16): the TypeScript adapter with the `javascript`
  grammar; functions assigned to a name (`module.exports`, `app.f =`,
  prototypes) are units too, in JavaScript only.
- **CMake** (M17): units mirror the Makefile adapter (definitions and
  top-level blocks); generic thresholds fit. See the CMake sections of
  both cards.
- **C, C++, Objective-C** (M18): one adapter (`lang/cfamily.py`) with
  three grammars; `.h` routed by content. `#if` lines and lone ALL_CAPS
  macro lines are blanked before parsing, `typedef NS_ENUM` read as an
  enum. Parse errors not reported, `.mm` not supported, vendored folders
  not excluded, `goto` +1 (user decisions 2026-11-07). Objective-C++
  added on request: `objc` grammar with `a::b` → `a__b`, names from the
  original source, about 9 % of `.mm` code lines unscored (parse errors).
  C++ cohesion only for classes with all methods in the body. No C-family thresholds. See
  the C-family sections of both cards.
- **Shell scripts** (M19): bash grammar for `.sh`, `.bash` and
  extensionless files with a sh/bash/dash/ksh shebang (registry `head`
  argument); zsh came later (M20). Units are
  functions (plain names) and top-level blocks, as in CMake. `cmd || die`
  guards count (3 % of cognitive points). Parse errors not reported. See
  the shell sections of both cards.
- **zsh** (M20, user asked for it consolidated with bash): the same
  `ShellAdapter`, module language `zsh`. The zsh grammar can loop forever,
  so it runs in a forked child with a 1 s CPU / 3 s wall-clock limit first, and each file
  keeps the zsh or bash tree, whichever loses fewer lines. See the zsh
  sections of both cards.
- **Go** (M21, user's choice of language): `if err != nil { return .. }`
  with no else adds no complexity (5–15 % of cognitive points, 13–21 %
  of app functions' Complex Method flags), like Rust's `?`;
  `[go] count_error_checks` restores it. A receiver type's methods in one
  file form one class. `t.Run` closures are units. `vendor/` not excluded
  by default (consistent with the C family). Generic methods and
  `new(expr)` are not in the grammar yet, so the adapter rewrites them
  before parsing (same length). See the Go sections of both cards.
- **Java** (M22, user's choice of language): generic thresholds.
  Getters, setters and fluent setters are left out of Low Cohesion (40 %
  of its findings were JavaBean accessors), interfaces too. Lambdas bound
  to a name are units; anonymous-class and enum-constant methods are
  units named after the enclosing unit. Java 25 syntax (`import module`,
  statements before `super(..)`) and annotated varargs are rewritten
  before parsing (tree-sitter-java has not released since Dec 2024). See
  the Java sections of both cards.
- **Kotlin** (M23, contributed): generic thresholds, no source
  rewrites (the pack's grammar parses Kotlin 2.x). In `@Composable`
  functions, lambdas passed to a capitalised call add no cognitive
  nesting, effects excepted;
  scope functions keep it (0.7-3.5 % of cognitive points, below the 5 %
  set for an exemption). `?.`/`?:`/`!!` add nothing. Parameters with a
  default count half (Kotlin names are optional). `@Composable` keeps the
  70-line limit (p97 89-126, like SwiftUI). Accessors and interfaces are
  left out of cohesion. `.kts` not scored yet. See the Kotlin sections of
  both cards.
- **Dependencies** (after the re-assessment): tree-sitter and the
  grammar pack pinned to the tested minor version, other runtime
  dependencies below their next major, ruff to a minor. CI
  (`.github/workflows/ci.yml`): ruff, tests and the self-scan on Python
  3.11–3.14 (Linux) and 3.14 (macOS), weekly too. No lockfile: users
  install with pip, so the ranges are what they get.
- **Generated Dart files** (`*.g.dart`, `*.freezed.dart`, `*.mocks.dart`)
  excluded by default.

## Current state / handoff

**2026-11-23.** M22 (Java) is done, together with a Go fix: generic
methods (Go 1.27) and `new(expr)` (Go 1.26) are rewritten before parsing.
Both are released as 0.4.0.

**2026-11-25.** Released 0.5.0: per-path `[[overrides]]` of weights and
thresholds in `.aihealth.toml`, and `aihealth config` / MCP `list_config`
listing every setting with its default, value and meaning. 0.5.1 adds
`aihealth config --file` (one file's values and which override set them).

**2026-11-27.** M23 (Kotlin), a contributed pull request (#5), is
released as 0.6.0. 0.7.0 the same day: extensionless Python scripts
scored by their shebang, virtual environments skipped by `pyvenv.cfg`
(#3), and unknown names in `aihealth: disable=` reported (#6). Design
principles added above. 0.7.1: scan and delta don't follow symlinks out
of the project (found checking SECURITY.md).

**2026-11-28.** Released 0.7.2: `aihealth scan --format badge` prints a
shields.io endpoint badge (score coloured by band). A `badge` job in
`ci.yml` (pushes to main only, the only job with `contents: write`)
force-pushes it as `aihealth.json` to a one-commit `badges` branch; the
README shows it. `BADGE.md` is the same workflow for other projects; the
install-pin test covers it and `git checkout vX.Y.Z` lines. 650 tests,
ruff clean, this repo scans at 10.00.

**2026-12-04.** Released 0.8.0. Contributed PR #13: generated-file
markers count only in leading comments (#11, `[scan] skip_generated`;
checked on 175k corpus files, none newly skipped, Flutter's
`GeneratedPluginRegistrant.java` now a default exclude) and opt-in
`[duplication] normalize` for renamed copies (#12). And #6:
`aihealth scan PATH --base REV [--head REV]` (MCP `scan_project` with
`base`/`head`) scores a path at two revisions with one config, exit 1
when it drops by more than `[scan] max_drop` (default 0.1); `engine.scan`
takes a `rev` and reads committed files in one `cat-file --batch`.
0.8.1 the same day caps `opentelemetry-api<1.46` (1.46.0 broke fastapi
0.165: every dashboard request failed; drop the cap once fastapi
supports it) and drops symlink loops at a revision (Python 3.13 drops
them on disk; older versions report them as outside). Every tag from
v0.2.0 now has a GitHub release; new ones come from
`scripts/release_notes.py` (CLAUDE.md, Version). No open issues or pull
requests. 705 tests, ruff clean, this repo scans at 10.00.
Per-milestone history is in git and `CHANGELOG.md`.

**2026-12-23.** Reassessment; unreleased, planned as 0.9.0 (verdicts
differ): new suppressions and broken syntax no longer count as
improvements, the hooks report an invalid config, and the delta gate is
calibrated on real commits (`[delta] min_regression`, scoring card).
2026-12-24: delta finds copies across files (`copies.py`). Next from the
reassessment, before M24: a small trial of whether the hooks improve an
agent's code.

**What exists:** an engine for Python, Dart/Flutter, Swift, Rust,
Go, Java, Kotlin, TypeScript/TSX, JavaScript/JSX, C, C++, Objective-C(++), shell scripts,
Makefiles and CMake
(13 generic smells plus Makefile `missing_phony`). Interfaces: CLI `scan`
(dir or file, or a dir between two revisions) / `delta` / `history` / `serve` / `mcp` / `hook`, an MCP
server (6 tools), SQLite history with migrations, a dashboard, and
Claude Code hooks, plus a README badge (`BADGE.md`). Scoring is calibrated on 127 corpora, plus
distribution checks on Makefiles and CMake files.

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
