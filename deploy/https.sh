#!/bin/bash
# Adds a free Let's Encrypt HTTPS certificate. Run as root on the instance, after the app works on http.
# Without a domain, it uses <ip-with-dashes>.sslip.io, a free name that points at your IP.
set -euo pipefail
TOKEN=$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
IP=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
DOMAIN=${1:-${IP//./-}.sslip.io}
sed -i "s/server_name .*;/server_name $DOMAIN;/" /etc/nginx/sites-available/factcheck
nginx -t && systemctl reload nginx
certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect
echo "HTTPS is on: https://$DOMAIN"
