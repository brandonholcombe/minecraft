#!/usr/bin/env bash
# Rebuild k8s/sealed-secret.yaml (minecraft-secrets) from the local secret files.
# Values are never printed. Needs: ~/kodloki/.secrets/curseforge.env (CF_API_KEY)
# and ~/kodloki/.secrets/minecraft.env (RCON_PASSWORD; created here if missing).
set -euo pipefail
cd "$(dirname "$0")/.."
S=~/kodloki/.secrets
if [ ! -f "$S/minecraft.env" ]; then
  umask 077
  printf "RCON_PASSWORD='%s'\n" "$(openssl rand -hex 24)" > "$S/minecraft.env"
fi
set -a; . "$S/curseforge.env"; . "$S/minecraft.env"; set +a
kubectl --kubeconfig ~/.kube/linode-config create secret generic minecraft-secrets \
  --namespace minecraft --dry-run=client -o yaml \
  --from-literal=CF_API_KEY="$CF_API_KEY" --from-literal=RCON_PASSWORD="$RCON_PASSWORD" |
  kubeseal --kubeconfig ~/.kube/linode-config --format yaml > k8s/sealed-secret.yaml
echo "wrote k8s/sealed-secret.yaml"
