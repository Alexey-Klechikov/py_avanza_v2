---
name: refactor-code
description: "Behavior-preserving refactoring of changed code to the repository's code standard (the checks in the `review-code` skill): fix review findings, simplify, flatten nesting, reduce complexity, remove duplication, dead code, nested functions, and single-use or forwarding helpers, correct naming and public/private names, and harden security and performance, with small validated edits. Takes the scope, optionally review findings to fix, the behavior to preserve, and any focused validation to run. Adds no features."
---
<!-- Inherits .claude/base/skills/refactor-code/SKILL.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Follow [the shared `refactor-code` skill](../../base/skills/refactor-code/SKILL.md) exactly: read it in full first;
it is your procedure and output contract. The additions below are this repository's: apply them as part
of it, and where they are more specific than the shared skill, they win.

## Repository additions

- Public behavior to preserve, beyond the shared list: the weighted model JSON schema, watchlist naming, the dual path
  layout, `.env` variable names, Avanza and Yahoo payload shapes, `DRY_RUN` semantics, and backtest/live-loop parity
  (the backtest replays exactly what the live loop does).
- Layers and domains: code lives with the domain that owns it (`services/trading` exit rules, `services/storage`
  caching, `tasks/shared` what backtest and live share, `tasks/backtest` simulation, `tasks/trade` live orders) and is
  named in that domain's terms.
- Logic gaps to report rather than fix: unhandled empty data, missing sessions, or `None`; look-ahead in backtests;
  state that can drift between the backtest and the live loop.
- Security and performance sweep within the slice: secret leakage (logs, Telegram), order or watchlist paths outside
  the `DRY_RUN` gate, repeated broker calls or I/O.
- Validation: after each edit, the mirrored `uv run pytest tests/<package>/test_<module>.py` and
  `uv run python -m compileall src .claude`; at the end, `uv run pytest` and `uvx pyright`. Never run `src/task_*.py`
  or `-m integration` tests.
- Beyond renamed references, leave documentation to `repo-documenter`: name the documents likely affected.
