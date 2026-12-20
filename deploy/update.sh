#!/bin/bash
# Moves to the latest main (or the commit given) and restarts the app. Run as root on the instance.
set -euo pipefail
cd /opt/factcheck
sudo -u factcheck git fetch -q origin main
sudo -u factcheck git merge -q --ff-only "${1:-origin/main}"
sudo -u factcheck venv/bin/pip install --quiet -r requirements.txt
systemctl restart factcheck
