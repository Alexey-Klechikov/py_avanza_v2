#!/usr/bin/env python3
"""Pre-push documentation alignment: the `repo-documenter` agent runs the `document-repo` skill on the pushed changes
and fixes documentation they made missing, stale, or contradicted.

Scopes as in `pre_push_review.py` (pushed commits, `--working-tree`, `--pr`). The agent may edit only the editable
documentation: README.md, CLAUDE.md files, `.claude/rules/`, `.claude/skills/`, and `diagrams/`, never the shared
`.claude/base/` (nor `.claude/rules/base/`, which links into it). The `document-repo` skill names the same set;
change both together. Its output contract: `UPDATED:`, `BLOCKING:`, and `ADVISORY:` lines and a final
`VERDICT: PASS` or `VERDICT: FAIL`.

A push cannot pick up new commits, so any edit blocks it: the edits stay uncommitted for review, and the audited
state is recorded so pushing them unchanged skips this gate. Edits are also saved as a patch in the git directory,
because pre-commit rolls hook edits back when they conflict with stashed unstaged changes. FAIL (gaps the agent could
not fix) blocks with a paste-ready prompt; a run that fails or returns no verdict blocks; a missing CLI skips.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from pre_push_common import (
    READ_ONLY_TOOLS,
    REPOSITORY_ROOT,
    VERDICT_PREFIX,
    WORKING_TREE,
    HookSettings,
    already_passed,
    blob_ids,
    build_review_diff,
    changed_files_in_range,
    git_lines,
    git_output,
    is_generated,
    load_hook_settings,
    parse_scope_arguments,
    parse_verdict,
    paste_block,
    record_pass,
    resolve_review_range,
    review_fingerprint,
    run_claude,
    self_check_instructions,
    tagged_lines,
)

HOOK_ID = "claude-documentation-alignment"
AGENT = "repo-documenter"
SKILL = "document-repo"
BLOCKING_PREFIX = "BLOCKING:"
REPORT_PREFIXES = ("UPDATED:", BLOCKING_PREFIX, "ADVISORY:")
SKIP_HINT = f"Bypass once with `SKIP={HOOK_ID} git push`."
DOCUMENTATION_FILES = ("README.md", "CLAUDE.md")
DOCUMENTATION_DIRECTORIES = (".claude/rules/", ".claude/skills/", "diagrams/")
# Copied from the shared base; the rules link points into it
SHARED_DIRECTORIES = (".claude/base/", ".claude/rules/base/")
ALLOWED_TOOLS = (
    *READ_ONLY_TOOLS,
    "Edit(./README.md)",
    "Edit(./**/CLAUDE.md)",
    *(f"Edit(./{directory}**)" for directory in DOCUMENTATION_DIRECTORIES),
    f"Skill({SKILL})",
)
DISALLOWED_TOOLS = ("Bash", "NotebookEdit", *(f"Edit(./{directory}**)" for directory in SHARED_DIRECTORIES))
PATCH_NAME = "claude-documentation-alignment.patch"
_DELETED_FILE_MARKER = "<deleted>"

PROMPT_TEMPLATE = """\
PRE-PUSH DOCUMENTATION ALIGNMENT of {from_ref}..{to_ref}. Follow your `{skill}` skill in pre-push mode. The diff \
is below; the working tree may hold uncommitted changes, so judge the diff. Editable documentation: {editable}. \
`.claude/base/` and `.claude/rules/base/` are shared across repositories: report drift in them as `ADVISORY:` instead \
of editing them. Any edit blocks the push and stays uncommitted for the author to review, so edit only what is \
missing, stale, or contradicted. This is the only audit before the author pushes again: find every blocking gap now.

Changed files in the push:
{files}

Diff (generated files are listed above but omitted here):
```diff
{diff}
```

