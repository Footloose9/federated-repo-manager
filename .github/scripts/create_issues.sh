#!/usr/bin/env bash
# Create reconciliation issues for UNRESOLVED - called by reconcile.yml
set -euo pipefail

REPORT=$(cat "${1}")
echo "$REPORT" | jq -c '.results[] | select(.status=="UNRESOLVED")' | while read -r R; do
  CORR=$(echo "$R" | jq -r .correlation_id)
  REPO=$(echo "$R" | jq -r .repository)
  NOTES=$(echo "$R" | jq -r '.notes | join("; ")')
  EXPECTED_SHA=$(echo "$R" | jq -r .expected_sha)
  ACTUAL_SHA=$(echo "$R" | jq -r .actual_sha)
  EXPECTED_CONC=$(echo "$R" | jq -r .expected_conclusion)
  ACTUAL_CONC=$(echo "$R" | jq -r .actual_conclusion)

  EXISTING=$(gh api -H "Accept: application/vnd.github+json" \
    "/repos/${GITHUB_REPOSITORY}/issues" \
    --jq ".[] | select(.title | contains(\"${CORR}\")) | .number" 2>/dev/null | head -1)

  if [[ -n "$EXISTING" ]]; then
    gh api -X PATCH -H "Accept: application/vnd.github+json" \
      "/repos/${GITHUB_REPOSITORY}/issues/${EXISTING}" \
      -f state=open \
      -f body="**Update**: Reconciliation still UNRESOLVED for correlation \`${CORR}\` in ${REPO}.

${NOTES}

*Re-reconciled at $(date -u +%Y-%m-%dT%H:%M:%SZ)*" >/dev/null
  else
    gh api -X POST -H "Accept: application/vnd.github+json" \
      "/repos/${GITHUB_REPOSITORY}/issues" \
      -f title="[UNRESOLVED] Federated reconciliation: ${CORR}" \
      -f body="Federated reconciliation detected drift for correlation \`${CORR}\` in repository **${REPO}**.

**Details:**
- Expected SHA: ${EXPECTED_SHA}
- Actual SHA: ${ACTUAL_SHA}
- Expected conclusion: ${EXPECTED_CONC}
- Actual conclusion: ${ACTUAL_CONC}
- Notes: ${NOTES}

**Receipt:** \$(echo "$R" | jq -r .ref)

*First detected at $(date -u +%Y-%m-%dT%H:%M:%SZ)*" \
      -f labels='["federation","unresolved","reconciliation"]' >/dev/null
  fi
done
