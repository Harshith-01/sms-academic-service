#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/academic-service}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
DEPLOY_BRANCH="${DEPLOY_BRANCH:-main}"

cd "$PROJECT_DIR"

export IMAGE_TAG

git fetch --all --prune
git checkout "$DEPLOY_BRANCH"
git pull --rebase origin "$DEPLOY_BRANCH"

docker compose -f "$COMPOSE_FILE" pull || true
docker compose -f "$COMPOSE_FILE" up -d --remove-orphans

docker image prune -f

echo "academic-service deployed"
