# Shared Contributor Guide

These conventions hold in every repository that copies `.claude/base/`. The repository's own `CLAUDE.md` imports this
file, adds what is specific to it (package manager, Python version, import root, layer map, validation commands,
safety constraints), and wins where the two differ.

## Working Agreement

- Keep changes focused on the requested behavior. Preserve unrelated user changes and existing public names unless the
  task requires otherwise; never reset, check out, or overwrite them.
- Follow the repository's existing abstractions and typed models, and keep logic in its owning layer.
- Before editing, find the narrowest code path that controls the behavior and a focused check that can disprove the
  change. Validate with the narrowest test first, then the full default suite before handing off. Run
  `pre-commit run --files <changed files>` after changing Python, YAML, JSON, TOML, or Markdown.
- Never validate by running anything the repository's `CLAUDE.md` marks as touching a live system (entry points that
  trade, pay, send, or deploy; integration tests against real accounts; scripts that rewrite data).
- Keep `README.md`, `CLAUDE.md`, `.claude/rules/`, the repository skills' additions, and `diagrams/` in step with your
  changes. What belongs where is defined once, in the `document-repo` skill.

## Imports And Configuration

- Import from the flat roots under the repository's import root (usually `src/`), never through the root itself
  (`from src....`), and import each name from the module that owns it, never through a re-export.
- Read configuration and secrets through the repository's settings module and secret source; never commit a secret,
  and never evaluate settings in a function default argument (evaluated at import).

## Cross-Cutting Conventions

- Datetimes are timezone-aware in the time zone the repository names (UTC unless its `CLAUDE.md` says otherwise); never
  mix naive and aware values.
- Never put secrets, tokens, credentials, signed URLs, or personal data in logs, exception messages, alerts, or
  responses. Log identifiers, enum values, and types.
- Cached factories (`@cache`, `@lru_cache`) are cleared by tests that change what they build.
- Default tests need no credentials, network, or live account; anything that does is marked and excluded by default.

## Code Shape

The full standard is the `review-code` skill (which `refactor-code` applies); write code that already meets it:
- At most two levels of control flow in a function body. Flatten with guard clauses and early returns first, then
  comprehensions for pure filter/map, `dict` dispatch instead of `if`/`elif` chains, named booleans, and finally a
  module-level helper for one cohesive job.
- No nested functions or classes, no single-use trivial helpers, no forwarding wrappers or speculative parameters,
  abstractions, retries, or settings that no real consumer needs.
- Stable shapes are typed models, not untyped `dict`s or `Any`. Module-internal names start with `_`.
- Conclusive names: the subject plus any qualifier that changes its meaning, units where they matter, `is_`/`has_` for
  booleans; no `data`, `tmp`, `res`, or abbreviations. Comments explain why, never what.
- No super-linear work over growing inputs: `set`/`dict` for membership, loop-invariant work hoisted, each file or
  remote resource read once per run.

## Formatting

`pre-commit` enforces Black and isort (`--profile black`) at line length 119, flake8 (max 119, ignoring `W503` and
`E203`; `F401` allowed in `__init__.py`), autoflake, and `add-trailing-comma`, plus whatever else the repository's
`.pre-commit-config.yaml` adds. Write code that already satisfies them: trailing commas in multi-line calls and
literals, pretty-printed JSON. Markdown in `.claude/base/` wraps at 119 characters (not tables, code, or
frontmatter); elsewhere keep each file's existing wrapping.

## Shared Claude Configuration

`.claude/base/` is the shared base: this file, the agents, skills, and rules every repository uses, the pre-push
hooks, and `bootstrap.py`, which wires a fresh copy into a repository. `.claude/base/MANIFEST` names its version and
files. Edit it only for a change every repository needs, bump the version, and copy the directory to the other
repositories; anything specific to one repository goes in that repository's own files:
- `.claude/skills/<name>/SKILL.md` inherits `.claude/base/skills/<name>/SKILL.md` and adds this repository's checks,
  invariants, vocabulary, commands, and examples under "Repository additions", which win where they are more
  specific.
- `.claude/agents/<name>.md` inherits `.claude/base/agents/<name>.md`; change its description, tools, or model there.
- `.claude/rules/base` links to `.claude/base/rules/`; the repository's own rules sit beside it in `.claude/rules/`.
- `.claude/pre-push.json` holds the hook settings that differ per repository.
- `CLAUDE.md` imports this file and adds only what this repository needs.

Who owns what, and how agents, skills, and hooks fit together: `.claude/base/rules/agent-configuration.md`.

## Pre-Push Hooks

`pre-commit install` installs the pre-push hooks of `.pre-commit-config.yaml`. Both Claude gates skip when the
`claude` CLI is missing (set `CLAUDE_CLI` if it is not on `PATH`), and block when a run fails or returns no verdict.
- `claude-documentation-alignment` (`.claude/base/hooks/pre_push_documentation.py`) runs `repo-documenter`, which
  fixes documentation the pushed changes made stale and leaves the edits uncommitted, blocking the push: review,
  commit, and push again (the audited state is recorded, so that push skips the gate).
- `claude-code-review` (`.claude/base/hooks/pre_push_review.py`) runs `code-reviewer` on the pushed changes; only
  `VERDICT: FAIL` blocks. `--pr` (or `pre-commit run claude-pr-review --hook-stage manual`) reviews the whole branch
  against the base branch.
- A blocked gate prints a paste-ready Claude prompt that fixes every blocking finding, reruns both gates, and commits.
  Pre-check with either script and `--working-tree`; bypass one gate once with `SKIP=<hook id> git push`.
