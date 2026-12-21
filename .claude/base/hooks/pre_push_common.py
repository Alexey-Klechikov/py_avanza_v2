"""Shared helpers for the Claude pre-push hooks: the repository's hook settings, revision ranges and diffs, the
headless Claude run, pass records, and the paste-ready fix prompt.

Standard library only, compatible with Python 3.9+: pre-commit runs the hooks with whatever `python3` is on PATH.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# This file sits at <repository>/.claude/base/hooks/
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
HOOK_SETTINGS_PATH = REPOSITORY_ROOT / ".claude" / "pre-push.json"
WORKING_TREE = "working-tree"
READ_ONLY_TOOLS = ("Read", "Grep", "Glob")
VERDICT_PREFIX = "VERDICT:"
MAX_DIFF_CHARS = 200_000
TIMED_OUT_RETURN_CODE = 124
DEFAULT_TIMEOUT_SECONDS = 900
PASS_RECORD_DIRECTORY = "claude-gates"
PASTE_MARKER = "-" * 30 + " paste into Claude Code " + "-" * 30
DOCUMENTATION_GATE = ".claude/base/hooks/pre_push_documentation.py"
REVIEW_GATE = ".claude/base/hooks/pre_push_review.py"
_VSCODE_BUNDLED_CLI_GLOB = ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude"
# Files whose content is part of every gate's standard: a change to any of them invalidates recorded passes
_STANDARD_SUFFIXES = (".md", ".py", ".json")
_PERSONAL_SETTINGS = "settings.local.json"


@dataclass(frozen=True)
class HookSettings:
    """`.claude/pre-push.json`: what differs between repositories that share these hooks."""

    base_branch: str = "origin/main"
    # Globs listed to the agents by name but left out of diffs and code review (lock files, generated snapshots)
    generated_files: tuple[str, ...] = ()
    # The one command the reviewer may run; without one the reviewer gets no shell
    review_test_command: str | None = None
    # Validation steps for the paste-ready fix prompt
    validation_instructions: str = "Validate with the focused tests for each touched module, then the full suite."


def load_hook_settings() -> HookSettings:
    if not HOOK_SETTINGS_PATH.is_file():
        return HookSettings()

    configured = json.loads(HOOK_SETTINGS_PATH.read_text(encoding="utf-8"))
    defaults = HookSettings()
    return HookSettings(
        base_branch=configured.get("base_branch", defaults.base_branch),
        generated_files=tuple(configured.get("generated_files", defaults.generated_files)),
        review_test_command=configured.get("review_test_command", defaults.review_test_command),
        validation_instructions=configured.get("validation_instructions", defaults.validation_instructions),
    )


def parse_scope_arguments(description: str) -> argparse.Namespace:
    argument_parser = argparse.ArgumentParser(description=description)
    scope = argument_parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--working-tree",
        action="store_true",
        help="Check upstream..working tree, uncommitted and untracked files included.",
    )
    scope.add_argument(
        "--pr",
        action="store_true",
        help="Check everything the branch adds on top of the base branch, as a pull request reviewer sees it.",
    )
    return argument_parser.parse_args()


def git_output(args: list[str], allowed_exit_codes: tuple[int, ...] = (0,)) -> str:
    """Stdout of a git command, or "" when it fails; `diff --no-index` exits 1 when files differ."""
    completed = subprocess.run(["git", *args], check=False, capture_output=True, text=True, cwd=REPOSITORY_ROOT)
    if completed.returncode not in allowed_exit_codes:
        return ""
    return completed.stdout


def git_lines(args: list[str]) -> list[str]:
    return [line.strip() for line in git_output(args).splitlines() if line.strip()]


def pushed_range_from_env() -> tuple[str, str] | None:
    """The commits of this push, from the refs pre-commit passes to pre-push hooks."""
    from_ref = os.environ.get("PRE_COMMIT_FROM_REF")
    if not from_ref:
        return None
    return from_ref, os.environ.get("PRE_COMMIT_TO_REF") or "HEAD"


def _first_existing_ref(candidates: list[str]) -> str | None:
    for candidate in candidates:
        resolved = git_lines(["rev-parse", "--verify", "--quiet", candidate])
        if resolved:
            return resolved[0]
    return None


def resolve_review_range(
    hook_settings: HookSettings,
    working_tree: bool = False,
    pull_request: bool = False,
) -> tuple[str, str] | None:
    """(from_ref, to_ref) to check; to_ref is WORKING_TREE for uncommitted changes. None when nothing compares."""
    to_ref = os.environ.get("PRE_COMMIT_TO_REF") or "HEAD"
    if pull_request:
        base_commit = _first_existing_ref([hook_settings.base_branch])
        return (base_commit, to_ref) if base_commit else None

    push_range = pushed_range_from_env()
    if push_range is not None and not working_tree:
        return push_range

    upstream_commit = _first_existing_ref(["@{upstream}", hook_settings.base_branch])
    if upstream_commit is None:
        return None
    return upstream_commit, WORKING_TREE if working_tree else "HEAD"


def untracked_files() -> list[str]:
    return [path for path in git_lines(["ls-files", "--others", "--exclude-standard"]) if not path.endswith("/")]


def changed_files_in_range(from_ref: str, to_ref: str, diff_filter: str = "ACMR") -> list[str]:
    if to_ref != WORKING_TREE:
        return git_lines(["diff", "--name-only", f"--diff-filter={diff_filter}", f"{from_ref}...{to_ref}"])

    tracked_paths = git_lines(["diff", "--name-only", f"--diff-filter={diff_filter}", from_ref, "--"])
    return sorted(set(tracked_paths) | set(untracked_files()))


def is_generated(path: str, hook_settings: HookSettings) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in hook_settings.generated_files)


def _build_untracked_diff(paths: list[str]) -> str:
    sections = []
    for path in paths:
        file_path = REPOSITORY_ROOT / path
        if file_path.is_symlink() or not file_path.is_file():
            continue
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        sections.append(f"diff --git a/{path} b/{path}\nnew untracked file\n+++ b/{path}\n")
        sections.extend(f"+{line}\n" for line in lines)
    return "".join(sections)


def build_review_diff(from_ref: str, to_ref: str, files: list[str]) -> str:
    """The diff embedded in the prompt, so the agents need no git commands (`git diff --output` writes files)."""
    revision = from_ref if to_ref == WORKING_TREE else f"{from_ref}...{to_ref}"
    diff = git_output(["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=5", revision, "--", *files])
    if to_ref == WORKING_TREE:
        untracked = set(untracked_files())
        diff += _build_untracked_diff([path for path in files if path in untracked])
    if len(diff) <= MAX_DIFF_CHARS:
        return diff
    return diff[:MAX_DIFF_CHARS] + f"\n[diff truncated to {MAX_DIFF_CHARS} characters; Read the files for the rest]"


def tagged_lines(output: str, prefixes: tuple[str, ...]) -> list[str]:
    stripped_lines = (line.strip().strip("`*") for line in output.splitlines())
    return [line for line in stripped_lines if line.startswith(prefixes)]


def parse_verdict(output: str, prefix: str = VERDICT_PREFIX) -> str | None:
    """The word after the last verdict line, upper-cased (`VERDICT: FAIL (2 High)` gives `FAIL (2 HIGH)`)."""
    verdict_lines = tagged_lines(output=output, prefixes=(prefix,))
    if not verdict_lines:
        return None
    return verdict_lines[-1].removeprefix(prefix).strip().upper()


def _extension_version(cli_path: Path) -> tuple[int, ...]:
    """`.../anthropic.claude-code-2.1.294-darwin-arm64/...` gives (2, 1, 294), so 2.1.100 sorts after 2.1.99."""
    version_match = re.search(r"anthropic\.claude-code-(\d+(?:\.\d+)*)", str(cli_path))
    return tuple(int(part) for part in version_match.group(1).split(".")) if version_match else ()


def find_claude_cli() -> str | None:
    """CLAUDE_CLI, then PATH, then the newest CLI bundled with the VS Code extension."""
    configured_cli = os.environ.get("CLAUDE_CLI") or shutil.which("claude")
    if configured_cli:
        return configured_cli
    newest_bundled_cli = max(Path.home().glob(_VSCODE_BUNDLED_CLI_GLOB), key=_extension_version, default=None)
    return str(newest_bundled_cli) if newest_bundled_cli else None


def _build_command(
    claude_cli: str,
    prompt: str,
    agent: str | None,
    allowed_tools: tuple[str, ...],
    disallowed_tools: tuple[str, ...],
    extra_args: tuple[str, ...],
) -> list[str]:
    command = [claude_cli, "-p", prompt]
    if agent:
        command.extend(["--agent", agent])
    command.extend(
        [
            # Tools outside the allow list are denied instead of prompting nobody
            "--permission-mode",
            "dontAsk",
            # Only the repository's settings: user and local settings can allow more tools
            "--setting-sources",
            "project",
            "--allowed-tools",
            *allowed_tools,
            "--settings",
            '{"disableAllHooks": true}',
            "--output-format",
            "text",
            *extra_args,
        ],
    )
    # Deny rules win over allow rules, so a denied path stays read-only inside an allowed directory
    if disallowed_tools:
        command.extend(["--disallowed-tools", *disallowed_tools])
    max_budget = os.environ.get("CLAUDE_REVIEW_MAX_BUDGET_USD")
    if max_budget:
        command.extend(["--max-budget-usd", max_budget])
    return command


def run_claude(
    hook_id: str,
    prompt: str,
    agent: str | None,
    allowed_tools: tuple[str, ...],
    disallowed_tools: tuple[str, ...] = (),
    extra_args: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str] | None:
    """A headless Claude run, or None when no CLI is found (the gate then skips)."""
    claude_cli = find_claude_cli()
    if claude_cli is None:
        print(f"{hook_id}: Claude Code CLI not found (set CLAUDE_CLI); skipping.", file=sys.stderr)
        return None

    command = _build_command(claude_cli, prompt, agent, allowed_tools, disallowed_tools, extra_args)
    raw_timeout = os.environ.get("CLAUDE_REVIEW_TIMEOUT_SECONDS", "")
    timeout_seconds = int(raw_timeout) if raw_timeout.isdigit() else DEFAULT_TIMEOUT_SECONDS
    try:
        return subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            cwd=REPOSITORY_ROOT,
            stdin=subprocess.DEVNULL,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            args=command,
            returncode=TIMED_OUT_RETURN_CODE,
            stdout="",
            stderr=f"timed out after {timeout_seconds}s",
        )


def _symlink_blob_id(path: str) -> str:
    """Git stores a symlink as a blob of its target path; `git hash-object` would follow the link instead."""
    target = os.readlink(REPOSITORY_ROOT / path).encode()
    return hashlib.sha1(b"blob %d\0" % len(target) + target).hexdigest()


def blob_ids(paths: list[str], to_ref: str) -> dict[str, str]:
    if not paths:
        return {}
    if to_ref != WORKING_TREE:
        ids = git_lines(["rev-parse", *(f"{to_ref}:{path}" for path in paths)])
        return dict(zip(paths, ids)) if len(ids) == len(paths) else _report_unfingerprinted()

    symlink_ids = {path: _symlink_blob_id(path) for path in paths if (REPOSITORY_ROOT / path).is_symlink()}
    file_paths = [path for path in paths if path not in symlink_ids]
    file_ids = git_lines(["hash-object", "--", *file_paths]) if file_paths else []
    if len(file_ids) != len(file_paths):
        return _report_unfingerprinted()
    return {**dict(zip(file_paths, file_ids)), **symlink_ids}


def _report_unfingerprinted() -> dict[str, str]:
    print("Could not fingerprint the reviewed files; this pass will not be recorded.", file=sys.stderr)
    return {}


def _standard_files() -> list[Path]:
    """CLAUDE.md and the Claude configuration; os.walk does not follow the `.claude/rules/base` link twice."""
    standard_files = [REPOSITORY_ROOT / "CLAUDE.md"]
    for directory, directory_names, file_names in os.walk(REPOSITORY_ROOT / ".claude"):
        directory_names[:] = sorted(name for name in directory_names if name != "__pycache__")
        standard_files.extend(
            Path(directory) / name
            for name in sorted(file_names)
            if name.endswith(_STANDARD_SUFFIXES) and name != _PERSONAL_SETTINGS
        )
    return [path for path in standard_files if path.is_file()]


def review_fingerprint(
    hook_id: str,
    prompt_template: str,
    from_ref: str,
    to_ref: str,
    blobs: dict[str, str],
) -> str | None:
    """Identifies one gate run over one content state: merge base, file blobs and deletions, prompt, and standards."""
    merge_base = git_lines(["merge-base", from_ref, "HEAD" if to_ref == WORKING_TREE else to_ref])
    if not blobs or not merge_base:
        return None
    revision = [merge_base[0]] if to_ref == WORKING_TREE else [merge_base[0], to_ref]
    deleted_paths = git_lines(["diff", "--name-only", "--diff-filter=D", *revision, "--"])
    reviewed = [f"{path}:{blobs[path]}" for path in sorted(blobs)] + [f"{path}:deleted" for path in deleted_paths]
    standards = [path.read_text(encoding="utf-8", errors="replace") for path in _standard_files()]
    entries = [hook_id, prompt_template, *standards, merge_base[0], *reviewed]
    return hashlib.sha256("\n".join(entries).encode()).hexdigest()


def _pass_record_path(hook_id: str) -> Path | None:
    git_path = git_lines(["rev-parse", "--git-path", f"{PASS_RECORD_DIRECTORY}/{hook_id}"])
    return REPOSITORY_ROOT / git_path[0] if git_path else None


def already_passed(hook_id: str, fingerprint: str | None) -> bool:
    record = _pass_record_path(hook_id)
    if fingerprint is None or record is None or not record.is_file():
        return False
    return record.read_text(encoding="utf-8").strip() == fingerprint


def record_pass(hook_id: str, fingerprint: str | None) -> None:
    record = _pass_record_path(hook_id)
    if fingerprint is None or record is None:
        return
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(fingerprint + "\n", encoding="utf-8")


def self_check_instructions(hook_settings: HookSettings) -> str:
    return (
        f"Then: {hook_settings.validation_instructions} Commit the untracked files that belong to this change and ask "
        "before deleting any, since untracked files change the reviewed set. Finally run both push gates in the "
        "background (each can take several minutes), in this order: "
        f"`python3 {DOCUMENTATION_GATE} --working-tree`, then `python3 {REVIEW_GATE} --working-tree`. Verify and fix "
        "anything they report, and rerun until both exit 0; a passing run records the reviewed state so the next "
        "`git push` of exactly this content skips it. Commit all resulting changes, including any documentation "
        "edits made by the gate, and do not push."
    )


def paste_block(prompt: str) -> str:
    return f"{PASTE_MARKER}\n{prompt.strip()}\n{PASTE_MARKER}"
