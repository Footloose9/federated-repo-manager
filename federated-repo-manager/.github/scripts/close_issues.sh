#!/usr/bin/env bash
# Close reconciliation issues for RESOLVED - called by reconcile.yml
set -euo pipefail

REPORT=$(cat "${1}")
echo "$REPORT" | jq -c '.results[] | select(.status=="RESOLVED")' | while read -r R; do
  CORR=$(echo "$R" | jq -r .correlation_id)
  EXISTING=$(gh api -H "Accept: application/vnd.github+json" \
    "/repos/${GITHUB_REPOSITORY}/issues" \
    --jq ".[] | select(.title | contains(\"${CORR}\")) | .number" 2>/dev/null | head -1)
  if [[ -n "$EXISTING" ]]; then
    gh api -X PATCH -H "Accept: application/vnd.github+json" \
      "/repos/${GITHUB_REPOSITORY}/issues/${EXISTING}" \
      -f state=closed \
      -f body="✅ **Resolved**: Reconciliation confirmed for correlation \`${CORR}\`.

Expected and actual state now match.

*Resolved at $(date -u +%Y-%m-%dT%H:%M:%SZ)*" >/dev/null
  fi
done
