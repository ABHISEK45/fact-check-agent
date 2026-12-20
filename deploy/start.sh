#!/bin/bash
# Started by systemd. Reads the secrets from SSM Parameter Store (through the instance's IAM role)
# into this process's environment only, then starts Streamlit. No .env file with keys on disk.
set -euo pipefail
eval "$(/snap/bin/aws ssm get-parameters-by-path --path /factcheck --with-decryption --output json \
  | python3 -c 'import json, shlex, sys
for p in json.load(sys.stdin)["Parameters"]:
    print("export %s=%s" % (p["Name"].rsplit("/", 1)[1], shlex.quote(p["Value"])))')"
cd /opt/factcheck
exec venv/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8501 \
  --server.headless true --browser.gatherUsageStats false
