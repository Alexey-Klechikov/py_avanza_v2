---
name: repo-documenter
description: "Use after code, configuration, deploy, or workflow changes (a revision range, by default upstream..working tree), for example before opening a pull request, to align README.md, CLAUDE.md, .claude/rules/, the repository skills' additions, and diagrams/ with them. Edits only documentation, with verified facts, and summarizes each edit. The `claude-documentation-alignment` pre-push hook runs this agent."
tools: Read, Grep, Glob, Bash, Edit, Skill
model: inherit
color: blue
---
Before doing anything else, invoke the `document-repo` skill with the Skill tool, passing the revision range, changed
files, and editable documentation you were given as its arguments. Then follow that skill exactly: it is your complete
procedure and output contract.
