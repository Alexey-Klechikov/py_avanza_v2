---
name: document-repo
description: "Align this repository's documentation (README.md, CLAUDE.md, .claude/rules/, the repository skills' additions, diagrams/) with a set of changes: find facts the changes made missing, stale, or contradicted, verify them against code, and fix them in place with the smallest edit, putting each fact in its one home. Arguments: a git revision range (default upstream..working tree) and optionally the changed files. The only definition of the documentation method; the `claude-documentation-alignment` pre-push hook runs it through the `repo-documenter` agent."
---
<!-- Inherits .claude/base/skills/document-repo/SKILL.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Follow [the shared `document-repo` skill](../../base/skills/document-repo/SKILL.md) exactly: read it in full first;
it is your procedure and output contract. The additions below are this repository's: apply them as part
of it, and where they are more specific than the shared skill, they win.

## Repository additions

- README.md covers running the bot: setup, credentials, the signal source and its settings, the live loop and paper
  mode, end-of-day and end-of-week tasks, indicator tuning, studies worth keeping, and deployment.
- CLAUDE.md keeps its Map section (entry points, layers, where state lives): keep it in step when modules move or
  change role.
- Required pairs: a change to `src/apis/avanza/client/client.py`, `src/config/settings.py`,
  `src/services/storage/operators.py`, `src/tasks/shared/weighted_model.py`, `src/task_*.py`, or
  `.github/workflows/deploy.yaml` needs README.md and CLAUDE.md checked; a change to `pyproject.toml`,
  `.pre-commit-config.yaml`, or `.claude/` needs CLAUDE.md checked. With a shell, start with
  `python3 .claude/hooks/check_documentation_alignment.py` (for a pushed range, set `PRE_COMMIT_FROM_REF=<sha>
  PRE_COMMIT_TO_REF=HEAD`) as the routing signal.
- Placement example: a new trading setting changes README.md's settings description and, when it adds a contributor
  pitfall, `pyavanza-config.md`. A new rule for writing indicators goes in `pyavanza-strategies.md` only.
- The business-logic record (Docmost) is not documentation here: the `business-logic-log` hook keeps it.
- Generated files: `uv.lock` and `src/config/*_weighted_model.json` need documentation only when their schema or path
  changes.
