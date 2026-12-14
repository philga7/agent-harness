"""Stage the workflow token for the @claude build job (COMMS-17).

Python port of philga7/informed-news scripts/stage-claude-checkout-auth.mjs.

actions/checkout@v7 stores the workflow token as ``http.extraheader`` behind ``includeIf.gitdir``.
anthropics/claude-code-action@v1 only clears ``include.path``, so that header would win over the action's app
token and ``git push`` would run as github-actions[bot], which does not trigger CI. This script removes those
headers and puts the workflow token on the origin URL so the action can still fetch. The action then replaces
the URL with its own claude[bot] app token. Do not pass that app token in here, and never print any token.

Runs in the checkout directory with ``GITHUB_TOKEN`` set. Standard library only; git runs via argv lists.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from urllib.parse import quote

EXTRA_KEYS = ("http.https://github.com/.extraheader", "http.extraheader")
INCLUDE_KEYS = r"^(include\.path|includeif\.gitdir:.*\.path)$"
REPO_PATH = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class StageError(Exception):
    """A failure whose message is safe to print (already redacted)."""


def _redact(text: str, token: str) -> str:
    if not text or not token:
        return text or ""
    out = text.replace(token, "[redacted]")
    encoded = quote(token, safe="")
    if encoded != token:
        out = out.replace(encoded, "[redacted]")
    return out


def _git(args: list[str], token: str, *, allow_fail: bool = False) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except OSError as exc:
        raise StageError(_redact(str(exc), token)) from None
    if not allow_fail and result.returncode != 0:
        err = _redact(result.stderr.strip(), token)
        raise StageError(err or f"git {args[0]} failed")
    return result


def _included_files(token: str) -> list[str]:
    listed = _git(["config", "--local", "--get-regexp", INCLUDE_KEYS], token, allow_fail=True)
    if listed.returncode != 0:
        return []
    files: list[str] = []
    for line in listed.stdout.splitlines():
        key, _, path = line.strip().partition(" ")
        if re.match(INCLUDE_KEYS, key, re.I) and path.strip() and path.strip() not in files:
            files.append(path.strip())
    return files


def _strip_extra_headers(files: list[str], token: str) -> None:
    for key in EXTRA_KEYS:
        _git(["config", "--local", "--unset-all", key], token, allow_fail=True)
    for path in files:
        for key in EXTRA_KEYS:
            _git(["config", "--file", path, "--unset-all", key], token, allow_fail=True)


def _assert_no_extra_header(files: list[str], token: str) -> None:
    # --list includes global and system config. A header there fails this step on purpose: it would still
    # authenticate the later push.
    listed = _git(["config", "--list", "--show-origin"], token, allow_fail=True)
    if "extraheader" in (listed.stdout + listed.stderr).lower():
        raise StageError("checkout authorization header is still set")
    for path in files:
        shown = _git(["config", "--file", path, "--list"], token, allow_fail=True)
        if "extraheader" in (shown.stdout + shown.stderr).lower():
            raise StageError("an included git config still has an authorization header")


def parse_origin(url: str) -> tuple[str, str]:
    """Return (host, owner/repo) for an https github.com origin, dropping any userinfo."""
    if not url.startswith("https://"):
        raise StageError("origin must be an https URL")
    rest = url[len("https://") :]
    authority, slash, path = rest.partition("/")
    if not slash:
        raise StageError("origin must include an owner and repo")
    host = authority.rpartition("@")[2]
    repo_path = path.removesuffix(".git")
    if host != "github.com":
        raise StageError("origin host must be github.com")
    if not REPO_PATH.match(repo_path):
        raise StageError("origin path must be owner/repo")
    return host, repo_path


def stage(token: str) -> None:
    if not token:
        raise StageError("GITHUB_TOKEN is required")
    origin = _git(["remote", "get-url", "origin"], token).stdout.strip()
    host, repo_path = parse_origin(origin)
    files = _included_files(token)
    _strip_extra_headers(files, token)
    _assert_no_extra_header(files, token)
    stamped = f"https://x-access-token:{quote(token, safe='')}@{host}/{repo_path}.git"
    _git(["remote", "set-url", "origin", stamped], token)


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "")
    try:
        stage(token)
    except StageError as exc:
        print(_redact(str(exc), token), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
