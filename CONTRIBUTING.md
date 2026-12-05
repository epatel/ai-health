# Contributing

Issues and pull requests are welcome. This page is the short path; it links to the details.

## Set up and check

```sh
make setup        # Python 3.11+; creates .venv (make help lists the targets)
make test         # one test: .venv/bin/pytest tests/test_cli.py::test_help_exits_cleanly
make lint         # ruff; make fmt formats
.venv/bin/aihealth delta --base origin/main   # your change must not add or worsen smells
```

CI runs the same checks on Python 3.11–3.14, plus `aihealth scan . --fail-under 9`.

## In your pull request

- **Tests** for new behaviour. Golden fixtures live in `tests/fixtures/`.
- **A line in `CHANGELOG.md`** if users can see the change. The maintainer picks the version
  and releases it.
- **Scores:** if the same code can score differently, say so and show it.
  `scripts/snapshot.py` compares every score before and after your change; the corpora are
  in [cards/calibration-corpora.md](cards/calibration-corpora.md).
- **Settings** go in `.aihealth.toml`, not in a new flag. See the design principles in
  [project-plan.md](project-plan.md).
- **Docs:** the README section and the [cards](cards/) your change touches. A new language
  follows [README "Adding a language"](README.md#adding-a-language).

## What happens next

CI on a first pull request waits until the maintainer approves the run. The maintainer reads
the whole diff before that. Report security problems privately: [SECURITY.md](SECURITY.md).

Working with an AI agent? [CLAUDE.md](CLAUDE.md) has the commands and the agent's rules, and
the Claude Code hooks in `.claude/` report code-health regressions after each edit.
