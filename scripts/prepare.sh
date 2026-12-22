#!/usr/bin/env bash
# WSL side: build the frontend, export the backend's pinned requirements, copy the sources to a
# Windows folder (cargo and pip run poorly on \\\\wsl$ paths), then run the Windows build there.
#   scripts/prepare.sh [F:\data\agribank-branch as /mnt/f/data/agribank-branch]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WIN="${1:-/mnt/f/data/agribank-branch}"
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"

(cd "$ROOT/frontend" && npx next build >/dev/null)
for d in backend docling-addon; do
  (cd "$ROOT/$d" && uv export --no-dev --no-hashes --no-emit-project --format requirements-txt \
    | grep -v "^-e" > requirements.txt)
done

mkdir -p "$WIN"
rsync -a --delete \
  --exclude .git --exclude .venv --exclude node_modules --exclude __pycache__ \
  --exclude target --exclude /runtime --exclude /runtime-docling --exclude /dist \
  --exclude .cache --exclude gen \
  --exclude 'frontend/.next' --exclude 'backend/data' \
  "$ROOT/" "$WIN/"
echo "Synced to $WIN. Next (Windows): powershell -File scripts\\build.ps1 [-Target app|docling|all]"
