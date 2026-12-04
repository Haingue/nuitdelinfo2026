#!/usr/bin/env bash
set -euo pipefail

REPO="Haingue/nuitdelinfo2026"
WORKFLOW="leaderboard.yml"
INTERVAL=900 # 15 minutes en secondes

run_once() {
  echo "[$(date -u +'%Y-%m-%d %H:%M:%S UTC')] Déclenchement de ${WORKFLOW} sur ${REPO}..."
  if gh workflow run "$WORKFLOW" --repo "$REPO"; then
    echo "[$(date -u +'%Y-%m-%d %H:%M:%S UTC')] Run demandé avec succès."
  else
    echo "[$(date -u +'%Y-%m-%d %H:%M:%S UTC')] Échec du déclenchement (gh a retourné une erreur)." >&2
  fi
}

if [[ "${1:-}" == "--once" ]]; then
  run_once
  exit 0
fi

echo "Boucle de déclenchement toutes les ${INTERVAL}s — Ctrl+C pour arrêter."
trap 'echo "Arrêt demandé."; exit 0' INT TERM

while true; do
  run_once
  sleep "$INTERVAL"
done
