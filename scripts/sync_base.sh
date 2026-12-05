#!/usr/bin/env bash
# Choose the upstream commit the sync rebases onto.
#
#   sync_base.sh [POLL_SECONDS]
#
# Prints base=<sha> and tag=<name> on stdout. The base is the newest upstream
# release tag reachable from upstream/main, so the sync follows upstream's
# releases rather than carrying commits in flight. Upstream's Test must also
# have passed on that commit: a brand-new release may not have finished
# testing yet, so poll for up to POLL_SECONDS (default 3600). A failed or
# unproven upstream Test exits 1 rather than let the sync build on it.
#
# Needs an `upstream` remote with `git fetch upstream main --tags` done.
set -euo pipefail

UPSTREAM_REPO=boldsoftware/shelley
POLL=${1:-3600}

note() { echo "$@" >&2; }

tip=$(git rev-parse upstream/main)
tag=$(git tag --merged upstream/main --list 'v*' | sort -V | tail -1)
if [ -z "$tag" ]; then
  note "No release tag on upstream/main; upstream has no release to follow."
  exit 1
fi
base=$(git rev-parse "$tag^{commit}")

conclusion() {
  gh api "repos/$UPSTREAM_REPO/actions/runs?head_sha=$base&per_page=50" \
    --jq '[.workflow_runs[] | select(.name == "Test")] | sort_by(.run_started_at) | last | "\(.status)/\(.conclusion)"' \
    2>/dev/null || echo ""
}

gaveup=$((SECONDS + POLL))
while true; do
  state=$(conclusion)
  case "$state" in
    completed/success) break ;;
    completed/*)
      note "Upstream's Test failed on $tag ($base); refusing to build on it."
      exit 1
      ;;
  esac
  if [ -z "${state%/}" ] || [ "${state%/}" = "/" ]; then
    note "No Test run yet for $tag ($base)."
  else
    note "Upstream's Test on $tag ($base) is $state."
  fi
  if [ "$SECONDS" -ge "$gaveup" ]; then
    note "Gave up after ${POLL}s without a passing Test on $tag ($base)."
    exit 1
  fi
  sleep 60
done

if [ "$base" != "$tip" ]; then
  note "Waiting for upstream: $tag is the newest release, $tip is main."
fi
echo "base=$base"
echo "tag=$tag"
