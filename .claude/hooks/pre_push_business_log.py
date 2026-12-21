#!/usr/bin/env python3
"""Advisory pre-push gate: record business-logic changes in Docmost (Home -> pyAvanza).

Headless Claude reads the pushed diff and, when it changes how the bot trades, updates the pyAvanza overview page
and adds a Changelog entry through the user's `docmost` MCP server. It never blocks a push: a failure prints a
paste-ready prompt to record the change by hand.
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys
import tempfile
from pathlib import Path

# The shared gate helpers live in the copied base
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "base" / "hooks"))

from pre_push_common import (  # noqa: E402
    READ_ONLY_TOOLS,
    WORKING_TREE,
    already_passed,
    blob_ids,
    build_review_diff,
    changed_files_in_range,
    git_lines,
    load_hook_settings,
    parse_verdict,
    paste_block,
    record_pass,
    resolve_review_range,
    review_fingerprint,
    run_claude,
    tagged_lines,
)

HOOK_ID = "business-logic-log"
VERDICT_PREFIX = "BUSINESS_LOG_VERDICT:"
REPORT_PREFIXES = ("RECORDED:", "SKIPPED:", "FAILED:")
SKIP_HINT = f"Skip once with `SKIP={HOOK_ID} git push`."
# Only pushes to the deployed branch go live, so only they are business-logic changes
LIVE_BRANCH = "refs/heads/main"

DOCMOST_SERVER = "docmost"
OVERVIEW_PAGE_ID = "01a21228-ceb5-79f0-b88c-4dbc9ca391b7"
CHANGELOG_PAGE_ID = "01a292d9-d817-755c-81d1-e48b2ee93f60"
STUDIES_PAGE_ID = "01a292d9-d877-7ea0-aa0b-f73cbb52c824"
DOCMOST_TOOLS = (
    "mcp__docmost__get_page",
    "mcp__docmost__list_child_pages",
    "mcp__docmost__update_page",
)
BLOCKED_TOOLS = ("Bash", "Edit", "Write", "NotebookEdit")

# Where business logic can change: runtime code and settings, and the deploy schedule
RELEVANT_PATTERNS = ("src/*", ".github/workflows/deploy.yaml")
# Refitted weights change every week by themselves; a hand edit still shows up in the commit messages
EXCLUDED_PATTERNS = ("src/config/*_weighted_model.json", "*.md")

PROMPT_TEMPLATE = """\
You keep the business-logic record of pyAvanza (a live TSLA BULL/BEAR certificate trading bot on Avanza) in \
Docmost. Audience: the owner, reading for what the bot does and why, not for code. Record business logic only: \
trading rules, signal and model method, parameters (thresholds, exits, training window, sizing, leverage, \
instruments and their filters), schedule, live vs paper, risk and safety stops, data sources, and the reason and \
evidence behind a change (code comments and commit messages often give it). Ignore refactors, renames, tests, \
logging, typing, tooling, documentation, retries and other changes that leave trading behaviour the same.

Commits being pushed ({from_ref}..{to_ref}):
{commits}

Changed files:
{files}

Diff:
```diff
{diff}
```

