#!/usr/bin/env bash
# Smoke tests of a CMS: the checks of `smoke` in .github/security.json.
#
#   smoke.sh BASE_URL [BUILD]
#
# BUILD (sha-<commit>): /healthz/ must answer it, so the tests hit the new
# revision and not the old one still draining. Every check is retried as a
# whole (`attempts`, `retry_delay_seconds`): right after a rollout, the first
# requests may meet a cold container or a cache being rebuilt.
# Exits 1 when a check still fails after the last attempt.
# SECURITY_CONFIG overrides the path of the configuration.
set -euo pipefail

base=${1:?usage: smoke.sh BASE_URL [BUILD]}
base=${base%/}
build=${2:-}
config=${SECURITY_CONFIG:-"$(git rev-parse --show-toplevel)/.github/security.json"}

attempts=$(jq -r '.smoke.attempts' "$config")
delay=$(jq -r '.smoke.retry_delay_seconds' "$config")
timeout=$(jq -r '.smoke.timeout_seconds' "$config")
# A configuration that lists nothing would pass every rollout.
[ "$(jq '.smoke.checks | length' "$config")" -gt 0 ] || { echo "::error::No smoke check in $config"; exit 1; }
body=$(mktemp)
trap 'rm -f "$body"' EXIT

# One check, from its JSON. Prints a line per failure, returns 1 on any.
check() {
    local check=$1 name path expected url status failed=0
    name=$(jq -r .name <<< "$check")
    path=$(jq -r .path <<< "$check")
    expected=$(jq -r .status <<< "$check")
    # Random, so neither the proxy nor a browser cache answers in place of the CMS.
    url="$base$path?smoke=$(date +%s)$RANDOM"
    status=$(curl -sS -o "$body" -w '%{http_code}' --max-time "$timeout" "$url" || echo 000)
    if [ "$status" != "$expected" ]; then
        echo "  ✗ $name ($path): HTTP $status, expected $expected"
        failed=1
    fi
    while IFS= read -r needle; do
        grep -qF -- "$needle" "$body" || { echo "  ✗ $name ($path): missing \"$needle\""; failed=1; }
    done < <(jq -r '.contains // [] | .[]' <<< "$check")
    while IFS= read -r needle; do
        ! grep -qF -- "$needle" "$body" || { echo "  ✗ $name ($path): error page (\"$needle\")"; failed=1; }
    done < <(jq -r '.smoke.forbidden[]' "$config")
    if [ "$path" = /healthz/ ] && [ -n "$build" ] && [ "$(cat "$body")" != "$build" ]; then
        echo "  ✗ $name ($path): serves $(head -c 80 "$body"), expected $build"
        failed=1
    fi
    [ "$failed" = 0 ] && echo "  ✓ $name ($path)"
    return "$failed"
}

for attempt in $(seq "$attempts"); do
    echo "Smoke tests of $base, attempt $attempt/$attempts"
    failed=0
    while IFS= read -r c; do
        check "$c" || failed=1
    done < <(jq -c '.smoke.checks[]' "$config")
    [ "$failed" = 0 ] && exit 0
    [ "$attempt" = "$attempts" ] || sleep "$delay"
done
echo "::error::Smoke tests of $base failed after $attempts attempts"
exit 1
