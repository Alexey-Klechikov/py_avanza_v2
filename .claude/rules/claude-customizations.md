---
paths:
  - "CLAUDE.md"
  - ".claude/**"
  - ".pre-commit-config.yaml"
---

# Claude Code Customizations (pyAvanza)

Layout, ownership, agents, skills, and the shared gates: `.claude/rules/base/agent-configuration.md`. This repository adds:

- `CLAUDE.md` keeps a Map section (entry points, layers, where state lives). No nested `CLAUDE.md`; add one only for a subtree a rule can't express.
- `.claude/pre-push.json`: `uv.lock` and `src/config/*_weighted_model.json` are generated (listed to the gates, never diffed or code-reviewed; the gates skip when only they changed); the reviewer may run `uv run pytest -q` (about 2 s, credential-free).
- `business-logic-log` → `.claude/hooks/pre_push_business_log.py`, the third pre-push hook, advisory: always exits 0. The two gates before it set `fail_fast: true`, so a blocked push never records a change that never ships. Runs only for pushes to `refs/heads/main` (or `--working-tree`) whose changes touch `src/` or `deploy.yaml` beyond Markdown and the weighted model. Headless Claude without an agent, with `Read`/`Grep`/`Glob` and only `mcp__docmost__{get_page,list_child_pages,update_page}` through the user's `docmost` server from `~/.claude.json` (or `DOCMOST_MCP_CONFIG`), passed as `--mcp-config` with `--strict-mcp-config`. It updates the pyAvanza overview and Changelog (page IDs are constants in the script; an existing entry for the same commits is updated, not duplicated), prints `RECORDED:`/`FAILED:` lines and parses `BUSINESS_LOG_VERDICT: UPDATED|NONE|FAILED`; UPDATED or NONE records a pass. On failure it prints a paste-ready prompt to record the change by hand. Docmost's `create_page` ignores `parent_page_id` when given a body; follow it with `move_page`.
- `.claude/hooks/check_documentation_alignment.py`: standalone deterministic check (not run by `git push`) that `README.md`/`CLAUDE.md` changed alongside routed paths; never edits. Its `RULES` mirror the required pairs in the `document-repo` repository additions; change both together.
- Repository hooks import the shared helpers from `.claude/base/hooks/pre_push_common.py` (via `sys.path`; pyright finds them through `extraPaths` in `pyproject.toml`). Validate with `uv run python -m compileall .claude` and `git diff --check`; exercise a changed gate with `--working-tree`, or through `.git/hooks/pre-push` with a test range on stdin.
