#!/usr/bin/env bash
# Write .env from SSM Parameter Store, so no secret is ever stored in the repo or the image.
# Every parameter under /org-desk/ becomes one line: /org-desk/SLACK_BOT_TOKEN -> SLACK_BOT_TOKEN=...
# Run on the server from the repo folder: ./deploy/aws/load-secrets.sh
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"
umask 077
aws ssm get-parameters-by-path --region "$REGION" --path /org-desk/ --with-decryption \
  --query 'Parameters[*].[Name,Value]' --output text \
  | while IFS=$'\t' read -r name value; do printf '%s=%s\n' "${name##*/}" "$value"; done > .env
echo "Wrote $(wc -l < .env) settings to .env"

# Optional: the Google Drive key, stored as the SecureString parameter /org-desk-files/drive-service-account.
if aws ssm get-parameter --region "$REGION" --name /org-desk-files/drive-service-account >/dev/null 2>&1; then
  mkdir -p secrets
  aws ssm get-parameter --region "$REGION" --name /org-desk-files/drive-service-account --with-decryption \
    --query Parameter.Value --output text > secrets/drive-service-account.json
  echo "Wrote secrets/drive-service-account.json"
fi
