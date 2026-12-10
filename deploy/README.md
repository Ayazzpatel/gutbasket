# Deploying the demo on AWS (EC2 + Docker + Caddy)

One EC2 instance runs two containers: `app` (React UI + FastAPI + pipeline) and
`caddy` (HTTPS with an automatic Let's Encrypt certificate). Reviewers get a URL and
the token. No AWS keys are stored on the box: the instance role calls Bedrock.

## 1. IAM role for the instance

Create a role for EC2 with this policy and attach it to the instance:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
    "Resource": [
      "arn:aws:bedrock:*::foundation-model/*",
      "arn:aws:bedrock:*:*:inference-profile/*"
    ]
  }]
}
```

The Converse API needs `bedrock:InvokeModel`. Kimi K3 is called through the
`us.` inference profile, which routes to several US regions, hence the `*` region.

## 2. Instance

- **Region:** us-east-1 (same as Bedrock, so measured latency isn't inflated).
- **Type:** t3.medium (2 vCPU, 4 GB, about $0.04/hour). Measured: the app container
  uses about 0.9 GB while answering; the 2.3 GB model file also sits in the page
  cache. If answers get slow, move to t3.large (8 GB, about $0.08/hour).
  **Stop the instance when the review window is over.**
- **Disk:** 30 GB gp3 (the image is about 6 GB: PyTorch + model).
- **Security group:** inbound 80 and 443 from anywhere (Caddy needs 80 for the
  certificate), 22 from your IP only.
- **AMI:** Amazon Linux 2023. Then:

```bash
sudo dnf install -y docker git
sudo systemctl enable --now docker
sudo usermod -aG docker ec2-user && newgrp docker
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -sSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
```

## 3. Configure and start

```bash
git clone <repo-url> brewbuddy && cd brewbuddy
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # -> DEMO_TOKEN
nano .env
```

In `.env` set:

- `AWS_REGION=us-east-1`, all other AWS fields **empty** (the instance role is used)
- `DEMO_TOKEN=<the generated token>`
- `DOMAIN=<public IP with dashes>.sslip.io`, e.g. `3-91-20-7.sslip.io`
  (sslip.io resolves to that IP, so no domain purchase is needed; use your own
  domain instead if you have one). Give the instance an Elastic IP first, or the
  address changes on every stop/start.

```bash
docker compose up -d --build      # first build ~10 min (PyTorch + 2.3 GB model)
docker compose logs -f app        # wait for "Application startup complete"
```

Open `https://<DOMAIN>` and sign in with the token.

## Limits and costs

| Guard | Default | Env var |
|---|---|---|
| Prompts per minute (global) | 5 | `PROMPTS_PER_MIN` |
| Daily model spend (IST day) | ₹50 | `DAILY_BUDGET_INR` |
| Prompt length | 500 characters | `MAX_PROMPT_CHARS` |
| Wrong tokens per IP per minute | 10 | (code) |

Each prompt reserves its worst-case cost (₹7.2: both versions at their max output
tokens) before any model call, so the daily limit holds even under parallel
requests. A typical prompt costs about ₹0.6 (₹0.53 baseline + ₹0.09 optimised), so
₹50 covers roughly 80 prompts a day. Spend is kept in a Docker volume and survives
restarts.

Also set an **AWS Budget alert** on the account: the app limit protects against
abuse of the demo, not against a leaked AWS credential.

## Update / stop

```bash
git pull && docker compose up -d --build   # redeploy
docker compose down                        # stop (spend volume is kept)
```
