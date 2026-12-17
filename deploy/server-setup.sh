#!/usr/bin/env bash
# Set up CodeGraph on a fresh Ubuntu server (Oracle Cloud Always Free ARM VM).
#   ssh ubuntu@<ip> 'bash -s' < deploy/server-setup.sh
# Installs Docker from Ubuntu's own packages, opens ports 80 and 443, clones the project,
# writes .env (a new random Neo4j password; no GitHub tokens: the server only answers
# questions), and starts everything with docker compose. Safe to run again.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Adityarific/codegraph.git}"
DIR="$HOME/codegraph"
IP="$(curl -fsS https://api.ipify.org)"
HOST="${IP//./-}.sslip.io"

sudo apt-get update -q
sudo apt-get install -y -q docker.io docker-compose-v2 git iptables-persistent
sudo usermod -aG docker "$USER"

# Oracle's Ubuntu images reject everything but SSH in iptables: allow 80 and 443.
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 5 -p tcp --dport "$port" -j ACCEPT
done
sudo netfilter-persistent save

if [ -d "$DIR/.git" ]; then git -C "$DIR" pull --ff-only; else git clone "$REPO_URL" "$DIR"; fi
cd "$DIR"

if [ ! -f .env ]; then
  cp .env.example .env
  password="$(openssl rand -hex 16)"
  sed -i "s/^NEO4J_PASSWORD=.*/NEO4J_PASSWORD=$password/" .env
  sed -i "s/^COMPOSE_PROFILES=.*/COMPOSE_PROFILES=ollama,public/" .env
  echo "PUBLIC_HOST=$HOST" >> .env
  chmod 600 .env
fi

sudo docker compose up -d --build
echo "Starting. First run pulls the models (~5 GB) and loads the graph: watch with"
echo "  sudo docker compose -f $DIR/docker-compose.yml logs -f setup"
echo "Then open https://$HOST"
