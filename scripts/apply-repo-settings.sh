#!/usr/bin/env bash
# Compare GitHub with the checked-in main ruleset and squash defaults (COMMS-16).
# Dry-run unless Phil passes --apply with his own admin gh login. Agents never run --apply.
# No tokens in this file. gh uses the caller's existing login.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ruleset_file="${root}/.github/rulesets/main-requires-ci.json"
repo="philga7/agent-harness"
apply=0

usage() {
	echo "usage: scripts/apply-repo-settings.sh [--apply]" >&2
	exit 2
}

if [[ $# -gt 1 ]]; then usage; fi
if [[ $# -eq 1 ]]; then
	case "$1" in
	--apply) apply=1 ;;
	*) usage ;;
	esac
fi

echo "Comparing GitHub settings for ${repo} with the checked-in ruleset. No writes unless --apply."

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

ruleset_name="$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["name"])' "$ruleset_file")"

# agent-harness started with no ruleset, so find it by name instead of a fixed id.
gh api "repos/${repo}/rulesets?per_page=100" >"${tmpdir}/rulesets.json"
ruleset_id="$(
	python3 -I -c '
import json, sys
matches = [r["id"] for r in json.load(open(sys.argv[1])) if r.get("name") == sys.argv[2]]
if len(matches) > 1:
    sys.exit(f"more than one ruleset is named {sys.argv[2]!r}: {matches}")
print(matches[0] if matches else "")
' "${tmpdir}/rulesets.json" "$ruleset_name"
)"

if [[ -n "$ruleset_id" ]]; then
	gh api "repos/${repo}/rulesets/${ruleset_id}" >"${tmpdir}/live-ruleset.json"
else
	echo '{}' >"${tmpdir}/live-ruleset.json"
fi
gh api "repos/${repo}" >"${tmpdir}/live-repo.json"

python3 -I - "$ruleset_file" "${tmpdir}/live-ruleset.json" "${tmpdir}/live-repo.json" "$tmpdir" <<'EOF'
import json
import sys

ruleset_file, live_ruleset, live_repo, out = sys.argv[1:5]
DROP = ("id", "source_type", "source", "node_id", "created_at", "updated_at", "current_user_can_bypass", "_links")


def sort_value(value):
    if isinstance(value, list):
        items = [sort_value(v) for v in value]
        for key in ("type", "actor_type", "context"):
            if items and all(isinstance(i, dict) and key in i for i in items):
                return sorted(items, key=lambda i: str(i[key]))
        return items
    if isinstance(value, dict):
        return {k: sort_value(value[k]) for k in sorted(value)}
    return value


def dump(name, value):
    with open(f"{out}/{name}", "w", encoding="utf-8") as fh:
        fh.write(json.dumps(sort_value(value), indent=2) + "\n")


with open(ruleset_file, encoding="utf-8") as fh:
    dump("checked-ruleset.json", json.load(fh))
with open(live_ruleset, encoding="utf-8") as fh:
    live = json.load(fh)
dump("live-ruleset.json", {k: v for k, v in live.items() if k not in DROP})
with open(live_repo, encoding="utf-8") as fh:
    repo = json.load(fh)
keys = ("squash_merge_commit_title", "squash_merge_commit_message")
dump("live-squash.json", {k: repo.get(k) for k in keys})
dump("expected-squash.json", {"squash_merge_commit_title": "PR_TITLE", "squash_merge_commit_message": "PR_BODY"})
EOF

if [[ -n "$ruleset_id" ]]; then
	echo "Ruleset \"${ruleset_name}\" (id ${ruleset_id}, live vs .github/rulesets/main-requires-ci.json):"
else
	echo "Ruleset \"${ruleset_name}\" does not exist on GitHub yet (empty vs .github/rulesets/main-requires-ci.json):"
fi
# diff exits 0 (same), 1 (different) or 2+ (error); only an error stops the script.
show_diff() {
	local rc=0
	diff -u --label "$1" --label "$2" "$3" "$4" || rc=$?
	if [[ "$rc" -gt 1 ]]; then
		echo "diff failed (exit ${rc})" >&2
		exit "$rc"
	fi
	if [[ "$rc" -eq 0 ]]; then echo "$5: no difference"; fi
}

show_diff "live ruleset" "checked-in ruleset" \
	"${tmpdir}/live-ruleset.json" "${tmpdir}/checked-ruleset.json" "ruleset"

echo "Squash defaults (live vs PR_TITLE / PR_BODY):"
show_diff "live squash defaults" "checked-in squash defaults" \
	"${tmpdir}/live-squash.json" "${tmpdir}/expected-squash.json" "squash defaults"

if [[ -n "$ruleset_id" ]]; then
	action="would update ruleset ${ruleset_id} (PUT)"
else
	action="would create the ruleset (POST)"
fi

if [[ "$apply" -eq 0 ]]; then
	echo "Dry run. Nothing was changed. With --apply this ${action} and set squash defaults to PR_TITLE / PR_BODY (PATCH)."
	exit 0
fi

cd "$root"
if [[ -n "$ruleset_id" ]]; then
	echo "Updating ruleset ${ruleset_id} on ${repo}."
	gh api -X PUT "repos/${repo}/rulesets/${ruleset_id}" --input .github/rulesets/main-requires-ci.json
else
	echo "Creating ruleset \"${ruleset_name}\" on ${repo}."
	gh api -X POST "repos/${repo}/rulesets" --input .github/rulesets/main-requires-ci.json
fi
echo "Setting squash defaults on ${repo}."
gh api -X PATCH "repos/${repo}" \
	-f squash_merge_commit_title=PR_TITLE \
	-f squash_merge_commit_message=PR_BODY
