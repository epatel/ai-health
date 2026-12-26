# milestone-history

What each finished milestone delivered, the decisions made per language, and
the release handoffs. Moved from `project-plan.md`, which loads in every
session. Measurements behind the language rules are in the scoring and parser
cards; this one says what was decided, and by whom.

When a milestone finishes, move its row, decisions and handoff here.

## Milestones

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

## Decisions per language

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
  (app code 0–2 % of files).
- **Rust** (M14): `#[cfg(test)]` modules are left out of scores by default
  (`[rust] score_test_modules`), because unit tests share the production
  file; builder setters and traits are not judged for cohesion.
- **TypeScript** (M15): units are declarations, class members, functions
  bound to a name and test closures; inline callbacks stay in their
  function. JSX nesting feeds Deep Widget Tree. Calibration corpora
  exclude test files kept in `src/`.
- **JavaScript** (M16): the TypeScript adapter with the `javascript`
  grammar; functions assigned to a name (`module.exports`, `app.f =`,
  prototypes) are units too, in JavaScript only.
- **CMake** (M17): units mirror the Makefile adapter (definitions and
  top-level blocks); generic thresholds fit.
- **C, C++, Objective-C** (M18): one adapter (`lang/cfamily.py`) with
  three grammars; `.h` routed by content. `#if` lines and lone ALL_CAPS
  macro lines are blanked before parsing, `typedef NS_ENUM` read as an
  enum. Parse errors not reported, `.mm` not supported, vendored folders
  not excluded, `goto` +1 (user decisions 2026-11-07). Objective-C++
  added on request: `objc` grammar with `a::b` → `a__b`, names from the
  original source, about 9 % of `.mm` code lines unscored (parse errors).
  C++ cohesion only for classes with all methods in the body. No C-family thresholds.
- **Shell scripts** (M19): bash grammar for `.sh`, `.bash` and
  extensionless files with a sh/bash/dash/ksh shebang (registry `head`
  argument); zsh came later (M20). Units are
  functions (plain names) and top-level blocks, as in CMake. `cmd || die`
  guards count (3 % of cognitive points). Parse errors not reported.
- **zsh** (M20, user asked for it consolidated with bash): the same
  `ShellAdapter`, module language `zsh`. The zsh grammar can loop forever,
  so it runs in a forked child with a 1 s CPU / 3 s wall-clock limit first, and each file
  keeps the zsh or bash tree, whichever loses fewer lines.
- **Go** (M21, user's choice of language): `if err != nil { return .. }`
  with no else adds no complexity (5–15 % of cognitive points, 13–21 %
  of app functions' Complex Method flags), like Rust's `?`;
  `[go] count_error_checks` restores it. A receiver type's methods in one
  file form one class. `t.Run` closures are units. `vendor/` not excluded
  by default (consistent with the C family). Generic methods and
  `new(expr)` are not in the grammar yet, so the adapter rewrites them
  before parsing (same length).
- **Java** (M22, user's choice of language): generic thresholds.
  Getters, setters and fluent setters are left out of Low Cohesion (40 %
  of its findings were JavaBean accessors), interfaces too. Lambdas bound
  to a name are units; anonymous-class and enum-constant methods are
  units named after the enclosing unit. Java 25 syntax (`import module`,
  statements before `super(..)`) and annotated varargs are rewritten
  before parsing (tree-sitter-java has not released since Dec 2024).
- **Kotlin** (M23, contributed): generic thresholds, no source
  rewrites (the pack's grammar parses Kotlin 2.x). In `@Composable`
  functions, lambdas passed to a capitalised call add no cognitive
  nesting, effects excepted;
  scope functions keep it (0.7-3.5 % of cognitive points, below the 5 %
  set for an exemption). `?.`/`?:`/`!!` add nothing. Parameters with a
  default count half (Kotlin names are optional). `@Composable` keeps the
  70-line limit (p97 89-126, like SwiftUI). Accessors and interfaces are
  left out of cohesion. `.kts` not scored yet.

## Handoffs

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
