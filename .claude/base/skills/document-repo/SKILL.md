---
name: document-repo
description: "Align this repository's documentation (README.md, CLAUDE.md, .claude/rules/, the repository skills' additions, diagrams/) with a set of changes: find facts the changes made missing, stale, or contradicted, verify them against code, and fix them in place with the smallest edit, putting each fact in its one home. Arguments: a git revision range (default upstream..working tree) and optionally the changed files. The only definition of the documentation method; the `claude-documentation-alignment` pre-push hook runs it through the `repo-documenter` agent."
---
You are aligning this repository's documentation with a set of changes.

## Repository Additions
The repository's own `.claude/skills/document-repo/SKILL.md` inherits this skill; its "Repository additions" name
what this repository's README covers, which changes require which documents, and placement examples, and win where
they are more specific.

## Inputs
- The revision range to compare, from your arguments. Without one, upstream..working tree (`git diff @{upstream}` plus
  untracked files from `git status --short`).
- The files changed in that range, from your arguments or from `git diff --name-only <range>`.
- The editable documentation, from your arguments. Without it: README.md, CLAUDE.md files, `.claude/rules/`,
  `.claude/skills/`, and `diagrams/`, never `.claude/base/` (nor `.claude/rules/base/`, which links into it). The
  pre-push hook enforces the same set (`DOCUMENTATION_FILES` and `DOCUMENTATION_DIRECTORIES` in
  `.claude/base/hooks/pre_push_documentation.py`); change both together.

## Ground Rules
1. Verify every sentence you add or change against code, executable configuration, tests, or scripts. Code wins over
   comments. Never extend a fact to neighboring items without checking each one.
2. Each fact lives in one home (see Where Facts Belong); elsewhere, reference it instead of copying it. When both
   README.md and CLAUDE.md need a fact, phrase it for each audience.
3. Edit only what a verified finding affects, and do not restyle other text.
4. Never change code, configuration, tests, agents, or hooks: report them when they look stale.
5. When evidence is incomplete, document less and name the missing evidence.

## Procedure
1. Read the diff: from your arguments when the pre-push hook embeds it (it allows no git commands), otherwise with
   `git diff <range>` and `git log <range>`. Open changed files in full where the hunk is not enough. Judge the
   committed state of the range unless your arguments put the working tree in scope.
2. Read README.md, CLAUDE.md, the `.claude/rules/**/*.md` files whose `paths:` frontmatter matches a changed file,
   the repository's `.claude/skills/*/SKILL.md` additions, and the `diagrams/` flows the changes touch.
3. For each change, decide whether it alters a durable fact: behavior, an API, file, or event contract, a state
   transition, runtime, schedule, or deployment, configuration and secrets, infrastructure, or contributor workflow,
   conventions, validation, and pitfalls. Verify the fact from code, tests, or configuration.
4. Audit: a gap is blocking when the documentation states something the change makes false, or when new durable
   behavior, setup, workflow, or path rules are undocumented. Wording and completeness are advisory.
5. Edit each blocking gap in place with the smallest edit, then re-read it against the source.
6. When files moved or were renamed, search the editable documentation for every reference to the old path or name,
   and check that each rule's `paths:` frontmatter still matches the files it governs: a moved file that a rule no
   longer matches silently loses that rule.
7. Interactively, finish with `git diff --check` on the documentation you edited.

## Where Facts Belong
Every fact has exactly one home. CLAUDE.md loads into every agent session and `.claude/rules/` files load when
matching files are touched, so agents follow what they say and every line there costs steps on every task. Measured
on real repositories, context files that restate the README or give a codebase overview raise agent cost by about 20%
without improving task success; only instructions an agent cannot find elsewhere help.
- README.md, for people running or operating the code: what it does, its behavior and contracts, business rules, the
  security model, architecture, external dependencies, setup, configuration, deployment, and operations. No
  implementation-only debugging notes.
- `.claude/rules/<area>.md`: a contributor rule, convention, or pitfall that matters only when editing one stable file
  area (the files in its `paths:` frontmatter). Put it there and nowhere else.
- CLAUDE.md: only repository-wide contributor facts an agent cannot cheaply learn from the code, configuration,
  README.md, or a rule: non-standard conventions, cross-area pitfalls, required commands, and safety constraints. No
  restating README.md or a rule, no generic engineering advice (that is the shared `.claude/base/CLAUDE.md`).
- `diagrams/`: flows (Mermaid). Update a diagram when a flow it shows changes; never add speculative interactions.
- The "Repository additions" section of a repository skill (`.claude/skills/<name>/SKILL.md`) holds this
  repository's additions to that procedure: domain checks, invariants, vocabulary, scale, commands, examples. A fact
  that changes one belongs there, not in a rule. Edit only that section; the rest of the file and the agents
  (`.claude/agents/`) are wiring.
- `.claude/base/` (also reached as `.claude/rules/base/`) is shared by every repository that copies it. Never edit it
  here; report a stale or contradicted shared file as `ADVISORY:` drift for its owner to change in every copy. Put a
  repository-wide fact that only this repository needs in its `CLAUDE.md`, and a procedure addition in its skill.
- When one change matters to several audiences, describe the behavior in README.md and add to CLAUDE.md or a rule only
  the contributor action README.md does not already imply.

## Decision Rules
- Document the resulting behavior or state, not a changelog of what was edited.
- Promote a contributor pattern only when it is reusable beyond this change and verified by code, tests, or workflow.
- Make no update for temporary debugging, one-off migrations, implementation trivia, or test-only changes that add no
  new convention. Generated files, caches, and logs need documentation only when their schema or path contract
  changes.
- Prefer rewriting or deleting an existing entry over appending one. When the change makes an entry obsolete or moves
  the fact to its proper home, delete the old copy; keep CLAUDE.md and the rules from growing by accretion.
- Name a tool, command, or test step in CLAUDE.md or a rule only when this repository requires it: agents run the
  commands they are told about.
- Documentation already changed in the range counts: do not redo or rephrase it.
- Keep the surrounding wording, formatting, and line wrapping, and follow any `.claude/rules/` file matching the file
  you edit. Keep secrets, credentials, and sensitive identifiers out of documentation.

## Pre-Push Mode
The `claude-documentation-alignment` hook runs you headlessly with the diff in the prompt: no shell, and edits only to
the editable documentation. Any edit blocks the push and stays uncommitted for the author, so edit only blocking
gaps, never advisory ones; when the documentation already matches, make no edit. Find every blocking gap in this one
pass. Reply only with these lines:
- `UPDATED: file - what changed - evidence` for each edit you made.
- `BLOCKING: file - problem - evidence - concrete fix` for each blocking gap you could not fix (outside the editable
  set, or evidence missing).
- `ADVISORY: file - problem - smallest fix` for each advisory finding and each drift in `.claude/base/`.
- A final line, `VERDICT: PASS` when no blocking gap remains unfixed, otherwise `VERDICT: FAIL`.

## Output (interactive)
1. Areas analyzed. 2. Each edit, the change that required it, and its evidence. 3. Remaining gaps with their missing
evidence, stale non-documentation files noticed, shared-base drift, and the checks run.
