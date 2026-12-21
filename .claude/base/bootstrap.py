#!/usr/bin/env python3
"""Wire a copied `.claude/base/` into the repository it now sits in. Safe to rerun: it creates what is missing and
never overwrites a file.

- `.claude/rules/base`: a link to `.claude/base/rules/`, so Claude Code loads the shared rules.
- `.claude/agents/<name>.md` and `.claude/skills/<name>/SKILL.md`: one inheriting file per shared agent and skill
  (Claude Code loads agents and skills only from there), each with an empty "Repository additions" section.
- `.claude/pre-push.json`: the hook settings, with defaults to adjust.
- `CLAUDE.md`: starts with the `@.claude/base/CLAUDE.md` import (prepended when the file lacks it).
- Prints the `.claude/base/MANIFEST` files that are missing and the pre-commit hooks to add.

Usage, from the repository root: `python3 .claude/base/bootstrap.py`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

BASE_DIRECTORY = Path(__file__).resolve().parent
CLAUDE_DIRECTORY = BASE_DIRECTORY.parent
REPOSITORY_ROOT = CLAUDE_DIRECTORY.parent
CLAUDE_IMPORT = "@.claude/base/CLAUDE.md"
HOOK_SETTINGS = {
    "base_branch": "origin/main",
    "generated_files": [],
    "review_test_command": None,
    "validation_instructions": "Validate with the focused tests for each touched module, then the full suite.",
}
INHERITS_COMMENT = (
    "<!-- Inherits .claude/base/{kind}/{path} (shared across repositories).\nThis file is the repository's own: "
    "extend it here; change the shared file only for what every repository needs. -->"
)
SKILL_BODY = """\
Follow [the shared `{name}` skill](../../base/skills/{name}/SKILL.md) exactly: read it in full first;
it is your procedure and output contract. The additions below are this repository's: apply them as part
of it, and where they are more specific than the shared skill, they win.

## Repository additions

- None yet.
"""
PRE_COMMIT_HOOKS = """\
  - repo: local
    hooks:
      - id: claude-documentation-alignment
        name: claude-documentation-alignment
        entry: python3 .claude/base/hooks/pre_push_documentation.py
        language: system
        stages: [pre-push]
        pass_filenames: false
        always_run: true
        fail_fast: true
      - id: claude-code-review
        name: claude-code-review
        entry: python3 .claude/base/hooks/pre_push_review.py
        language: system
        stages: [pre-push]
        pass_filenames: false
        always_run: true
        fail_fast: true
      - id: claude-pr-review
        name: claude-pr-review
        entry: python3 .claude/base/hooks/pre_push_review.py --pr
        language: system
        stages: [manual]
        pass_filenames: false
        always_run: true
"""


def _split_frontmatter(markdown: str) -> tuple[str, str]:
    """('---\\n...\\n---\\n', body); a file without frontmatter gives ('', markdown)."""
    if not markdown.startswith("---\n"):
        return "", markdown
    closing_index = markdown.index("\n---\n", 4) + len("\n---\n")
    return markdown[:closing_index], markdown[closing_index:]


def _create_once(path: Path, content: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"created {path.relative_to(REPOSITORY_ROOT)}")


def _link_shared_rules() -> None:
    link_path = CLAUDE_DIRECTORY / "rules" / "base"
    if link_path.exists() or link_path.is_symlink():
        return
    link_path.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(Path("..") / "base" / "rules", link_path, target_is_directory=True)
    print(f"linked {link_path.relative_to(REPOSITORY_ROOT)} -> ../base/rules")


def _create_inheriting_agents() -> None:
    for shared_agent in sorted((BASE_DIRECTORY / "agents").glob("*.md")):
        frontmatter, body = _split_frontmatter(shared_agent.read_text(encoding="utf-8"))
        comment = INHERITS_COMMENT.format(kind="agents", path=shared_agent.name)
        _create_once(CLAUDE_DIRECTORY / "agents" / shared_agent.name, f"{frontmatter}{comment}\n{body}")


def _create_inheriting_skills() -> None:
    for shared_skill in sorted((BASE_DIRECTORY / "skills").glob("*/SKILL.md")):
        skill_name = shared_skill.parent.name
        frontmatter, _ = _split_frontmatter(shared_skill.read_text(encoding="utf-8"))
        comment = INHERITS_COMMENT.format(kind="skills", path=f"{skill_name}/SKILL.md")
        body = SKILL_BODY.format(name=skill_name)
        _create_once(CLAUDE_DIRECTORY / "skills" / skill_name / "SKILL.md", f"{frontmatter}{comment}\n{body}")


def _import_shared_guide() -> None:
    claude_guide = REPOSITORY_ROOT / "CLAUDE.md"
    if not claude_guide.exists():
        _create_once(claude_guide, f"{CLAUDE_IMPORT}\n\n# {REPOSITORY_ROOT.name}\n")
        return
    guide_text = claude_guide.read_text(encoding="utf-8")
    if CLAUDE_IMPORT in guide_text:
        return
    claude_guide.write_text(f"{CLAUDE_IMPORT}\n\n{guide_text}", encoding="utf-8")
    print(f"prepended {CLAUDE_IMPORT} to CLAUDE.md")


def _report_missing_manifest_files() -> None:
    manifest_lines = (BASE_DIRECTORY / "MANIFEST").read_text(encoding="utf-8").splitlines()
    shared_paths = [line for line in manifest_lines if line.startswith(".claude/")]
    missing_paths = [path for path in shared_paths if not (REPOSITORY_ROOT / path).is_file()]
    if missing_paths:
        print(f"missing from the copied base: {', '.join(missing_paths)}")


def _report_pre_commit_hooks() -> None:
    pre_commit_config = REPOSITORY_ROOT / ".pre-commit-config.yaml"
    if pre_commit_config.is_file() and "pre_push_review.py" in pre_commit_config.read_text(encoding="utf-8"):
        return
    print(
        "\nAdd these hooks under `repos:` in .pre-commit-config.yaml, add `default_install_hook_types: "
        '["pre-commit", "pre-push"]`, then run `pre-commit install`:\n\n' + PRE_COMMIT_HOOKS,
    )


def main() -> int:
    _link_shared_rules()
    _create_inheriting_agents()
    _create_inheriting_skills()
    _create_once(CLAUDE_DIRECTORY / "pre-push.json", json.dumps(HOOK_SETTINGS, indent=2) + "\n")
    _import_shared_guide()
    _report_missing_manifest_files()
    _report_pre_commit_hooks()
    print("\nNext: fill each skill's 'Repository additions', name the layers in CLAUDE.md, and adjust pre-push.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
