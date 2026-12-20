#!/bin/bash
# First-boot setup on Ubuntu 24.04, run as root by the EC2 user data. Safe to run again.
set -euxo pipefail
APP=/opt/factcheck

# 1 GB swap: a t3.micro has only 1 GB of memory
if [ ! -f /swapfile ]; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv nginx certbot python3-certbot-nginx
snap install aws-cli --classic || true

# The app runs as its own user, never as root. Its home is under /home because the snap aws CLI needs that.
id factcheck >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin factcheck
mkdir -p /home/factcheck && usermod -d /home/factcheck factcheck && chown factcheck:factcheck /home/factcheck
python3 -m venv $APP/venv
$APP/venv/bin/pip install --quiet -r $APP/requirements.txt
mkdir -p /var/log/factcheck
chown -R factcheck:factcheck $APP /var/log/factcheck
chmod 755 $APP/deploy/start.sh

cp $APP/deploy/factcheck.service $APP/deploy/factcheck-autodeploy.service $APP/deploy/factcheck-autodeploy.timer /etc/systemd/system/
# Keep an existing site file: after https.sh it holds the certificate settings
[ -f /etc/nginx/sites-available/factcheck ] || cp $APP/deploy/nginx.conf /etc/nginx/sites-available/factcheck
ln -sf /etc/nginx/sites-available/factcheck /etc/nginx/sites-enabled/factcheck
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl daemon-reload
systemctl enable --now factcheck factcheck-autodeploy.timer
systemctl reload nginx

# CloudWatch agent: ships the app and Nginx logs to CloudWatch Logs
if [ ! -x /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl ]; then
  curl -fsSL -o /tmp/cwagent.deb https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
  dpkg -i /tmp/cwagent.deb
fi
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
  -c file:$APP/deploy/cloudwatch-agent.json
