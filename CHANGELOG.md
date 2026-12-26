# Changelog

Versions follow the scores, not only the API: the **minor** version goes
up when the same code can get a different score (a new language,
thresholds, smell or metric logic), the **patch** version otherwise.
Saved scans record the version (`scan.tool_version`), and `aihealth
history` notes when it changes, so a score jump can be traced to a
release here.

## Unreleased

- **`delta` finds code copied from other files.** The hooks,
  `review_changes`, `preview_change` and `aihealth delta` report a function
  that repeats code elsewhere in the project, also in files the change
  doesn't touch. Moved code is no copy, and removing a copy counts as a fix.
  Small edits take no longer; a new file in a very large project can add a
  few seconds. `[duplication] cross_file = false` turns it off, as for scan.
- Listing a project's files is faster (exclude patterns are matched as one).
- **`delta` fails on regressions that matter, not on every one.** A file is
  degraded when its new and worse smells, minus the fixed ones, add a
  penalty of at least `[delta] min_regression` (default 1.0, about one new
  smell of weight 1). Smaller ones are listed without failing, for new
  files too, and a renamed function is no regression. On 902 real commits
  the check now fails 28 % instead of 44 %; on 88 labelled ones it keeps
  41 of 44 useful failures and drops over half of the false alarms.
  `min_regression = 0` fails on any regression that isn't outweighed, as
  before. The default `[delta] tolerance` is now 0.25 (was 0.1). JSON:
  `regression` per file.

- **`delta` no longer counts a hidden smell as fixed.** Adding an
  `aihealth: disable=` comment used to give IMPROVED. The smell is now left
  out on both sides and the suppression is reported (JSON:
  `new_suppressions`); it does not fail the check.
- **Broken syntax is no improvement.** In a file with more syntax errors
  than before, lost functions no longer pass as fixed smells, or as a net
  gain that excuses new ones.
- `delta` says when `.aihealth.toml` is part of the change (JSON:
  `config_changed`).
- **The Claude Code hooks report an invalid `.aihealth.toml`** instead of
  silently checking nothing.

## 0.8.1 (2026-12-04)

- **The dashboard works again on a fresh install.** opentelemetry-api
  1.46.0, released the same day, changed `get_logger()`; fastapi 0.165
  depends on it without an upper bound and calls it the old way, so every
  dashboard request failed (`aihealth serve`; scan, delta, MCP and the
  hooks were not affected). aihealth now requires `opentelemetry-api<1.46`
  until fastapi supports the new version.

- `scan --base`: a symlink loop at a revision is dropped instead of
  reported as leading out of the project (Python 3.13+ drops it on disk
  too; the 0.8.0 test failed there).

## 0.8.0 (2026-12-04)

