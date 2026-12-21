---
paths:
  - "src/**/*.py"
  - ".claude/**/*.py"
---

# Python Conventions (pyAvanza)

The general code standard (nesting, complexity, naming, comments, structure) is "Code Shape" in `.claude/base/CLAUDE.md` and the `review-code` skill. This repository adds:

## Style
- Formatting also runs `pyupgrade --py311-plus`, so use `list[str]`, `dict[str, int]`, `X | None`.
- File order: models/classes, module constants, private `_helpers`, public entrypoints.
- Stable shapes are Pydantic models, `NamedTuple`s, or frozen dataclasses, like `client/models/` and `services/ta/strategies/models/`.
- In `src/`, log through `get_logger()` from `utils/logger/operators.py`; never `print` or ad hoc loggers. Hook scripts are stdlib-only and report via `print`.
- Indicator methods in `services/ta/indicators/` keep their full docstrings (what the indicator measures, defaults, references), and each indicator module keeps its `import pandas_ta as ta` (it registers the `DataFrame.ta` accessor).
- Names carry units where they matter (`move_bp`, `hold_bars`); `df` is not a name.

## Performance
- Read each OHLCV pickle or the weighted model once per run via `services/storage/operators.py` or `tasks/shared/weighted_model.py`; never fix repeated I/O with module-level mutable caches.
- Hoist indicator parameter, date, and resolution parsing out of loops; compute per-symbol or per-resolution values once, not per (symbol, strategy) pair.
- pandas: vectorize instead of `DataFrame.apply` on large frames; collect frames and `pd.concat` once; no needless `.copy()`.
- Avanza calls stay sequential: no threads or `asyncio` around trade, order, or watchlist calls; the client holds session/auth state and the live loop's timing is deliberate.
