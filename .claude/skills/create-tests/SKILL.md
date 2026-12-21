---
name: create-tests
description: "Add focused pytest coverage that pins the current behavior of code: unit tests for each module's classes and functions in the test file the repository's layout assigns it, happy and failure paths. Finds uncovered or misplaced tests for unmerged changes (or a given scope) and adds or moves them without touching production code. Use when asked to create or revisit tests."
---
<!-- Inherits .claude/base/skills/create-tests/SKILL.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Follow [the shared `create-tests` skill](../../base/skills/create-tests/SKILL.md) exactly: read it in full first;
it is your procedure and output contract. The additions below are this repository's: apply them as part
of it, and where they are more specific than the shared skill, they win.

## Repository additions

- Layout, determinism, and the `integration` marker: [pyavanza-testing.md](../../rules/pyavanza-testing.md). The only
  integration file is `tests/apis/avanza/client/test_client.py`; never write a test that can reach the live account.
- Style: `unittest.TestCase` classes named `Test_<Subject>`, test names that read as the behavior
  (`test_sells_once_the_holding_time_is_up`), plain `assert`, and `patch.object(<module>, "<name>")` on the module
  under test; replace frozen settings with `dataclasses.replace(SETTINGS, ...)`.
- Commands: `uv run pytest tests/<package>/test_<module>.py`, then `uv run pytest` and `uvx pyright`.
