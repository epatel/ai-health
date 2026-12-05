---
name: design-system
description: Set up or extend a project's design-system definitions — color, spacing, typography/styles, and fonts — with light and dark themes and a theming structure ready for more variants. Emits a framework-agnostic token source plus CSS and/or Flutter adapters, and writes a self-contained context card documenting them. Use this whenever the user wants to scaffold design tokens, a theme, a color/spacing/type scale, dark mode, or a "design system" — even if they only mention one piece like "set up my colors" or "add dark mode tokens".
---

# Design System Setup

Establish a layered set of design tokens (color, spacing, typography, fonts, radii, shadows). Give it light + dark themes and room for more. Then emit the tokens as real files and document them as a context card.

## What this produces

1. `design-tokens.json` — the framework-agnostic source of truth (DTCG-style: `$value` / `$type`, aliases via `{group.token}`). The skill generates everything else from this file.
2. Adapter files for the target stack:
   - Web → `tokens.css` (CSS custom properties + theme switch)
   - Flutter → `app_tokens.dart` (`ColorScheme` + `ThemeExtension`s)
3. Agent documentation: a `design-system` card under `cards/` plus an index entry in `CLAUDE.md` if the project uses context cards, else a short section in `CLAUDE.md`.

The JSON is canonical. The adapters derive from it. When you run the skill again, it regenerates the adapters from the JSON, so make edits in the JSON.

## Token model

There are three layers:

- **primitives**: raw theme-independent values. Components never consume them.
- **semantic**: per-theme role aliases like `color.bg`, `color.accent`. Components read only this layer, and only this layer changes per theme.
- **component**: optional, deferred.

The order is primitives → semantic → component. Theming swaps the semantic layer. Primitives do not move.

Read `references/token-architecture.md` for the full model, naming rules, and the rationale behind the default scales before building.

## Procedure

### Step 0 — Orient

- Confirm the target stack (web, Flutter, or both). If the user does not state it, infer it from the repo (`pubspec.yaml` → Flutter, `package.json` / CSS → web). Then state the assumption.
- Locate output paths. Defaults: `design-tokens.json` at repo root or in an existing `tokens/`/`design/` dir. CSS goes next to the app's global styles. Dart goes under `lib/theme/`. Ask only if there is no obvious home.

### Step 1 — Inputs

Gather what the brand actually fixes, and default the rest from `assets/design-tokens.template.json`:

- Accent/brand color. A single seed hex is enough. If the user gives no full ramp, derive one.
- Heading + body font families (else a system stack).
- Anything explicitly specified (corner style, base spacing unit, density).

Do not block on a full brand spec. The template is a working neutral starting point. Ship that and let the user adjust the JSON.

### Step 2 — Build the layers

Start from `assets/design-tokens.template.json` and adapt:

- Replace the accent ramp with the brand's. If the user gave only a seed, regenerate `color.accent.*`.
- Set `font.family.*`.
- Keep both `semantic.light` and `semantic.dark` complete — every key present in one must exist in the other, or themes break on switch. Verify parity before writing.
- Adjust spacing/radius/type scales only if the user asked. The defaults are deliberately conventional.

### Step 3 — Emit adapters

Write `design-tokens.json` first (resolved, valid JSON). Then per target:

- **Web** — read `references/css.md`, emit `tokens.css`.
- **Flutter** — read `references/flutter.md`, emit `app_tokens.dart`.

Resolve aliases when emitting (the adapter files hold literal values, not `{...}` references). Keep names mechanical: `color.text-primary` → `--color-text-primary` / `AppColors.textPrimary`.

### Step 4 — Write the card

If the project has no `cards/` directory or card index, do not create one unasked. Instead add a section of at most ~15 lines to `CLAUDE.md`: file locations, that the JSON is canonical, and "components use semantic tokens only". Skip Step 5. Otherwise:

Read `references/card-format.md`, then write `cards/design-system.md` from `assets/design-system-card.template.md`. The card must be self-contained. Put these items inline, with no "see also" links:

- the token layers
- the light/dark semantic map
- file locations
- how to consume in each stack
- how to add a theme

If the card would exceed ~150 lines, split it by sub-trigger (`design-system-color`, `design-system-type`). Do not let it sprawl.

### Step 5 — Index entry

Append to `CLAUDE.md` under a shared-patterns/architecture section:

```
- [design-system](cards/design-system.md) — anything touching color, spacing, typography, theming, or component styling
```

Phrase the trigger as the situation, not the topic.

### Step 6 — Verify

- `design-tokens.json` parses. Every alias resolves to a real primitive.
- `semantic.light` and `semantic.dark` have identical key sets.
- Each emitted adapter compiles/lints in its stack.
- The card (if written) reads cold without any other card.

## Conventions

- Use lowercase, hyphenated semantic names (`text-primary`, `surface-raised`). Use numeric primitive steps (`neutral.500`, `space.4`).
- Components reference **semantic** tokens only. A primitive in component code is a smell — add a semantic token instead.
- One source of truth (`design-tokens.json`). A hand edit to an adapter is throwaway. The next regen overwrites it.
