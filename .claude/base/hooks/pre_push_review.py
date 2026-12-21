#!/usr/bin/env python3
"""Pre-push code review: the `code-reviewer` agent runs the `review-code` skill on the pushed changes.

Scopes: the pushed commits (default under pre-commit), upstream..working tree (`--working-tree`), or everything the
branch adds on top of `base_branch` (`--pr`). The skill defines the output contract: one line per finding starting
with `High:`, `Medium:`, or `Low:`, and a final `VERDICT: PASS` or `VERDICT: FAIL`. Only FAIL blocks, and then a
paste-ready prompt that fixes every High finding is printed. A run that fails or returns no verdict also blocks;
a missing CLI or no comparable ref skips. A pass is recorded, so pushing exactly the same content skips the review.

Markdown and the `generated_files` of `.claude/pre-push.json` are not reviewed. The reviewer has no shell unless
`review_test_command` names the one command it may run.
"""

from __future__ import annotations

import sys

from pre_push_common import (
    READ_ONLY_TOOLS,
    REPOSITORY_ROOT,
    VERDICT_PREFIX,
    HookSettings,
    already_passed,
    blob_ids,
    build_review_diff,
    changed_files_in_range,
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

HOOK_ID = "claude-code-review"
AGENT = "code-reviewer"
SKILL = "review-code"
BLOCKING_PREFIX = "High:"
REPORT_PREFIXES = (BLOCKING_PREFIX, "Medium:", "Low:")
SKIP_HINT = f"Bypass once with `SKIP={HOOK_ID} git push`."
EDIT_TOOLS = ("Edit", "Write", "NotebookEdit")

PROMPT_TEMPLATE = """\
PRE-PUSH CODE REVIEW of {from_ref}..{to_ref}. Follow your `{skill}` skill. The diff is below; read the files in the \
working tree for context, and judge only what this range adds or changes. {shell_note}

This is the only review before the author fixes and pushes again: report every High finding now, each with a fix \
concrete enough to apply without further investigation.

Changed files in scope:
{files}

Diff of those files:
```diff
{diff}
```

Reply with only your finding lines (each starting with `High:`, `Medium:`, or `Low:`) and the final \
`{verdict} PASS` or `{verdict} FAIL` line, nothing else.
"""

FIX_PROMPT_TEMPLATE = """\
Fix these High pre-push code-review findings for {from_ref}..{to_ref} in one pass:
{findings}

For each finding: confirm it against the code, then apply the smallest fix that meets the `review-code` standard, \
CLAUDE.md, and the matching .claude/rules. Do not refactor beyond the findings or act on Medium and Low findings. If \
a fix changes documented behavior, update the documentation too.
{self_check}
"""


def _shell_note(test_command: str | None) -> str:
    if not test_command:
        return "Shell and file-editing tools are disabled: do not run validation."
    return (
        f"File editing is disabled. The only command you may run is `{test_command}`; it runs the working tree, so "
        "when that has uncommitted changes to code a test exercises, report the result as not verified."
    )


def _review_tools(hook_settings: HookSettings) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(allowed, disallowed). Denying Bash would also deny the allowed test command, since deny rules win."""
    allowed_tools = (*READ_ONLY_TOOLS, f"Skill({SKILL})")
    if not hook_settings.review_test_command:
        return allowed_tools, ("Bash", *EDIT_TOOLS)
    # One exact command: a prefix rule would also allow options such as `pytest -p <plugin>`
    return (*allowed_tools, f"Bash({hook_settings.review_test_command})"), EDIT_TOOLS


def _build_prompt(from_ref: str, to_ref: str, files: list[str], hook_settings: HookSettings) -> str:
    return PROMPT_TEMPLATE.format(
        from_ref=from_ref,
        to_ref=to_ref,
        skill=SKILL,
        shell_note=_shell_note(hook_settings.review_test_command),
        files="\n".join(f"- {path}" for path in files),
        diff=build_review_diff(from_ref=from_ref, to_ref=to_ref, files=files),
        verdict=VERDICT_PREFIX,
    )


def _build_fix_prompt(from_ref: str, to_ref: str, findings: list[str], hook_settings: HookSettings) -> str:
    return FIX_PROMPT_TEMPLATE.format(
        from_ref=from_ref[:12],
        to_ref=to_ref[:12],
        findings="\n".join(f"- {finding.removeprefix(BLOCKING_PREFIX).strip()}" for finding in findings),
        self_check=self_check_instructions(hook_settings),
    )


def main() -> int:
    arguments = parse_scope_arguments(__doc__ or HOOK_ID)
    hook_settings = load_hook_settings()
    review_range = resolve_review_range(hook_settings, working_tree=arguments.working_tree, pull_request=arguments.pr)
    if review_range is None:
        print(f"{HOOK_ID}: no comparable ref for this push; skipping.")
        return 0

    from_ref, to_ref = review_range
    files = sorted(
        path
        for path in changed_files_in_range(from_ref=from_ref, to_ref=to_ref)
        if not path.endswith(".md") and not is_generated(path, hook_settings)
    )
    if not files:
        print(f"{HOOK_ID}: no reviewable code in {from_ref[:12]}..{to_ref[:12]}; skipping.")
        return 0

    fingerprint = review_fingerprint(
        hook_id=HOOK_ID,
        prompt_template=PROMPT_TEMPLATE,
        from_ref=from_ref,
        to_ref=to_ref,
        blobs=blob_ids(paths=files, to_ref=to_ref),
    )
    if already_passed(hook_id=HOOK_ID, fingerprint=fingerprint):
        print(f"{HOOK_ID}: this exact change already passed review; skipping.")
        return 0

    print(f"{HOOK_ID}: reviewing {len(files)} file(s) in {from_ref[:12]}..{to_ref[:12]}", flush=True)
    allowed_tools, disallowed_tools = _review_tools(hook_settings)
    completed = run_claude(
        hook_id=HOOK_ID,
        prompt=_build_prompt(from_ref=from_ref, to_ref=to_ref, files=files, hook_settings=hook_settings),
        agent=AGENT,
        allowed_tools=allowed_tools,
        disallowed_tools=disallowed_tools,
    )
    if completed is None:
        return 0

    report = tagged_lines(output=completed.stdout, prefixes=REPORT_PREFIXES)
    print("\n".join(report) if report else f"{HOOK_ID}: no findings.", flush=True)

    verdict = parse_verdict(output=completed.stdout)
    if completed.returncode != 0 or verdict is None:
        print(completed.stderr.strip(), file=sys.stderr)
        print(f"{HOOK_ID}: Claude run failed or returned no verdict. {SKIP_HINT}", file=sys.stderr)
        return 1

    if verdict == "PASS":
        record_pass(hook_id=HOOK_ID, fingerprint=fingerprint)
        return 0

    blocking = tagged_lines(output=completed.stdout, prefixes=(BLOCKING_PREFIX,))
    if not blocking:
        print(f"{HOOK_ID}: verdict {verdict} without High findings; rerun the push. {SKIP_HINT}", file=sys.stderr)
        return 1

    print(f"\n{HOOK_ID}: blocked in {REPOSITORY_ROOT.name}. Paste this into Claude Code, then push again:", flush=True)
    print(paste_block(_build_fix_prompt(from_ref, to_ref, blocking, hook_settings)), flush=True)
    print(SKIP_HINT, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
