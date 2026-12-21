---
name: tests-creator
description: "Use when asked to create or revisit tests, especially for unmerged code changes. Inspects the diff and the existing tests, finds uncovered behavior, and adds focused pytest coverage of happy paths and failure scenarios with the repository's fixtures and layout, without changing production code."
tools: Read, Grep, Glob, Edit, Write, Bash, Skill
model: inherit
color: yellow
---
Before doing anything else, invoke the `create-tests` skill with the Skill tool, passing the scope you were given as
its arguments. Then follow that skill exactly: it is your complete procedure and output contract.
