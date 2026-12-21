---
name: tests-creator
description: "Use when asked to create or revisit tests for pyAvanza_v2, especially for unmerged changes: finds uncovered behavior and adds focused, credential-free pytest coverage in the mirrored tests/ tree without changing production code."
tools: Read, Grep, Glob, Edit, Write, Bash, Skill
model: inherit
color: yellow
---
<!-- Inherits .claude/base/agents/tests-creator.md (shared across repositories).
This file is the repository's own: extend it here; change the shared file only for what every repository needs. -->
Before doing anything else, invoke the `create-tests` skill with the Skill tool, passing the scope you were given as
its arguments. Then follow that skill exactly: it is your complete procedure and output contract.
