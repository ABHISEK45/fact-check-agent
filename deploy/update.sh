#!/bin/bash
# Pulls the latest main and restarts the app. Run as root on the instance (by hand or through SSM).
set -euo pipefail
cd /opt/factcheck
sudo -u factcheck git pull --ff-only
sudo -u factcheck venv/bin/pip install --quiet -r requirements.txt
systemctl restart factcheck
