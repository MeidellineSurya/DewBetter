#!/usr/bin/env bash
# Runs on the server, sent by deploy.sh: Docker Engine and its Compose plugin from Docker's own
# apt repository (docs.docker.com/engine/install/ubuntu), plus git and rsync. Safe to rerun.
set -euo pipefail

if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  echo "Docker is already installed: $(docker --version)"
  exit 0
fi

sudo apt-get update
sudo apt-get install -y ca-certificates curl git rsync
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

# shellcheck disable=SC1091  # /etc/os-release is on the server, not here
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
  docker-compose-plugin
sudo systemctl enable --now docker # starts at every boot, and brings the demo back with it
sudo usermod -aG docker "$USER"    # takes effect from the next SSH login
echo "Installed $(docker --version)"
