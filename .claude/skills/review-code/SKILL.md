---
name: review-code
description: "Review changed code in this repository (uncommitted changes, a commit range, branch, or PR) for security, correctness, performance, concurrency and state, architecture (layering, import direction, no cycles, reuse, proportionality), data model, compatibility, error handling, naming, structure (no nested functions, single-use trivial helpers, or forwarding wrappers), comments, public/private names, dead code, tests, types, nesting, and complexity. Read-only: reports actionable findings and ends with exactly `VERDICT: PASS` or `VERDICT: FAIL`, which the `claude-code-review` pre-push hook parses. Its checks are the repository's code standard, which `refactor-code` applies."
---
<!-- Inherits .claude/base/skills/review-code/SKILL.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Follow [the shared `review-code` skill](../../base/skills/review-code/SKILL.md) exactly: read it in full first;
it is your procedure and output contract. The additions below are this repository's: apply them as part
of it, and where they are more specific than the shared skill, they win.

## Repository additions

pyAvanza_v2 trades TSLA BULL/BEAR certificates on a live Avanza account: the live loop places real orders, so a missed
bug costs money. Layer map, entry points, and runtime: `CLAUDE.md`.

### Safety (each is High)
- A path that bypasses `DRY_RUN`, places or cancels orders, or mutates watchlists unexpectedly; a change to order
  timing or exits in `task_trade.py`, `tasks/trade/main.py`, or `tasks/trade/states.py` that is not argued safe;
  unbounded broker retries.
- Credentials or `.env` handling in `apis/avanza/client/client.py` weakened; a secret, TOTP seed, or account value
  reaching a log or a Telegram alert.

### Correctness
- Backtest/live parity: the live loop is the source of truth and the backtest follows it. Check changes to
  `tasks/shared/`, `services/trading/`, and `tasks/backtest/simulator.py` for drift between the two, look-ahead (a
  decision that uses a bar before it closes), bar-time off-by-one errors (a bar counts by its end time), and
  `SETTINGS.MULTIPLIER` used where the instrument's actual leverage applies. High.
- Time: the host runs on Stockholm time and bars are in Stockholm time (`CLAUDE.md` Pitfalls); that, not UTC, is this
  repository's time zone.
- A `pandas_ta` call whose keywords the library silently drops (`CLAUDE.md` Pitfalls).

### Performance and scale
- One process on one host, started once per trading day by cron; no multiple instances, so cross-instance state is
  not a finding, but a restart mid-session is.
- Hot paths: the live loop's polling and large DataFrame transforms (indicators, walk-forward, grid search). Report
  repeated Avanza or Yahoo calls, repeated reads of cached OHLCV or the weighted model, per-row pandas loops, and
  growth in grid or walk-forward combinations; off a hot path, state the scale you assume.
- Avanza calls stay sequential (no threads or `asyncio`).

### Architecture and contracts
- Layer rules and flat imports: `CLAUDE.md` Conventions, enforced by `tests/test_architecture.py`.
- Contracts: the weighted model JSON schema, watchlist naming, the dual local/host path layout, `.env` variable
  names, Avanza and Yahoo payload shapes, and cron and entry-point assumptions (all in `CLAUDE.md`). Accepted data
  models: Pydantic, `NamedTuple`, and frozen dataclasses, as in `client/models/` and `services/ta/strategies/models/`.

### Dead code
Also used without a call: `src/task_*.py` (cron), the `development.py` modes, and pytest fixtures.

### Validation
Run the mirrored `uv run pytest tests/<package>/test_<module>.py`, `uv run python -m compileall src .claude`, and
`uvx pyright` when types change. Never run `src/task_*.py` or `-m integration` tests: they can trade live, overwrite
cached data or the model, or send alerts.
