# Shared Claude configuration

Repository-agnostic Claude Code configuration: coding standards, the review, refactor, test, and documentation
procedures, and the pre-push gates. Nothing here names a business domain or one repository; each repository adds its
specifics in its own files, which inherit these. Version and file list: `MANIFEST`. Ownership and wiring:
`rules/agent-configuration.md`.

| Path | Holds |
|---|---|
| `CLAUDE.md` | Shared contributor guide, imported by the repository's `CLAUDE.md` |
| `agents/` | `code-reviewer`, `refactorer`, `repo-documenter`, `tests-creator`: thin agents that load their skill |
| `skills/` | `review-code` (the code standard), `refactor-code`, `document-repo`, `create-tests` |
| `rules/` | Path-scoped rules every repository follows |
| `hooks/` | `pre_push_review.py`, `pre_push_documentation.py`, and their helpers in `pre_push_common.py` |
| `bootstrap.py` | Wires a fresh copy into a repository |

## Start a new repository

1. Copy this directory to `<repository>/.claude/base/`.
2. From the repository root, run `python3 .claude/base/bootstrap.py`. It creates the `.claude/rules/base` link, one
   inheriting `.claude/agents/<name>.md` and `.claude/skills/<name>/SKILL.md` per shared agent and skill,
   `.claude/pre-push.json`, and the `@.claude/base/CLAUDE.md` import in `CLAUDE.md`, and prints the pre-commit hooks
   to add. It never overwrites a file, so rerunning it after a base upgrade only adds what is new.
3. Fill in the repository's own files: `CLAUDE.md` (package manager, Python version, import root, layer map,
   validation commands, what must never run), each skill's "Repository additions" (what a bug costs, safety
   invariants, hot paths, vocabulary, test layout), `.claude/pre-push.json`, and path-scoped rules in
   `.claude/rules/`.
4. Add the printed hooks to `.pre-commit-config.yaml` and run `pre-commit install`.

## Change the base

Change these files only for what every repository needs; put anything else in the repository's own files. After a
change, bump the version in `MANIFEST` (and list any added or removed file), then copy the directory over the other
repositories' `.claude/base/` and rerun `bootstrap.py` there. Compare a repository's copy with
`diff -r <this>/.claude/base <other>/.claude/base`.
