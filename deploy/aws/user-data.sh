#!/bin/bash
# Paste into "User data" when you launch the EC2 instance (Amazon Linux 2023, x86_64).
# Installs Docker, the Compose plugin and git, and lets ec2-user run Docker.
set -euxo pipefail
dnf install -y docker git
systemctl enable --now docker
usermod -aG docker ec2-user
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
