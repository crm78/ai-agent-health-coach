#!/usr/bin/env sh
set -eu

# 云效流水线/远程执行脚本示例：
# 1) 将代码同步到 ECS（git clone 或 rsync）
# 2) 确保 ECS 目录下已手动创建 .env（参考 .env.example）
# 3) 在该目录执行本脚本
#
# 依赖：
# - Docker Engine
# - Docker Compose v2（docker compose）
#
# 用法：
#   sh scripts/deploy-ecs.sh /opt/my-ai-agent

APP_DIR="${1:-/opt/my-ai-agent}"

cd "$APP_DIR"

mkdir -p SQLite chroma_db data

docker compose -f docker-compose.prod.yml build
docker compose -f docker-compose.prod.yml up -d --remove-orphans

docker compose -f docker-compose.prod.yml ps
