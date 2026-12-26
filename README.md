[![CI](https://github.com/epatel/ai-health/actions/workflows/ci.yml/badge.svg)](https://github.com/epatel/ai-health/actions/workflows/ci.yml)
[![Audit](https://github.com/epatel/ai-health/actions/workflows/audit.yml/badge.svg)](https://github.com/epatel/ai-health/actions/workflows/audit.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/epatel/ai-health/badge)](https://scorecard.dev/viewer/?uri=github.com/epatel/ai-health)
[![Code health](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/epatel/ai-health/badges/aihealth.json)](https://github.com/epatel/ai-health)

<a href="https://claude.ai"><img src="made-with-claude.png" height="32" alt="Made with Claude"></a>

# aihealth

Code health estimates (1–10, CodeScene-style) for **Python**, **Dart/Flutter**,
**Swift/SwiftUI**, **Rust**, **Go**, **Java**, **Kotlin/Compose**, **TypeScript/TSX**, **JavaScript/JSX**, **C**, **C++**,
**Objective-C** / **Objective-C++**, **shell scripts** (bash, zsh), **Makefiles** and **CMake**,
built as feedback for AI coding agents.

- **delta**: did this change make the code healthier or worse? Verdict, score before → after,
  new/worsened smells with `path:line` and fix hints. Exit code 1 when health degraded
  (small regressions are listed but don't fail: `[delta] min_regression`).
- **scan**: overview of a codebase. Project score, worst files, top refactoring targets.
- **MCP server**: the same, as tools an agent calls itself.

Scores come from 13 explainable code smells: Brain Method, Large/Complex Method, Cognitive
Complexity, Deep Nesting, Bumpy Road, Excess Arguments, Complex Conditional, Deep Widget
Tree (Flutter, SwiftUI, Compose, JSX), Large File, Low Cohesion, Primitive Obsession and Code Duplication. Bands:
healthy ≥ 9, warning 4–9, alert < 4.

## Install

Needs Python 3.11+ and git 2.24+. macOS ships Python 3.9: install a newer one first
(`brew install python`), and `make setup` uses it. For another interpreter, name it:
`make setup PYTHON=/path/to/python3`.

```sh
git clone https://github.com/epatel/ai-health && cd ai-health
make setup   # creates .venv and installs aihealth into it
make link    # optional: symlink aihealth into ~/.local/bin (PREFIX=... to change)
```

The clone runs whatever is checked out. Scores can change between releases (see
[CHANGELOG.md](CHANGELOG.md)), so for the same scores everywhere check out a release first:
`git checkout v0.8.1`. `make help` lists the other targets.

**Other ways:** a global tool, or into the venv of the project you want to check:

```sh
uv tool install "git+https://github.com/epatel/ai-health@v0.8.1"   # or: pipx install "git+..."
.venv/bin/pip install "git+https://github.com/epatel/ai-health@v0.8.1"   # in your project
```

The examples below write `aihealth`; with a project-venv install that is `.venv/bin/aihealth`.

**Use it with Claude Code** (MCP server, hooks): [AGENT-INSTALL.md](AGENT-INSTALL.md) lists
the exact commands and file changes, plus a short prompt that has your agent do them.

## CLI

```bash
aihealth delta                      # working tree (incl. untracked) vs HEAD
aihealth delta --staged             # staged changes only
aihealth delta --base main --head HEAD lib/   # a commit range, limited to lib/
aihealth delta --format markdown    # agent-oriented output (also: text, json)

aihealth scan path/to/repo --format markdown --max-findings 20
aihealth scan . --fail-under 7      # CI gate on the project score
aihealth scan src --base main       # src/'s score vs main: exit 1 if it dropped more than [scan] max_drop
aihealth scan src --base v1.0 --head HEAD   # between two commits, the working tree aside
aihealth scan . --report            # full report in AI-HEALTH.md (renders on GitHub)
aihealth scan . --report ai-health.html   # the same as a self-contained page for a browser
aihealth scan . --format badge      # shields.io badge JSON: BADGE.md puts it in your README
aihealth scan src/app.py            # one file (also: x.dart, main.rs, app.tsx, app.js, x.c, x.cpp, x.m, x.sh, bin/deploy, Makefile, CMakeLists.txt)
```

`scan PATH --base REV` scores PATH as committed at REV and in the working tree (or at
`--head REV`), both with the current `.aihealth.toml`, and lists the files that moved the
score, those lowering it most first. `delta` judges each changed file; this gates the
whole path, so a drop spread thinly over many files, or a healthy file deleted, fails
too. It exits 1 when the score drops by more than `[scan] max_drop` (default 0.1).
`--fail-under`, `--report` and `--save` apply to the working-tree side.

## History

```bash
aihealth scan . --save     # store in .aihealth/health.db (self-gitignored)
aihealth history           # score per saved scan, Δ, config, aihealth and parser changes
```

## Dashboard

```bash
aihealth serve --repo path/to/repo     # http://127.0.0.1:8765
```

It shows an overview (score, trend, where the penalty comes from, worst files), a treemap
(area = lines of code, colour = health), and per-file findings and function metrics. "Scan now"
runs and saves a scan. Charts load ECharts from a CDN (pinned, with an integrity hash).

The dashboard has no authentication and is meant for your own machine (the default
`--host 127.0.0.1`). It accepts only requests addressed to that host (so another website
can't read it through DNS rebinding), refuses "Scan now" posts from other sites, and can't
be framed. `--host 0.0.0.0` makes it reachable from the network; `serve` then prints a
warning.

## MCP server (Claude Code and other agents)

Register it for a project (run inside that project; the server analyses its working directory).
With aihealth in the project's venv, add to `.mcp.json` in the repo root:

```json
{ "mcpServers": { "aihealth": { "command": ".venv/bin/aihealth", "args": ["mcp"] } } }
```

With a global install: `claude mcp add aihealth -- "$(command -v aihealth)" mcp`.

Tools:

| Tool | Use |
|---|---|
| `review_changes` | Delta of uncommitted (or `staged`) changes vs `base`. Call after editing |
| `preview_change` | Score proposed `content` for a file against the current file without writing it |
| `score_file` | All smells in one file |
| `scan_project` | Project overview; with `base` (and `head`), the path's score compared with that revision |
| `explain_smell` | What a smell measures and how to fix it |
| `list_config` | Every `.aihealth.toml` setting: default, project value, meaning (`output="toml"`: a commented config file; `file`: one file's values and which override set them) |

All tools return markdown by default (`output: "json"` for machine use).

## Automatic feedback in Claude Code (hooks)

Instead of relying on the agent to remember, let Claude Code run aihealth itself. Add to the
project's `.claude/settings.json` (this form uses the project's venv and does nothing when
aihealth isn't installed there; for a global install see [AGENT-INSTALL.md](AGENT-INSTALL.md#hooks)):

```json
{
  "hooks": {
    "PostToolUse": [
      { "matcher": "Edit|Write",
        "hooks": [{ "type": "command", "command": "a=\"$CLAUDE_PROJECT_DIR/.venv/bin/aihealth\"; [ -x \"$a\" ] && \"$a\" hook post-edit || true" }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "command": "a=\"$CLAUDE_PROJECT_DIR/.venv/bin/aihealth\"; [ -x \"$a\" ] && \"$a\" hook stop || true" }] }
    ]
  }
}
```

- **post-edit**: after each edit of a supported file, checks that file against HEAD. Silent
  unless it got worse; then Claude gets the regressions with fix hints next to the edit result.
- **stop**: when Claude is about to finish, checks all uncommitted changes. If health degraded,
  Claude gets one more turn to fix them (or to say why they are intended). It never fires twice
  in a row, so it cannot loop.
- Both report an invalid `.aihealth.toml`, since nothing is checked until it is fixed.
- Otherwise both fail open: outside a git repo, for other languages, or on any other error
  they do nothing.

## Swift

`*.swift` files are scored with the generic smells; nothing is Swift-only.

- **Units**: functions, methods, `init`/`deinit`, operators, subscripts, computed-property
  getters/setters and `willSet`/`didSet` observers. Local functions and local types are
  scored on their own; closures stay part of their function. `#Preview { }` blocks and
  Quick-style `describe`/`context`/`it` closures are units too (configurable).
- **Types**: struct, class, enum, actor and extension are all classes for Low Cohesion
  (stored, non-`static` properties are the state).
- **Parameters** with a call-site label count half for Excess Arguments; `_ x` counts
  fully.
- **SwiftUI**: nesting of view calls (`VStack { HStack { Text(...) } }`) is the Deep
  Widget Tree depth. View-builder closures don't add cognitive nesting (they are layout,
  not control flow); `Task { }` and `.map { }` closures do. `body` uses the normal Large Method limit (measured below).
- **Skipped**: `.build/`, `Pods/`, `DerivedData/`, `*.docc/` (tutorial step files),
  `*.generated.swift` and SwiftGen/Sourcery output.
- Very new or stdlib-internal syntax (`@_lifetime`, `__owned`) and `f(())` are not in
  the grammar yet: such files report "syntax errors", and the rest of the file is still
  scored.

## Rust

`*.rs` files are scored with the generic smells.

- **Units**: functions, methods in `impl` and `trait` blocks (default bodies), and items
  nested in a function. Closures stay part of their function. Modules prefix qualnames
  (`net::http::post` is `net.http.post`). `self` isn't counted as a parameter.
- **`impl` and `trait` blocks** are classes. Low Cohesion is measured per `impl` block
  through `self.x`; traits (no state) and builder setters (`fn x(mut self, ..) -> Self`)
  aren't judged.
- **Branching**: `else if`, `match` arms (`_` is the default), `let … else` (counts once,
  like a guard), let-chains (`if let Some(x) = y && x > 0`), labeled `break 'outer`. The
  `?` operator adds nothing.
- **Unit tests** in `#[cfg(test)] mod tests` are left out of the score by default (no
  units, lines or duplication), so a file is judged on its production code, as in
  languages with separate test files. Integration tests in `tests/` are scored. Set
  `score_test_modules = true` under `[rust]` to include them.
- **Skipped**: `target/debug/`, `target/release/` and files marked `@generated`.
- Code inside macro invocations (`quote! { }`, `tokio::select! { }`) is opaque to the
  parser and not scored.

## Go

`*.go` files are scored with the generic smells.

- **Units**: functions, methods, functions bound to a name (`var f = func(..)`,
  `f := func(..)`) and subtest closures (`t.Run("name", func(t *testing.T) {..})`, the
  callee names are configurable). Other `func` literals (goroutines, `defer func()`,
  callbacks) stay part of their function.
- **Receiver types** are classes: a file's methods on `*T` and `T` form one class, and Low
  Cohesion is measured through the receiver (`r.x`, `r.m()`).
- **Branching**: `else if`, `switch`, type switches and `select` (`default` is not a
  path; a case listing several values is one path), labeled `break`/`continue`, `goto`.
- **Error checks** that only propagate (`if err != nil { return .., err }`, also with an
  `if err := f(); ...` initializer) add nothing, like Rust's `?`. They are 7–19 % of all
  `if`s in real code. An error check that handles the error (logs, retries, has an `else`)
  counts as a normal branch. Set `count_error_checks = true` under `[go]` to count them all.
- **Skipped**: generated files (`// Code generated ... DO NOT EDIT.`, the Go convention).
  `vendor/` is not skipped by default: add it to `[scan] exclude` if you vendor.
- Generic methods (`func (r *Rand) N[T any]()`, Go 1.27) and `new(expr)` (Go 1.26) are not in
  the grammar yet; the adapter rewrites them before parsing, so they score like other code.

## Java

`*.java` files are scored with the generic smells.

- **Units**: methods, constructors (record compact constructors too), static and instance
  initializers, and lambdas bound to a name (`Runnable task = () -> {..}`, fields too).
  Methods of anonymous classes and enum constants are scored on their own, named after the
  enclosing unit (`process.Comparator.compare`), so a method full of listeners isn't one
  giant function. Other lambdas stay part of their method.
- **Classes**: classes, interfaces, enums and records, nested and local ones too. Low
  Cohesion sees fields used bare or through `this` (record components are fields).
  Interfaces have no state and aren't judged, and neither are accessors: getters, setters
  and fluent setters (`this.x = x; return this;`) each touch one field by design.
- **Branching**: `else if`, both switch forms (`case ->` and `case :`; `default` and
  `case null, default` are not paths), `catch`, ternaries, labeled `break`/`continue`.
- **Skipped**: generated files (`@Generated`, protobuf's `DO NOT EDIT`), Maven's
  `target/generated-sources/` and Flutter's `GeneratedPluginRegistrant.java` (its marker
  comes after the imports). Tests in `src/test/java` are scored like other code.
- Java 25's `import module` and statements before `super(..)`/`this(..)` are not in the
  grammar yet, nor are type annotations before varargs or array brackets
  (`Object @Nullable ... args`); the adapter rewrites them before parsing.

## Kotlin

`*.kt` files are scored with the generic smells. Gradle scripts (`*.kts`) are not scored yet.

- **Units**: functions (top-level, members, extensions as `String.shout`, local), secondary
  constructors, `init` blocks, property getters and setters, and lambdas or anonymous
  functions bound to a name (`val onClick = { .. }`). Methods of object expressions and enum
  constants are scored on their own, named after the enclosing unit (`start.Runnable.run`,
  `Status.OPEN.next`). Kotest and Spek closures (`describe`, `it`, `test`, `should`, ...)
  are test units, like Dart's; configure them with `[kotlin] test_closure_calls`. Kotest's
  string styles (`"adds" { }`, `"a" should { }`) aren't calls by name and stay part of the
  spec. JUnit and kotlin.test methods are ordinary methods.
- **Classes**: classes (data, sealed, value, enum), interfaces, objects and companion
  objects. Low Cohesion sees `val`/`var` constructor parameters and body properties used
  bare or through `this`; interfaces and accessors (property getters and setters, functions
  that only return or store one property) aren't judged.
- **Branching**: `if`/`else if` (also as expressions), loops, `catch`, `when` branches
  (`else` is not a path; `0, 1 ->` is one), `when` branch conditions and guards
  (`is X if c ->`) can be Complex Conditionals, labeled `break@`/`continue@`. `?.`, `?:` and
  `!!` add nothing (null plumbing, as `??` elsewhere).
- **Compose**: in composable code (`@Composable` functions, `setContent { }`, lambdas bound
  to a `@Composable` property), a lambda passed to a capitalised call
  (`Column { }`, `Card(onClick = { })`) is layout and adds no cognitive nesting, like SwiftUI
  view builders, and capitalised calls feed Deep Widget Tree. Elsewhere they are constructors
  and SAM conversions (`Comparator { }`) and count as usual. Effects (`LaunchedEffect`, `DisposableEffect`, `SideEffect`) and
  lowercase calls (`let`, `map`, `forEach`, `launch`) keep the usual closure nesting.
- **Excess Arguments**: a parameter with a default value counts half (callers skip it or
  name it, as with `modifier: Modifier = Modifier`).

## TypeScript

`*.ts`, `*.mts`, `*.cts` and `*.tsx` files are scored with the generic smells.

- **Units**: function declarations, class methods (incl. `constructor`, getters and
  setters), functions assigned to a name (`const f = () => {}`, class fields like
  `onClick = () => {}`, methods of a named object literal `const api = { get() {} }`),
  `export default` functions, and closures passed to `describe` / `it` / `test` /
  `beforeEach` / … (configurable). Inline callbacks (`xs.map((x) => …)`) stay part of
  their function. Nested named functions are scored on their own.
- **Branching**: `else if`, `switch` (`default` is not a path), `catch` (`finally` adds
  nothing), ternaries, labeled `break`/`continue`, and `&&` / `||`, including JSX
  conditional rendering (`{open && <List />}`). `??` and `?.` add nothing.
- **JSX** (`.tsx`): element nesting is the Deep Widget Tree depth.
- **Skipped**: `*.d.ts` declaration files and `node_modules/`.

## JavaScript

`*.js`, `*.mjs`, `*.cjs` and `*.jsx` files are scored like TypeScript (same unit rules,
same branching, JSX depth in any file), with one addition: functions **assigned** to a
name are units too, because CommonJS and pre-class code define them that way:
`module.exports = { format() {} }` (`module.exports.format`), `app.handle = function handle()
{}` (`app.handle`), `Router.prototype.route = function () {}` (`Router.route`).
Parameters are untyped, so Primitive Obsession doesn't apply. `*.min.js` and `*.bundle.js`
are skipped. Flow-annotated JavaScript isn't supported (it parses with errors).

## C, C++, Objective-C and Objective-C++

`*.c`, `*.cpp`/`*.cc`/`*.cxx`, `*.hpp`/`*.hh`/`*.hxx`, `*.m`, `*.mm` and `*.h` files are
scored with the generic smells. One adapter covers the four languages, because a `.h` header
can be any of them: it is parsed as Objective-C if it has `@interface`/`@implementation` or
`#import`, as C++ if it has `namespace`, templates, class bodies or `::`, as Objective-C++
if it has both, and as C otherwise.

No grammar parses Objective-C++, so `.mm` files are read with the Objective-C grammar
after `a::b` is rewritten to one identifier (names still read `A.f` for `A::f`). C++
syntax the grammar doesn't know (lambdas, templates, braced initializer lists) leaves
parse errors; methods inside them are still found, but about 9 % of `.mm` code lines
end up outside any scored function.

- **Units**: every function definition (also inside `#if` blocks, `extern "C"`,
  namespaces, class bodies and code the grammar failed to parse), C++ methods defined in the class (`Cart.add`) or out of
  line (`int Cart::discount()` → `Cart.discount`), constructors, destructors and operators,
  and Objective-C methods named by selector (`Greeter.greet:times:`). Namespaces prefix
  names. Lambdas and blocks stay part of their function.
- **Branching**: `else if`, `switch` (`default` is not a path), loops including range-for,
  `catch` / `@catch`, ternaries, `&&` / `||`, and `goto` (+1, as SonarSource specifies).
  `#if` / `#ifdef` add nothing: they are compile-time.
- **Parameters**: Objective-C selector parameters are labelled, so they count half for
  Excess Arguments. For Primitive Obsession, `int`, `char *`, `size_t`, `std::string`,
  `NSString *` and friends are primitive; `std::vector<Order>` is judged by `Order`.
- **Cohesion**: C++ classes are judged only when all their methods are defined in the
  class body (out-of-line methods usually live in another file). Objective-C uses instance
  variables, `self.x` and `[self method]`.
- **Macros**: the grammars see the source without its `#if`/`#else`/`#endif` lines (both
  branches as one), with `typedef NS_ENUM(...)` read as an enum and lines holding only an
  ALL_CAPS macro (`Q_OBJECT`, `NS_ASSUME_NONNULL_BEGIN`) blanked. Macros the grammar
  still can't expand leave local parse errors, so parse errors aren't reported.
- **Skipped**: protobuf `*.pb.cc`/`*.pb.h`, Qt `moc_*.cpp`/`qrc_*.cpp` and anything
  marked "All changes made in this file will be lost" (uic), flex/bison output.
  Vendored folders (`third_party/`, `vendor/`) are scored: add them under `[scan] exclude`.

## Shell scripts

`*.sh` and `*.bash` files, and **extensionless files whose first line is a `sh`, `bash`,
`dash` or `ksh` shebang** (`bin/deploy`, `libexec/rbenv-init`), are scored with the generic
smells. So is **zsh**: `*.zsh`, `*.zsh-theme`, zsh shebangs and completion/autoload
functions (`_docker`, starting with `#compdef` or `#autoload`).

Extensionless files with a **Python shebang** are scored as Python: `python`, `python3`,
`python3.12` at any path (a venv's too) or via `env`, and `env -S uv run --script`.
Virtual environments (folders with a `pyvenv.cfg`, whatever their name) are skipped, so
pip's generated `bin/` scripts aren't scored; `[scan] use_default_excludes = false` keeps them.

- **Units**: functions (`f() { ... }`, `function f { ... }`), wherever they're defined, named
  plainly because shell functions are global; and top-level `if` / `for` / `while` /
  `until` / `case` blocks (zsh also `repeat`, `select`, `for x (a b)`), named by their
  first line. zsh anonymous functions (`() { ... }`) are units named `(anonymous)`.
  Plain top-level commands aren't units, as in CMake.
- **Branching**: `elif`, `case` arms (`*)` is not a path), loops, `&&` / `||` in command
  lists and in `[[ ]]`, arithmetic ternaries, and `break 2` / `continue 2` (+1, like a
  labeled jump). Guards like `cmd || die` count; they are 3 % of the cognitive points in
  the calibration corpora.
- **Skipped**: scripts generated by autoconf (`configure`), `config.status` and libtool.
  Parse errors aren't reported (the grammar has gaps, such as `$` inside backticks).
- **zsh parsing**: the zsh grammar is young. Each zsh file is parsed with both the zsh
  and the bash grammar, and the tree that loses fewer lines wins; the zsh grammar runs
  in a forked child with a time limit first, because some input sends it into
  an endless loop. About 3 % of zsh lines are still unscored (parse errors), and short
  forms (`if [[ x ]] { ... }`, `while x { ... }`) aren't understood.

## Makefiles

`Makefile`, `makefile`, `GNUmakefile` and `*.mk` files are scored with the same smells,
mapped onto make:

- **Rules with a recipe** are the "functions". The recipe is parsed as shell (bash), so long
  recipes (Large Method), nested `if`/`for` shell logic (Deep Nesting, Cognitive Complexity)
  and `&&`/`||` chains in conditions are measured on the real Makefile lines.
- **`define` blocks** are scored as canned shell recipes, or as make templates when they
  contain make syntax.
- **Top-level `ifeq`/`ifdef` blocks**, and variables built with `$(if)`, `$(or)`, `$(and)`
  or `$(foreach)`, are scored for their make-level branching.
- **Copied recipes** show up as Code Duplication. Fix hints suggest make remedies:
  pattern rules, `define` + `$(call)`, moving shell into a script file.
- **Missing .PHONY** (Makefile-only smell): targets that never create a file of their
  name (`clean`, `test`, `all`) but aren't listed in `.PHONY`. If a file or directory with
  that name ever exists, `make test` silently does nothing. The check is conservative:
  targets writing `$@` or mentioning their own name, names with `.`/`/`/`%`/`$`, empty
  `FORCE:` rules and special targets are skipped, and `.PHONY: $(VARS)` is expanded from
  the file's own assignments (nothing is reported if it can't be expanded).

## CMake

`CMakeLists.txt` and `*.cmake` files are scored like Makefiles:

- **Units**: `function()` and `macro()` definitions (also inside top-level `if` blocks),
  and top-level `if` / `foreach` / `while` blocks, named by their header
  (`if(WIN32 AND NOT MINGW)`). Plain top-level commands (`set`, `add_library`) aren't
  units, like Make assignments.
- **Branching**: `if` / `elseif` / `else`, loops, and `AND` / `OR` in conditions.
  Commands are case-insensitive (`IF()` works too).
- **Hints** suggest CMake remedies: a `function()` for repeated commands, `include()`d
  files or `add_subdirectory()` for long blocks, generator expressions for platform chains.
- **Skipped**: `CMakeFiles/`, `cmake-build-*/`, `_deps/` (FetchContent), files marked
  "Generated by CMake", and `configure_file()` templates (`*.h.cmake`).

Generated files (automake, CMake, qmake, Qt, bison output, and in every language anything marked
"DO NOT EDIT" or "@generated" in its leading comments, before the first line of code; a marker
in a string or further down doesn't count) are skipped unless `[scan] skip_generated = false`,
and so are files over 1 MB (`[scan] max_file_kb` in
`.aihealth.toml`), in scan, delta, the hooks and the MCP tools: parsing one can take seconds.
Delta reports list them as "Not scored" with the reason, and the MCP tools return an error.
Scoring one file by hand (`aihealth scan big.py`) has no limit.

To name generated code explicitly instead of detecting it, turn detection off and list the
paths as excludes:

```toml
[scan]
skip_generated = false                       # no marker detection
exclude = ["gen/*", "*.pb.go", "src/api/*"]  # generated code, not scored
```

## Configuration

Optional `.aihealth.toml` at the repository root. `aihealth config [PATH]` lists every setting
with its default, the project's value and what it means (`--format json` for agents,
`--format toml` for a complete commented config file that loads back unchanged; keep only the
keys you change). `--file FILE` shows the values one file is scored with, and which
`[[overrides]]` table (below) set each one. The MCP tool `list_config` returns the same
(`file` argument). A few common settings:

```toml
[thresholds]
large_method = 100

[weights]
primitive_obsession = 0          # 0 disables a smell

[scan]
exclude = ["legacy/*"]           # added to defaults (*.g.dart, *.freezed.dart, build/, ...)
skip_generated = false           # also score files marked generated (default: true)
max_drop = 0.0                   # scan --base REV fails on any drop (default: 0.1)

[duplication]
normalize = true                 # also find copies with renamed identifiers (default: false)

[dart]
test_closure_calls = ["group", "test", "testWidgets", "patrolTest"]

[swift]
test_closure_calls = ["describe", "context", "it"]   # default: Quick's full set

[rust]
score_test_modules = true        # include `#[cfg(test)]` modules (default: false)

[typescript]                     # .ts and .tsx
test_closure_calls = ["describe", "it", "test"]

[javascript]                     # .js, .mjs, .cjs and .jsx
test_closure_calls = ["describe", "it", "test"]

[kotlin]
test_closure_calls = ["describe", "it", "test"]   # Kotest / Spek specs

[go]
count_error_checks = true        # count `if err != nil { return .. }` (default: false)
test_closure_calls = ["Run"]     # `t.Run("name", func(t *testing.T) {..})`
```

Code Duplication compares tokens with literals collapsed (`pad(8)` matches `pad(16)`) but names
kept, so a copy whose variables were renamed isn't reported by default. `[duplication]
normalize = true` compares names as placeholders too (type-2 clones; keywords and operators
still have to match). On real code that finds 1.4–2× as many duplicated functions, so
scores drop a little; Makefiles keep their words either way.

`delta` also compares the changed code with the rest of the project, so a function copied from
a file you didn't touch is reported. It finds the other file by lines that are the same text;
a copy where nearly every line differs shows up only in a scan. Moved code is no copy.
`cross_file = false` limits both scan and delta to copies within a file.

Tune weights and thresholds for some files with `[[overrides]]` tables. Every table whose
`paths` match a file applies to it, later tables win. Paths are relative to the project root
and match like `[scan] exclude`. Only `weights` and `thresholds` can be overridden:

```toml
[[overrides]]
paths = ["tests/*", "legacy/*"]
weights = { code_duplication = 0.25 }   # 0 switches the smell off for these files
thresholds = { large_method = 120 }
```

Turn smells off for one file where they are imposed by an interface (e.g. CLI/JSON/MCP
boundaries) with a comment (strings and docstrings don't count):

```python
# aihealth: disable=primitive_obsession, excess_arguments -- MCP tools take JSON primitives
```

Names are the `[weights]` keys, separated by commas; a reason goes after ` -- `. A name
that is no smell (a typo, or a reason without ` -- `) switches nothing off, so `scan`,
`delta` and the MCP tools report it, in JSON as `unknown_suppressions`.

`delta` also lists suppressions the change adds (`new_suppressions`). They don't fail it,
but a smell hidden that way doesn't count as fixed. Nor does any gain in a file with more
syntax errors than before. When `.aihealth.toml` itself changed, `delta` says so, since both
sides are scored with the same config.

## Adding a language

All metrics, smells and scoring are language-neutral. A language is **one adapter file**
that tells the engine what the syntax tree means, plus tests that pin that meaning. Python
(`src/aihealth/lang/python.py`), Dart (`lang/dart.py`), Swift (`lang/swift.py`), Rust
(`lang/rust.py`), Go (`lang/go.py`), Java (`lang/java.py`), Kotlin (`lang/kotlin.py`), TypeScript (`lang/typescript.py`), JavaScript (`lang/javascript.py`, a
subclass for a grammar that shares node names) and C/C++/Objective-C(++) (`lang/cfamily.py`,
one adapter that picks a grammar per file) are the reference adapters; `lang/shell.py` is
the smallest, and shows units for top-level blocks. Copy the one whose language is closer.

### How the pieces fit

```mermaid
flowchart LR
    SRC[source file] -->|tree-sitter grammar| TREE[syntax tree]
    TREE --> EX["adapter._extract()<br/>Module / Class / Function / Param"]
    TREE --> ROLE["adapter.role(node)<br/>IF, LOOP, CATCH, LAMBDA, ..."]
    EX --> MET[metrics.py]
    ROLE --> MET
    MET --> SM[smells.py] --> SC[scoring.py]
```

The adapter answers two questions. **What are the functions, classes and parameters?**
That's `_extract`, which builds the model in `model.py`. **What does each node mean for
complexity?** That's the `roles` table plus a few hooks. Nothing else in the engine knows
about syntax.

### Steps

I'd do it in this order. Each step has a check before you move on.

1. **Spike the grammar first.** Grammars come from `tree-sitter-language-pack` (the name in
   `language` must match its grammar name). Write a fixture with *modern* syntax for the
   language, parse it, and dump the node types. Check that there are zero `ERROR` nodes,
   and note quirks: Dart, for example, puts a function body *next to* its signature
   instead of inside it. Add a test like `tests/test_parser_spike.py` that pins the node
   names you'll rely on, so a grammar upgrade fails loudly. Record the quirks in
   `cards/parser-choice.md`.

2. **Write the adapter** (`src/aihealth/lang/<name>.py`, subclass `LanguageAdapter`):

   | Part | What to provide |
   |---|---|
   | `language`, `extensions` | grammar name, file extensions |
   | `_extract(module)` | every scorable function as a `Function`: unique dotted `qualname`, `kind`, line span, `params`, and the **body node** (metrics walk only this). Classes, and their analogues (Go receiver types, Rust `impl` blocks, Swift extensions), become `Class`. Named nested functions become their own `Function` and are given the `STOP` role, so they aren't counted twice. |
   | `Param` | `named=True` for parameters that are named at the call site (Kotlin/Swift labels, Python keyword-only, Dart `{}`), which count half for Excess Arguments. `type_text` as written, or `None` if untyped. |
   | `roles` | node type → `Role`: `IF`, `LOOP`, `SWITCH`, `CASE` (non-default arms), `CATCH`, `TERNARY`, `LAMBDA` (closures), `STOP`, `COMPREHENSION`, `JUMP_LABEL`, `BOOL_EXPR` |
   | `role(node)` override | only where meaning depends on context: an else-if, a `default`/`_` arm, a catch body that is a sibling block, labeled jumps |
   | `else_if(node)` | only where the grammar wraps an else-if (Rust `else_clause > if_expression`): return the inner IF node |
   | `bool_token(node)` | `"and"`/`"or"` for `&&`/`\|\|`/`and`/`or` tokens. Count tokens, don't trust the tree shape (grammars disagree on precedence). |
   | `comment_types`, `block_types`, `bool_transparent` | for line counts, statement lists and condition detection |
   | `primitive_types`, `base_types()` | for Primitive Obsession; generics are judged by their type arguments (`List<Order>` is a domain type) |
   | `literal_types` | literal nodes that duplication detection normalises |
   | `member_refs(cls)` | which fields/methods each method touches (LCOM4 cohesion). It can return `{}` at first, which simply disables the smell. |
   | `widget_depth(body)` | optional UI-tree depth. It suits JSX, SwiftUI and Compose as well as Flutter. |
   | `grammars`, `_grammar_for()` | optional: further grammars and the per-file choice, when one extension can hold several languages (C-family `.h`). The choice becomes `module.language`. |
   | shebang routing | extensionless files are routed by content only for shell and Python scripts (`is_shell_head` in `lang/shell_zsh.py`, `is_python_head` in `lang/python.py`, both on `base.SHEBANG_PATH`); callers pass the file's first bytes as `head` to `is_supported` / `adapter_for` |
   | `_prepare(source, language)` | optional: what the grammar parses, same length and line breaks (the C family blanks `#if` lines and lone macros the grammars trip over) |

3. **Register it**: add the class to `ADAPTERS` in `src/aihealth/lang/__init__.py`. Add
   generated-file patterns to `DEFAULT_EXCLUDES` in `config.py`. If the language needs
   options (like Dart's `test_closure_calls`), add a config section and map it in
   `Config.adapter_options`.

4. **Golden metric tests.** Port the SonarSource cognitive-complexity examples
   (`sumOfPrimes` = 7, `getWords` = 1, `a && b && c || d || e && f` = +3), as in
   `tests/test_metrics.py`. Then add cases for the language's own constructs: else-if,
   default arms, closures, labeled breaks, pattern matching, error handling.

5. **Coverage check on real code.** Run the adapter over a large, well-known codebase in the
   language. There should be no crashes, every function-body node should be extracted, and
   it should be reasonably fast (Dart reached 100 % of 60,461 bodies across the Flutter SDK).
   Fix what's missed. The misses are usually unusual declaration forms.

6. **Calibrate.** Add a few well-regarded libraries and a few big, complex codebases to
   `CORPORA` in `scripts/calibrate.py`, then run it. Good libraries should land mostly
   *healthy* and complex code around 5–7. If a language idiom trips a threshold everywhere
   (as Flutter `build()` methods did for Large Method), add a targeted, measured exception
   rather than a global change, and record the numbers in `cards/code-health-model.md`.

7. **Dogfood and document.** Run `aihealth delta` on the adapter itself. Update this README
   and the language list at the top.

### Things to decide per language

- **What counts as a function**: arrow functions assigned to a name
  (`const f = () => {}` in TS/JS) should be scored as named functions, while inline
  callbacks stay part of their parent. Test-framework closures (`describe`/`it`, XCTest)
  likely deserve the Dart treatment, so a test file isn't one giant function.
- **Idiomatic branching**: Go's `if err != nil { return err }` would add a branch to every
  call. Measure its share in calibration before exempting it (Go does: 5–15 % of
  cognitive points; shell `cmd || die` doesn't: 3 %).
- **Named arguments**: where a name is required at the call site (Swift labels, Dart `{}`,
  Python keyword-only) the parameter counts half. Where naming is optional (Kotlin, C#),
  Kotlin counts only parameters with a default value half: callers skip or name those.
- **UI trees**: JSX, SwiftUI `body` and Compose `@Composable` functions map onto
  `widget_depth` and the Deep Widget Tree smell. Layout closures (SwiftUI, Compose) add no
  cognitive nesting; measure that on a UI codebase before and after.
- **Tests inside `src/`** (TypeScript `__tests__/`, `*.test.ts`): calibrate on library code
  only, or the test files' copy-paste dominates the numbers.
- **Tests in the same file** (Rust `#[cfg(test)] mod tests`): repetitive test code then
  lowers the production file's score. Rust leaves them out by default; check corpora with
  and without them.
- **Idioms that look like smells**: builder setters each touch one field (Low Cohesion),
  and stateless traits have no shared state. Exclude them from the metric, not globally.
- **Preprocessors and macros**: grammars can't expand them. Measure how much code ends
  up in ERROR nodes, and look at which constructs cause it before deciding; the C family
  blanks conditional directives (same byte offsets) rather than parsing `#if` blocks.
- **Operator precedence**: grammars can nest operators wrongly. Swift's puts `||` inside
  `a > b`, and parses `n * f(x)` as `(n * f)(x)`. Look through comparison nodes
  (`bool_transparent`) and look for callees in the rightmost operand, then pin both in tests.

## License

MIT, see [LICENSE](LICENSE).
