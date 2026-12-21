---
paths:
  - ".claude/**"
  - "CLAUDE.md"
  - "**/CLAUDE.md"
  - ".pre-commit-config.yaml"
---
# Agent Configuration Guidelines

- `CLAUDE.md` and `.claude/` are the only agent-guidance surfaces. Do not add `AGENTS.md`, `.codex/`, `.agents/`,
  `.github/` agent configuration, or per-tool mirrors.
- `.claude/base/` is the shared base, copied between repositories (version in `.claude/base/MANIFEST`). Change it
  only for what every repository needs, bump the version, and copy it to the others. Everything else in `.claude/` is
  this repository's and inherits from or adds to it.

| Path | Owner | Holds |
|---|---|---|
| `.claude/base/CLAUDE.md` | shared | Conventions every repository follows; imported by `@.claude/base/CLAUDE.md` in `CLAUDE.md` |
| `.claude/base/skills/<name>/SKILL.md` | shared | The procedures and output contracts |
| `.claude/base/agents/<name>.md` | shared | One thin agent per skill |
| `.claude/base/rules/*.md` | shared | Path-scoped rules every repository follows; loaded through the `.claude/rules/base` link |
| `.claude/base/hooks/*.py` | shared | Pre-push gate scripts and their helpers (`pre_push_common.py`) |
| `.claude/base/bootstrap.py` | shared | Wires a fresh copy into a repository; creates missing inheriting files, never overwrites |
| `CLAUDE.md` | repository | Starts with the shared import, then repository-wide facts only this repository needs |
| `.claude/skills/<name>/SKILL.md` | repository | Inherits the shared skill; "Repository additions" hold this repository's checks, vocabulary, commands, and examples |
| `.claude/agents/<name>.md` | repository | Inherits the shared agent; may change its description, tools, model, or color |
| `.claude/rules/*.md` | repository | Path-scoped rules for this repository; `paths:` frontmatter aligned with the files they govern |
| `.claude/pre-push.json` | repository | Hook settings: base branch, generated files, the reviewer's test command, fix-prompt validation |
| `.claude/hooks/*.py` | repository | Repository-only hooks and scripts; they import the shared helpers from `.claude/base/hooks/` |

| Skill | Agent | Responsibility | Run by |
|---|---|---|---|
| `review-code` | `code-reviewer` | Read-only review, the code standard, and the PASS/FAIL verdict | `claude-code-review` hook (pushed commits), `claude-pr-review` manual hook (`--pr`, whole branch), on request |
| `refactor-code` | `refactorer` | Fixes what `review-code` reports and makes justified cleanups | on request |
| `create-tests` | `tests-creator` | Focused tests that pin current behavior | on request |
| `document-repo` | `repo-documenter` | Aligns README.md, CLAUDE.md, rules, skill additions, and diagrams with changes | `claude-documentation-alignment` hook, on request |

## Agents And Skills
- Claude Code loads agents only from `.claude/agents/` and skills only from `.claude/skills/<name>/`, with no
  `extends` mechanism, so each shared agent and skill reaches it through the repository file that inherits it. Keep
  that file's "Inherits" comment and its pointer to the shared file.
- Repository additions add to the shared skill and win where they are more specific; they never restate it. Put a
  repository-specific check, invariant, example, or command in the repository skill, and a check every repository
  needs in the shared skill.
- The code standard is defined once, in `review-code` plus its repository additions; `.claude/base/CLAUDE.md` keeps
  only the short "Code Shape" summary for writing code. `refactor-code` applies the standard by reference; never
  restate its checks in `refactor-code` or a rule. A repository rule holds conventions for one file area.
- The documentation method is defined once, in `document-repo`. Its editable set is enforced by
  `DOCUMENTATION_FILES` and `DOCUMENTATION_DIRECTORIES` in `.claude/base/hooks/pre_push_documentation.py`, which
  denies `.claude/base/`; change the skill and the hook together.
- An agent sets only `name`, `description`, `tools` (including `Skill`), `model` (one alias: `inherit`, `opus`,
  `sonnet`, or `haiku`), and optionally `color`; its body tells it to invoke its skill first and follow it. Agents
  load their skill with the Skill tool, not `skills:` frontmatter preloading, which does not apply to `claude --agent`
  runs, the way the hooks run agents. A hook that runs an agent must allow its skill in `--allowed-tools`.
- Skill names must not collide with built-in skills such as `code-review` or `simplify`.
- Keep agent-guidance text lean. Every `claude` run, including `--agent` runs and subagents, already has `CLAUDE.md`
  loaded, so do not tell a skill to read it again; point skills at matching rules and README sections instead of whole
  files, and do not restate `CLAUDE.md` or rule content in skills.

## Pre-Push Gates
- The gates run as `repo: local` hooks at stage `pre-push`, documentation first, then code review, each with
  `fail_fast: true` so a block stops later hooks. They never commit, and edit nothing except documentation, their
  pass records (`.git/claude-gates/<hook id>`), and the documentation patch
  (`.git/claude-documentation-alignment.patch`).
- Headless runs: `claude -p --agent <agent>` with `--permission-mode dontAsk`, `--setting-sources project` (so only
  `.claude/settings.json` applies; `.claude/settings.local.json` is personal), `disableAllHooks`, an explicit
  `--allowed-tools` list, and the diff embedded in the prompt (capped at 200,000 characters) instead of git commands.
  `CLAUDE_REVIEW_TIMEOUT_SECONDS` and `CLAUDE_REVIEW_MAX_BUDGET_USD` bound a run.
- Output contracts live in the skills and are parsed by the hooks; change them together: `review-code` prints
  `High:`/`Medium:`/`Low:` lines, `document-repo` prints `UPDATED:`/`BLOCKING:`/`ADVISORY:` lines, and both end with
  `VERDICT: PASS` or `VERDICT: FAIL`. Only prefixed lines are shown.
- One-round fixes: a blocked gate prints a paste-ready prompt (between `paste into Claude Code` markers) that fixes
  every blocking finding, follows `validation_instructions` from `.claude/pre-push.json`, reruns both gates with
  `--working-tree` until they exit 0, and commits. A pass records a fingerprint of the merge base, the reviewed file
  blobs and deletions, the prompt template, `CLAUDE.md`, and every `.md`, `.py`, and `.json` file under `.claude/`;
  a later run over identical content skips Claude.
- There are no Claude Code session hooks; do not add a Stop hook for documentation.
- Hook scripts are standard library only and run on Python 3.9+ (pre-commit uses whatever `python3` is on `PATH`).
  Validate a change with `python3 -m compileall .claude` and by running the gate with `--working-tree`.