Reply with only your `UPDATED:`, `BLOCKING:`, and `ADVISORY:` lines and the final `{verdict} PASS` or \
`{verdict} FAIL` line, nothing else.
"""

FIX_PROMPT_TEMPLATE = """\
Fix these blocking pre-push documentation findings for {from_ref}..{to_ref} in one pass, following the \
`document-repo` skill:
{findings}
{updated_note}
Verify each finding against the code before editing, and change only what it requires.
{self_check}
"""


def _is_documentation(path: str) -> bool:
    if path.startswith(SHARED_DIRECTORIES):
        return False
    return Path(path).name in DOCUMENTATION_FILES or path.startswith(DOCUMENTATION_DIRECTORIES)


def _file_fingerprint(path: str) -> str:
    try:
        return hashlib.sha256((REPOSITORY_ROOT / path).read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError):
        return _DELETED_FILE_MARKER


def _snapshot_working_tree() -> dict[str, str]:
    """Fingerprint every tracked or untracked file: anything the agent changes outside the documentation blocks."""
    paths = git_lines(["ls-files", "--cached", "--others", "--exclude-standard"])
    return {path: _file_fingerprint(path) for path in paths}


def _changed_paths(before: dict[str, str]) -> list[str]:
    after = _snapshot_working_tree()
    return sorted(
        path
        for path in before.keys() | after.keys()
        if before.get(path, _DELETED_FILE_MARKER) != after.get(path, _DELETED_FILE_MARKER)
    )


def _save_patch(paths: list[str]) -> Path | None:
    untracked = set(git_lines(["ls-files", "--others", "--exclude-standard", "--", *paths]))
    tracked = [path for path in paths if path not in untracked]
    patch_text = git_output(["diff", "--binary", "--", *tracked]) if tracked else ""
    for new_path in sorted(untracked):
        patch_text += git_output(["diff", "--no-index", "--binary", "--", "/dev/null", new_path], (0, 1))
    patch_location = git_lines(["rev-parse", "--git-path", PATCH_NAME])
    if not patch_location:
        return None
    patch_path = (REPOSITORY_ROOT / patch_location[0]).resolve()
    patch_path.write_text(patch_text, encoding="utf-8")
    return patch_path


def _report_uncommitted_edits(paths: list[str]) -> None:
    joined_paths = " ".join(paths)
    print(
        f"\n{HOOK_ID}: updated {', '.join(paths)} (uncommitted). Review with `git diff -- {joined_paths}`, then "
        f"`git commit -m 'Update docs' -- {joined_paths}` and push again; this audited state is recorded, so the "
        f"gate skips that push. {SKIP_HINT}",
        file=sys.stderr,
    )
    patch_path = _save_patch(paths)
    if patch_path is not None:
        print(
            f"Patch saved to {patch_path}. If pre-commit reports 'Stashed changes conflicted with hook auto-fixes... "
            "Rolling back fixes', re-apply it with "
            f"`git add {joined_paths} && git apply --3way {patch_path}` and resolve the conflict markers.",
            file=sys.stderr,
        )


def _build_prompt(from_ref: str, to_ref: str, files: list[str], diff_files: list[str]) -> str:
    editable = ", ".join([*DOCUMENTATION_FILES, *(f"`{directory}`" for directory in DOCUMENTATION_DIRECTORIES)])
    return PROMPT_TEMPLATE.format(
        from_ref=from_ref,
        to_ref=to_ref,
        skill=SKILL,
        editable=editable,
        files="\n".join(f"- {path}" for path in files),
        diff=build_review_diff(from_ref=from_ref, to_ref=to_ref, files=diff_files),
        verdict=VERDICT_PREFIX,
    )


def _build_fix_prompt(
    from_ref: str,
    to_ref: str,
    findings: list[str],
    updated: list[str],
    hook_settings: HookSettings,
) -> str:
    updated_note = f"The gate already edited {', '.join(updated)}; review those edits too.\n" if updated else ""
    return FIX_PROMPT_TEMPLATE.format(
        from_ref=from_ref[:12],
        to_ref=to_ref[:12],
        findings="\n".join(f"- {finding.removeprefix(BLOCKING_PREFIX).strip()}" for finding in findings),
        updated_note=updated_note,
        self_check=self_check_instructions(hook_settings),
    )


def _fingerprint(from_ref: str, to_ref: str, blobs: dict[str, str]) -> str | None:
    return review_fingerprint(
        hook_id=HOOK_ID,
        prompt_template=PROMPT_TEMPLATE,
        from_ref=from_ref,
        to_ref=to_ref,
        blobs=blobs,
    )


def main() -> int:
    arguments = parse_scope_arguments(__doc__ or HOOK_ID)
    hook_settings = load_hook_settings()
    review_range = resolve_review_range(hook_settings, working_tree=arguments.working_tree, pull_request=arguments.pr)
    if review_range is None:
        print(f"{HOOK_ID}: no comparable ref for this push; skipping.")
        return 0

    from_ref, to_ref = review_range
    files = sorted(changed_files_in_range(from_ref=from_ref, to_ref=to_ref))
    diff_files = [path for path in files if not is_generated(path, hook_settings)]
    if not diff_files:
        print(f"{HOOK_ID}: no documentation-relevant changes in {from_ref[:12]}..{to_ref[:12]}; skipping.")
        return 0

    blobs = blob_ids(paths=files, to_ref=to_ref)
    if already_passed(hook_id=HOOK_ID, fingerprint=_fingerprint(from_ref, to_ref, blobs)):
        print(f"{HOOK_ID}: this exact change already passed the documentation audit; skipping.")
        return 0

    print(f"{HOOK_ID}: checking documentation for {len(files)} file(s) in {from_ref[:12]}..{to_ref[:12]}", flush=True)
    working_tree_before = _snapshot_working_tree()
    completed = run_claude(
        hook_id=HOOK_ID,
        prompt=_build_prompt(from_ref=from_ref, to_ref=to_ref, files=files, diff_files=diff_files),
        agent=AGENT,
        allowed_tools=ALLOWED_TOOLS,
        disallowed_tools=DISALLOWED_TOOLS,
    )
    if completed is None:
        return 0

    report = tagged_lines(output=completed.stdout, prefixes=REPORT_PREFIXES)
    if report:
        print("\n".join(report), flush=True)

    changed_paths = _changed_paths(working_tree_before)
    unexpected_paths = [path for path in changed_paths if not _is_documentation(path)]
    if unexpected_paths:
        print(
            f"{HOOK_ID}: changed files it may not edit: {', '.join(unexpected_paths)}. Review them with `git diff` "
            f"and revert anything unintended before pushing again. {SKIP_HINT}",
            file=sys.stderr,
        )
        return 1

    edited_note = f" It edited {', '.join(changed_paths)}; review those edits." if changed_paths else ""
    verdict = parse_verdict(output=completed.stdout)
    if completed.returncode != 0 or verdict is None:
        print(completed.stderr.strip(), file=sys.stderr)
        print(f"{HOOK_ID}: Claude run failed or returned no verdict.{edited_note} {SKIP_HINT}", file=sys.stderr)
        return 1

    if verdict == "PASS":
        audited_blobs = blobs | blob_ids(paths=changed_paths, to_ref=WORKING_TREE)
        record_pass(hook_id=HOOK_ID, fingerprint=_fingerprint(from_ref, to_ref, audited_blobs))
        if not changed_paths:
            return 0
        _report_uncommitted_edits(changed_paths)
        return 1

    blocking = tagged_lines(output=completed.stdout, prefixes=(BLOCKING_PREFIX,))
    if not blocking:
        print(
            f"{HOOK_ID}: verdict {verdict} without findings; rerun the push.{edited_note} {SKIP_HINT}",
            file=sys.stderr,
        )
        return 1

    print(f"\n{HOOK_ID}: blocked. Paste this into Claude Code, then push again:", flush=True)
    print(paste_block(_build_fix_prompt(from_ref, to_ref, blocking, changed_paths, hook_settings)), flush=True)
    print(SKIP_HINT, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
