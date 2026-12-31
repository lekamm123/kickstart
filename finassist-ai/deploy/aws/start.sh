#!/bin/bash
# Runs on the AWS server at every start: reads the settings from Parameter Store, starts the app.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
: "${SITE:?}" "${AWS_REGION:?}"
ENV_FILE=/run/finassist.env # in memory, not on the disk

{
  echo "APP_MODE=live"
  echo "LLM_PROVIDER=openai"
  echo "EMBEDDING_PROVIDER=sentence-transformers"
  echo "SITE=$SITE"
  echo "SESSION_TOKEN=$(openssl rand -hex 32)"
  # Single quotes stop Compose from reading the $ signs in the password hash.
  aws ssm get-parameters-by-path --region "$AWS_REGION" --path /finassist/app --with-decryption \
    --output json | jq -r --arg q "'" '.Parameters[] | (.Name | split("/") | last) + "=" + $q + .Value + $q'
} >"$ENV_FILE"

if ! grep -q '^LOGIN_HASH=' "$ENV_FILE"; then
  echo "The settings are missing. Run: manage.py settings" >&2
  exit 1
fi
docker compose --env-file "$ENV_FILE" --project-directory . \
  -f docker-compose.yml -f deploy/aws/compose.yaml up --build -d --wait --wait-timeout 1200
docker image prune -f >/dev/null