- **A path's score between two revisions** (#6). `aihealth scan PATH
  --base REV [--head REV]` scores PATH as committed at REV and in the
  working tree (or at the head revision), both with the current config,
  and lists the files that moved the score. It exits 1 when the score
  drops by more than the new `[scan] max_drop` (default 0.1). Unlike
  `delta`, which judges each changed file, this also catches a drop
  spread over many files and a deleted healthy file. Files at a revision
  are picked as on disk (excludes, size limit, shebangs, generated
  markers, symlinks inside the path), so a clean checkout scores the same
  at `HEAD`. The MCP tool `scan_project` takes `base` and `head` too.

- **Generated-file markers count only in the leading comments** (#11).
  A marker such as "do not edit" or "@generated" now skips a file only
  when it is in the comments before the first line of code (shebang,
  encoding line, license and block comments, a Python module docstring).
  A file whose code merely contains the marker, say in a string a tool
  writes into its output, is scored now. On the Rust, Go and Python
  corpora 50 of 1,145 skipped files are scored now, all hand-written
  (code generators and doc comments that mention "auto-generated").
  `[scan] skip_generated = false` scores marked files too; together with
  `[scan] exclude` globs it names generated code explicitly (README).
  Project scores can change where such files exist. Checked on 175k
  files in all corpora on hand: no file is newly skipped. Flutter's
  `GeneratedPluginRegistrant.java` puts its marker after the imports,
  so it is a default exclude now.

- **Duplication can find renamed copies** (#12). `[duplication]
  normalize = true` compares identifiers as placeholders, as literals
  already are, so a copied function with renamed variables and changed
  constants is reported. Keywords and operators still have to match.
  Off by default, so scores are unchanged; turned on, it finds
  1.4–2× as many duplicated functions on real code.

## 0.7.2 (2026-11-28)

- **A code health badge for a README.** `aihealth scan --format badge`
  prints a [shields.io endpoint](https://shields.io/badges/endpoint-badge)
  badge: the score, green when healthy, yellow for warning, red for
  alert. [BADGE.md](BADGE.md) has a GitHub Actions workflow that
  publishes it from a `badges` branch, for any project. This repo's
  README shows its own. Scores are unchanged.

## 0.7.1 (2026-11-27)

- **Security: scan and delta no longer follow symlinks out of the
  project.** A repository with `link.py -> ../elsewhere/file.py` made
  aihealth read and parse that file, so function names from outside the
  project could appear in reports. Such files are now listed as not
  scored ("symlink outside the project") and never read. Symlinks inside
  the project are followed as before. The text and markdown scan
  reports now also count files that weren't scored (JSON lists them).
  Scores are unchanged unless a project had such links.

## 0.7.0 (2026-11-27)

- **Python scripts without an extension are scored** (#3), by their
  shebang, as shell scripts already were: `python`, `python3`,
  `python3.12` at any path (a venv's too) or via `env`, and
  `env -S uv run --script`. Virtual environments (any folder with a
  `pyvenv.cfg`) are skipped with the default excludes, so pip's
  generated `bin/` scripts aren't scored. Project scores can change
  where such scripts exist.

- **Unknown names in `aihealth: disable=` comments are reported** (#6):
  a typo, or a reason without ` -- ` (`disable=x because tests`), used
  to switch nothing off without a word. `scan`, `delta`, `scan FILE` and
  the MCP tools now list them with their line, and JSON has
  `unknown_suppressions` per file. Scores are unchanged.

## 0.6.0 (2026-11-27)

- **Kotlin** (`*.kt`): functions (top-level, members, extensions,
  local), secondary constructors, `init` blocks, property accessors and
  lambdas bound to a name are scored; methods of object expressions and
  enum constants on their own, Kotest/Spek closures as test units
  (`[kotlin] test_closure_calls`). Classes, data/sealed/value/enum
  classes, interfaces, objects and companions are classes; accessors and
  interfaces are left out of Low Cohesion. In `@Composable` functions,
  lambdas passed to a capitalised call (layout) add no cognitive nesting,
  and capitalised calls feed Deep Widget Tree; `?.`, `?:` and `!!` add no
  complexity; parameters with a default value count half for Excess
  Arguments. `.kts` scripts are not scored yet. Other languages score
  as before. Contributed in #5.

## 0.5.1 (2026-11-25)

- **`aihealth config --file FILE`** (MCP `list_config(file=...)`) shows
  the values one file is scored with, and which `[[overrides]]` table
  set each one. `text` and `json` only.

## 0.5.0 (2026-11-25)

- **Per-path overrides**: `[[overrides]]` tables in `.aihealth.toml` set
  `weights` and `thresholds` for the files their `paths` globs match
  (for example `code_duplication = 0.25` for `tests/*`). They apply in
  scan, delta, the hooks, the MCP tools and the dashboard's file view.
  Configs without overrides score exactly as before, and their saved
  scans keep the same config hash.
- **`aihealth config [PATH]`** and the MCP tool **`list_config`** list
  every `.aihealth.toml` setting with its default, the project's value
  and what it means: `text`, `json` (one entry per key, for agents) or
  `toml` (a complete commented config file that loads back unchanged).

## 0.4.0 (2026-11-23)

- **Java** (`*.java`): methods, constructors, initializers and lambdas
  bound to a name are scored; methods of anonymous classes and enum
  constants on their own. Classes, interfaces, enums and records are
  classes; accessors (getters, setters, fluent setters) and interfaces
  are left out of Low Cohesion. Java 25 `import module`, statements
  before `super(..)`/`this(..)` and annotated varargs
  (`Object @Nullable ... args`) are parsed. Maven's
  `target/generated-sources/` is excluded by default.
- **Go**: generic methods (Go 1.27) and `new(expr)` (Go 1.26) now parse,
  so files using them score fully instead of reporting syntax errors and
  losing functions to recovery (in the Go 1.27 standard library: 12 of
  7,975 files change). Other Go files and other languages score as
  before.

## 0.3.1 (2026-11-13)

- Simpler install: the README leads with one route (clone, `make setup`,
  optional `make link` to put `aihealth` in `~/.local/bin`), other ways
  after it. New Makefile targets `help` (the default), `link` and
  `unlink`; AGENT-INSTALL.md "For you" offers the clone route too. Scores
  unchanged.

## 0.3.0 (2026-11-13)

- **Go** (`*.go`): functions, methods (one class per receiver type and
  file), named `func` values and `t.Run` subtests are scored. Error checks
  that only propagate (`if err != nil { return .., err }`) add no
  complexity, like Rust's `?`; `[go] count_error_checks = true` counts
  them. New language, so a minor release: other languages
  score as before.

## 0.2.2 (2026-11-09)

- `aihealth scan --report [FILE]` also writes a full report: `AI-HEALTH.md`
  (default, in the scanned project; renders on GitHub, with links to each
  file and line) or a self-contained `.html` page for a browser (light and
  dark, no scripts). Output only, scores unchanged.

## 0.2.1 (2026-11-08)

- Markdown reports keep names from scanned code intact: code spans
  survive backticks (shell blocks are named by their first line), and `|`
  in a path no longer splits a table row. Output only, scores unchanged.

## 0.2.0 (2026-11-07)

First tagged release. Everything since the 0.1.0 skeleton:

- **Languages:** Python, Dart/Flutter, Swift/SwiftUI, Rust,
  TypeScript/TSX, JavaScript/JSX, C, C++, Objective-C, Objective-C++,
  shell scripts (bash, sh, dash, ksh, zsh), Makefiles and CMake, through
  tree-sitter adapters. Scoring is calibrated on about 100 open-source
  corpora.
- **Modes:** `aihealth scan` (directory or one file) and `aihealth delta`
  (working tree, staged, or a commit range, with a verdict and exit code),
  in text, markdown and JSON.
- **Agent integration:** an MCP server (`review_changes`, `score_file`,
  `preview_change`, `scan_project`, `explain_smell`), and Claude Code hooks
  (post-edit and stop). Install in a project's venv, per project or per
  user (`AGENT-INSTALL.md`).
- **History and dashboard:** SQLite scan history with migrations
  (`aihealth history`), and a FastAPI dashboard with trends, a treemap and
  per-file views (`aihealth serve`).
- **Hardening** (see `AUDIT-REPORT.md`): git option injection and
  `core.fsmonitor` closed, the dashboard's host and origin checks, frame
  protection and SRI, a file-size limit in every mode, linear-time source
  preparation, a guarded zsh parser, pinned dependency ranges, and CI on
  Python 3.11–3.13.
- Saved scans record the parser and grammar versions, and `aihealth
  history` and the dashboard trends mark where they changed.
