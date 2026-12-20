#!/bin/bash
# Pull-based deploy, run as root every 5 minutes by factcheck-autodeploy.timer.
# If main has a new commit and its GitHub "pytest" check passed, deploy that exact commit.
# GitHub holds no AWS credentials: the server only reads the public repo and the public checks API.
set -euo pipefail
REPO=ABHISEK45/fact-check-agent
cd /opt/factcheck
sudo -u factcheck git fetch -q origin main
LOCAL=$(sudo -u factcheck git rev-parse HEAD)
REMOTE=$(sudo -u factcheck git rev-parse origin/main)
[ "$LOCAL" = "$REMOTE" ] && exit 0

RESULT=$(curl -fsS -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$REPO/commits/$REMOTE/check-runs?check_name=pytest" \
  | python3 -c 'import json, sys
runs = json.load(sys.stdin)["check_runs"]
print(runs[0]["conclusion"] or "pending" if runs else "missing")')

case "$RESULT" in
  success) echo "Deploying ${REMOTE:0:7} (tests passed)"; bash deploy/update.sh "$REMOTE" ;;
  pending|missing) echo "Waiting: tests for ${REMOTE:0:7} are $RESULT" ;;
  *) echo "Not deploying ${REMOTE:0:7}: tests $RESULT" ;;
esac