Steps:
1. Decide whether this push changes business logic. If it does not, reply `{verdict} NONE` and stop: do not call \
any Docmost tool.
2. Otherwise read the overview page (`mcp__docmost__get_page` with `{overview}`) and the Changelog page \
(`{changelog}`). Read the repository files you need (for example `src/config/settings.py`) to state values exactly.
3. Changelog: add one entry at the top, under the intro, headed `## <YYYY-MM-DD>: <short change> (<short commit \
hashes>)`, with bullets **Change**, **Why**, **Evidence** (only figures the code, comments or commit messages \
state; never invent numbers) and, when not obvious, how to undo it. If an entry for any of these commits already \
exists (an earlier, interrupted push), update that entry instead of adding another. Keep every other entry \
unchanged.
4. Overview: update only what this change makes stale (the status line's date, the parameter table, the flows, \
risks). Keep its structure and every unrelated section verbatim.
5. Write each page back with `mcp__docmost__update_page` (full Markdown body; omit the title so it stays). Plain \
language, short sentences, no code identifiers unless a reader needs them to find a setting.

Reply with only these lines:
- `RECORDED: <page> - <what you wrote>` for each page you updated
- `FAILED: <page> - <error>` for each page you could not update
- a final line `{verdict} UPDATED`, `{verdict} NONE`, or `{verdict} FAILED`
"""

MANUAL_PROMPT_TEMPLATE = """\
Record the business-logic changes of {from_ref}..{to_ref} in Docmost (Home -> pyAvanza): add a Changelog entry \
(page {changelog}) and update the pyAvanza overview (page {overview}) where the change makes it stale. Skip \
refactors, tests, and tooling; if nothing changes how the bot trades, say so and change nothing."""


def select_relevant_files(paths: list[str]) -> list[str]:
    return [
        path
        for path in paths
        if any(fnmatch.fnmatch(path, glob) for glob in RELEVANT_PATTERNS)
        and not any(fnmatch.fnmatch(path, glob) for glob in EXCLUDED_PATTERNS)
    ]


def pushes_live_branch() -> bool:
    remote_branch = os.environ.get("PRE_COMMIT_REMOTE_BRANCH")
    return remote_branch is None or remote_branch == LIVE_BRANCH


def commit_summary(from_ref: str, to_ref: str) -> str:
    head = "HEAD" if to_ref == WORKING_TREE else to_ref
    commits = git_lines(["log", "--format=%h %ad %s%n%b", "--date=short", f"{from_ref}..{head}"])
    if to_ref == WORKING_TREE:
        commits.append("(plus uncommitted working-tree changes)")
    return "\n".join(commits) or "(none)"


def docmost_server_config() -> dict | None:
    """The user's own `docmost` MCP server entry, so the headless run reaches Docmost without project settings."""
    configured = os.environ.get("DOCMOST_MCP_CONFIG")
    try:
        if configured:
            return json.loads(Path(configured).read_text(encoding="utf-8"))
        user_config = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    servers = user_config.get("mcpServers") if isinstance(user_config, dict) else None
    server = servers.get(DOCMOST_SERVER) if isinstance(servers, dict) else None
    return {"mcpServers": {DOCMOST_SERVER: server}} if server else None


def build_prompt(from_ref: str, to_ref: str, files: list[str]) -> str:
    return PROMPT_TEMPLATE.format(
        from_ref=from_ref[:12],
        to_ref=to_ref[:12],
        commits=commit_summary(from_ref=from_ref, to_ref=to_ref),
        files="\n".join(f"- {path}" for path in files),
        diff=build_review_diff(from_ref=from_ref, to_ref=to_ref, files=files),
        verdict=VERDICT_PREFIX,
        overview=OVERVIEW_PAGE_ID,
        changelog=CHANGELOG_PAGE_ID,
    )


def manual_prompt(from_ref: str, to_ref: str) -> str:
    return MANUAL_PROMPT_TEMPLATE.format(
        from_ref=from_ref[:12],
        to_ref=to_ref[:12],
        overview=OVERVIEW_PAGE_ID,
        changelog=CHANGELOG_PAGE_ID,
    )


def _fingerprint(from_ref: str, to_ref: str, blobs: dict[str, str]) -> str | None:
    return review_fingerprint(
        hook_id=HOOK_ID,
        prompt_template=PROMPT_TEMPLATE,
        from_ref=from_ref,
        to_ref=to_ref,
        blobs=blobs,
    )


def _warn(message: str, from_ref: str, to_ref: str) -> int:
    print(f"{HOOK_ID}: {message} Docmost was not updated; the push goes on. To record it later:", file=sys.stderr)
    print(paste_block(manual_prompt(from_ref=from_ref, to_ref=to_ref)), file=sys.stderr)
    return 0


def _run() -> int:
    if sys.argv[1:] not in ([], ["--working-tree"]):
        print(f"Usage: {sys.argv[0]} [--working-tree]", file=sys.stderr)
        return 64

    if not pushes_live_branch():
        print(f"{HOOK_ID}: not a push to main; skipping.")
        return 0

    review_range = resolve_review_range(load_hook_settings(), working_tree=sys.argv[1:] == ["--working-tree"])
    if review_range is None:
        print(f"{HOOK_ID}: no comparable remote ref for this push; skipping.")
        return 0

    from_ref, to_ref = review_range
    files = select_relevant_files(sorted(changed_files_in_range(from_ref=from_ref, to_ref=to_ref)))
    if not files:
        print(f"{HOOK_ID}: no runtime changes in this push; skipping.")
        return 0

    blobs = blob_ids(paths=files, to_ref=to_ref)
    fingerprint = _fingerprint(from_ref=from_ref, to_ref=to_ref, blobs=blobs)
    if already_passed(hook_id=HOOK_ID, fingerprint=fingerprint):
        print(f"{HOOK_ID}: this exact change is already recorded; skipping.")
        return 0

    server_config = docmost_server_config()
    if server_config is None:
        return _warn(f"no `{DOCMOST_SERVER}` MCP server in ~/.claude.json (or DOCMOST_MCP_CONFIG).", from_ref, to_ref)

    print(f"{HOOK_ID}: checking {len(files)} file(s) in {from_ref[:12]}..{to_ref[:12]} for business logic", flush=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as mcp_config:
        json.dump(server_config, mcp_config)
        mcp_config.flush()
        completed = run_claude(
            hook_id=HOOK_ID,
            prompt=build_prompt(from_ref=from_ref, to_ref=to_ref, files=files),
            agent=None,
            allowed_tools=READ_ONLY_TOOLS + DOCMOST_TOOLS,
            disallowed_tools=BLOCKED_TOOLS,
            extra_args=("--mcp-config", mcp_config.name, "--strict-mcp-config"),
        )
    if completed is None:
        return 0

    report = tagged_lines(output=completed.stdout, prefixes=REPORT_PREFIXES)
    if report:
        print("\n".join(report), flush=True)

    verdict = parse_verdict(output=completed.stdout, prefix=VERDICT_PREFIX)
    if completed.returncode != 0 or verdict not in ("UPDATED", "NONE"):
        print(completed.stderr.strip(), file=sys.stderr)
        return _warn("Claude run failed or could not write to Docmost.", from_ref, to_ref)

    record_pass(hook_id=HOOK_ID, fingerprint=fingerprint)
    if verdict == "NONE":
        print(f"{HOOK_ID}: no business-logic change; Docmost unchanged.")
    else:
        print(f"{HOOK_ID}: Docmost (Home -> pyAvanza) updated. {SKIP_HINT}")
    return 0


def main() -> int:
    try:
        return _run()
    except Exception as error:
        print(f"{HOOK_ID}: {error!r}; skipping (advisory).", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
