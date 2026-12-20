# AWS deploy checklist (Free plan)

One EC2 server runs everything with Docker Compose: Postgres with pgvector, the Slack bot,
the sync worker and a local model in Ollama. Secrets live in SSM Parameter Store and logs go
to CloudWatch. Socket Mode connects out to Slack, so the server needs no public web address,
no load balancer and no open inbound port except SSH from your own IP.

Plan about an hour. Every account step here is yours.

## 1. Account and a spending alarm

- [ ] Create an AWS account at aws.amazon.com and pick the **Free plan** when it asks.
      AWS asks for a card to verify you. AWS says a Free plan account can't go past its
      free limits; it lasts 6 months or until the sign-up credits run out.
- [ ] Turn on MFA for the root user (top right menu, Security credentials).
- [ ] Billing and Cost Management, Budgets, Create budget, **Zero spend budget**, with your
      email. It emails you if anything starts to cost money.
- [ ] Pick one region and use it for every step, for example US East (N. Virginia), us-east-1.

## 2. Secrets in Parameter Store

Systems Manager, Parameter Store, Create parameter. Standard tier. Use **SecureString** for
tokens and keys, String for the rest.

| Name | Type | Value |
|---|---|---|
| /org-desk/SLACK_BOT_TOKEN | SecureString | your `xoxb-` token |
| /org-desk/SLACK_APP_TOKEN | SecureString | your `xapp-` token |
| /org-desk/LLM_PROVIDER | String | ollama |
| /org-desk/LLM_MODEL | String | qwen2.5:3b |
| /org-desk/EMBEDDINGS_PROVIDER | String | fastembed |
| /org-desk/ESCALATION_CHANNEL | String | people-ops |
| /org-desk/DOCUMENTS_SOURCE | String | drive (or local) |
| /org-desk-files/drive-service-account | SecureString | paste the whole Drive key file (only for drive) |

`deploy/aws/load-secrets.sh` turns these into `.env` and the key file on the server.

## 3. Permissions and logs

- [ ] CloudWatch, Log groups, Create log group named `/org-desk`. Set retention to 1 week so
      it stays well inside the free log allowance.
- [ ] IAM, Roles, Create role, AWS service, EC2. Skip the managed policies, create the role
      as `org-desk-ec2`, then add an inline policy by pasting `deploy/aws/iam-policy.json`.
      It can read only `/org-desk` parameters and write only to the `/org-desk` log group.

## 4. The server

EC2, Launch instance:

- [ ] Name `org-desk`, image **Amazon Linux 2023** (64-bit x86).
- [ ] Instance type **m7i-flex.large** (2 vCPUs, 8 GiB). It is on the Free plan's list, and
      the model needs the memory; the micro and small types are too small for it. It uses
      your credits for every hour it runs, so stop it when you're not demoing.
- [ ] A new key pair (download the `.pem` file).
- [ ] Network: a new security group that allows **SSH from My IP** and nothing else.
- [ ] Storage: 30 GiB gp3.
- [ ] Advanced details: IAM instance profile `org-desk-ec2`, and paste
      `deploy/aws/user-data.sh` into User data. It installs Docker, Compose and git.

## 5. Start Org Desk

```bash
ssh -i org-desk.pem ec2-user@YOUR_SERVER_IP
git clone https://github.com/YOUR-USERNAME/org-desk.git
cd org-desk
./deploy/aws/load-secrets.sh
```

From your laptop, copy your own customer config (it has your Slack IDs and Drive folder IDs,
which stay out of the public repo):

```bash
scp -i org-desk.pem config/customer.yaml ec2-user@YOUR_SERVER_IP:org-desk/config/customer.yaml
```

Back on the server:

```bash
export AWS_REGION=us-east-1
docker compose -f docker-compose.yml -f deploy/aws/docker-compose.aws.yml --profile ollama up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
docker compose run --rm worker orgdesk fetch      # only if DOCUMENTS_SOURCE=local
docker compose logs -f worker                      # wait for "Ingest: ..." then Ctrl+C
```

- [ ] Stop the bot on your laptop first. Two copies on one Slack app share the messages and
      each answers only some of them.
- [ ] DM Org Desk in Slack. CloudWatch, Log groups, `/org-desk` shows a stream per container.
- [ ] Answers are slower here than on your Mac, because this server has no GPU. Quote
      latency from your Mac runs and say which machine each number came from.

## 6. When you're done

- [ ] EC2, select the instance, Instance state, **Stop**. Start it again for a demo; the
      containers come back by themselves. The public IP changes after a stop.
- [ ] Record the demo video while it runs, so the video stays up after you stop the server.
