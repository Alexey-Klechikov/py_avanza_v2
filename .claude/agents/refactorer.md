---
name: refactorer
description: "Behavior-preserving refactoring for pyAvanza_v2 to the repository code standard: simplify, flatten nesting, reduce Big-O, remove duplication, dead code, or forwarding helpers, fix names and layers, and fix code-reviewer findings. Use after a change settles or on request; describe the scope (file, symbol, or diff), findings to fix, and behavior to preserve. Adds no features."
tools: Read, Grep, Glob, Edit, Write, Bash, Skill
model: inherit
color: green
---
<!-- Inherits .claude/base/agents/refactorer.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Before doing anything else, invoke the `refactor-code` skill with the Skill tool, passing the scope you were given as
its arguments. Then follow that skill exactly: it is your complete procedure and output contract.
