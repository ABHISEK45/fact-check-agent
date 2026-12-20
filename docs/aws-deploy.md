# Deploy on AWS EC2

A second home for the app next to Streamlit Cloud. Both read the same Neon database.

```text
Browser ──HTTPS──► Elastic IP ──► Security group (80, 443 only)
                                   └► EC2 t3.micro, Ubuntu 24.04
                                       Nginx (TLS from Let's Encrypt, WebSocket proxy)
                                         └► Streamlit on 127.0.0.1:8501 (systemd service, own user)
                                              ├─ secrets: SSM Parameter Store, read through the instance's IAM role
                                              └─ logs and memory/disk metrics: CloudWatch agent
```

| Piece | Why |
| --- | --- |
| IAM role on the instance | The app gets short-lived credentials from the role. No access keys on the server. |
| SSM Parameter Store (SecureString) | The 3 secrets are encrypted with KMS and read at start-up into the process only. No `.env` file. |
| Security group | Only ports 80 and 443 are open. No port 22: shell access is through Session Manager. |
| IMDSv2 required | Blocks the old metadata-service attack path (SSRF). |
| Elastic IP | The address stays the same when the instance is stopped and started. |
| systemd | Starts the app on boot and restarts it if it crashes. |
| Nginx | Reverse proxy, TLS, upload size limit, WebSocket headers that Streamlit needs. |
| CloudWatch | App, deploy and Nginx logs (kept 7 days), memory and disk metrics, a CPU alarm. |

## Files

| File | What it does |
| --- | --- |
| `deploy/aws-create.sh` | Run once in CloudShell: role, security group, instance, Elastic IP, CPU alarm |
| `deploy/setup.sh` | Runs on the instance's first boot: swap, packages, venv, service, Nginx, CloudWatch agent |
| `deploy/start.sh` | Reads `/factcheck/*` from Parameter Store, then starts Streamlit |
| `deploy/factcheck.service` | systemd unit |
| `deploy/nginx.conf` | Nginx site |
| `deploy/cloudwatch-agent.json` | Which logs and metrics the agent sends |
| `deploy/https.sh` | Let's Encrypt certificate for `<ip>.sslip.io` or your own domain |
| `deploy/update.sh` | Move to the latest `main` (or a given commit) and restart |
| `deploy/autodeploy.sh` + `factcheck-autodeploy.{service,timer}` | Every 5 minutes, deploy a new `main` commit once its tests passed |

## Steps

1. **Sign in** to the AWS console, region **Asia Pacific (Mumbai) ap-south-1**.
2. **Create the resources.** Open CloudShell (bottom left of the console) and run:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/ABHISEK45/fact-check-agent/main/deploy/aws-create.sh | bash
   ```
   It prints the instance id and the Elastic IP. The instance installs itself in about 5 minutes.
   New accounts may not get CloudShell for up to two days ("account verification in progress"). Then do the same in
   the console: IAM role `factcheck-ec2-role` (EC2 trust, the two managed policies and the inline policy from the script),
   Launch instance (Ubuntu 24.04, t3.micro, no key pair, security group with HTTP and HTTPS only, the role as IAM
   instance profile, metadata V2 only, credit specification Standard, the user data from the script), then allocate
   an Elastic IP, associate it, and create the CPU alarm from the instance's Manage CloudWatch alarms page.
3. **Add the secrets yourself.** Systems Manager → Parameter Store → Create parameter, three times:
   `/factcheck/GEMINI_API_KEY`, `/factcheck/TAVILY_API_KEY`, `/factcheck/DATABASE_URL`.
   Tier Standard, type **SecureString**, KMS key `alias/aws/ssm`, and paste the value. Never put them in a file.
4. **Restart the app** so it reads them: EC2 → the instance → Connect → **Session Manager** → Connect, then
   ```bash
   sudo systemctl restart factcheck && sleep 5 && curl -s localhost:8501/_stcore/health
   ```
   `ok` means it is up. Open `http://<Elastic IP>`.
5. **HTTPS**, in the same Session Manager shell:
   ```bash
   sudo bash /opt/factcheck/deploy/https.sh            # uses <ip-with-dashes>.sslip.io
   sudo bash /opt/factcheck/deploy/https.sh my.domain  # or your own domain pointing at the Elastic IP
   ```
   Certbot also installs a timer that renews the certificate.
6. **Logs:** CloudWatch → Log groups → `/factcheck/app`. **Alarm:** CloudWatch → Alarms → `factcheck-high-cpu`.

## Updating (automatic)

Deploys are pull-based. GitHub Actions runs the tests (`.github/workflows/tests.yml`) on every push. On the server,
`factcheck-autodeploy.timer` runs `deploy/autodeploy.sh` every 5 minutes: when `main` has a new commit whose
`pytest` check passed, it fast-forwards to exactly that commit and restarts the app. A commit with failing tests
is never deployed. GitHub holds no AWS credentials at all; the server only reads the public repo and the public
checks API. The deploy log is in CloudWatch under `/factcheck/deploy`.

Deploy by hand (Session Manager shell): `sudo bash /opt/factcheck/deploy/update.sh`.

Why not a GitHub Action that pushes to AWS through OIDC? That needs an IAM OIDC identity provider, which accounts on
the AWS Free plan (new AWS experience) can only create after upgrading and activating advanced features. If the
account is ever upgraded: add the provider `token.actions.githubusercontent.com` (audience `sts.amazonaws.com`), a role
whose trust policy allows `repo:ABHISEK45/fact-check-agent:ref:refs/heads/main`, with `ssm:SendCommand` on
`AWS-RunShellScript` and the instance, and a workflow step using `aws-actions/configure-aws-credentials` with
`id-token: write` that sends `bash /opt/factcheck/deploy/update.sh`.

## Debugging

```bash
sudo tail -n 50 /var/log/factcheck-setup.log   # first-boot setup
sudo tail -n 50 /var/log/factcheck/app.log     # the app
sudo tail -n 20 /var/log/factcheck/deploy.log  # automatic deploys
systemctl status factcheck nginx
```

## Cost and clean-up

On the AWS Free plan these use credits: the t3.micro instance, its public IPv4 address (about $0.005 an hour,
also while the Elastic IP is attached to a stopped instance), the 8 GB disk and a little CloudWatch Logs data.
Parameter Store standard parameters, the `aws/ssm` KMS key and one alarm are free.
Stop the instance when you don't need it. To remove everything: terminate the instance, release the Elastic IP,
delete the security group `factcheck-web`, the role `factcheck-ec2-role`, the instance profile, the alarm,
the `/factcheck/*` parameters and the `/factcheck/*` log groups.
