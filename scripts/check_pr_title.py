"""Fail unless $PR_TITLE is a Conventional Commit with COMMS keys where a release is cut."""

from __future__ import annotations

import os
import re
import sys

TYPES = "feat|fix|perf|refactor|revert|docs|chore|ci|test|style|build"
NO_RELEASE = {"docs", "chore", "ci", "test", "style", "build"}
PATTERN = re.compile(rf"^(?P<type>{TYPES})(?:\((?P<scope>[^)]+)\))?(?P<bang>!)?: (?P<subject>\S.*)$")
KEY = re.compile(r"^COMMS-\d+$")
KEY_ANYWHERE = re.compile(r"\bCOMMS-\d+", re.IGNORECASE)


def check(title: str) -> str | None:
    m = PATTERN.match(title)
    if not m:
        return f"not a Conventional Commit: {title!r} (e.g. 'feat(COMMS-1): add X')"
    if m["type"] != "revert" and KEY_ANYWHERE.search(m["subject"]):
        return "ticket keys go in the scope, not the subject"
    scope = m["scope"]
    keys = [k.strip() for k in scope.split(",")] if scope else []
    needs_key = m["type"] not in NO_RELEASE or m["bang"]
    if needs_key and not keys:
        return f"'{m['type']}' changes cut a release and need a COMMS key in the scope"
    if keys and not all(KEY.match(k) for k in keys):
        return f"scope must list COMMS keys, comma-separated: {scope!r}"
    return None


if __name__ == "__main__":
    err = check(os.environ.get("PR_TITLE", ""))
    if err:
        print(f"::error::{err}")
        sys.exit(1)
    print("PR title OK")
