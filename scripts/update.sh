#!/usr/bin/env bash
# Pull latest fast-forward commits and rebuild changed Python/frontend dependencies.
# Can be invoked directly over SSH (`./scripts/update.sh`) or via Studio.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

BEFORE_SHA="$(git rev-parse HEAD)"
git pull --ff-only
AFTER_SHA="$(git rev-parse HEAD)"

if [ "$BEFORE_SHA" = "$AFTER_SHA" ]; then
  echo "Already up to date at $(git rev-parse --short HEAD)."
  exit 0
fi

CHANGED_FILES="$(git diff --name-only "$BEFORE_SHA..$AFTER_SHA")"
echo "Updated $(git rev-parse --short "$BEFORE_SHA") -> $(git rev-parse --short "$AFTER_SHA")"

if printf '%s\n' "$CHANGED_FILES" | grep -Eq '(^requirements\.txt$|^pyproject\.toml$|/requirements\.txt$)'; then
  PY_BIN="python3"
  if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    PY_BIN="$REPO_ROOT/.venv/bin/python"
  elif [ -x "$REPO_ROOT/venv/bin/python" ]; then
    PY_BIN="$REPO_ROOT/venv/bin/python"
  fi
  echo "Installing updated Python requirements..."
  PIP_DISABLE_PIP_VERSION_CHECK=1 "$PY_BIN" -m pip install -r "$REPO_ROOT/requirements.txt"
fi

if printf '%s\n' "$CHANGED_FILES" | grep -Eq '^web/client/'; then
  if command -v npm >/dev/null 2>&1 && { [ -d "$REPO_ROOT/web/client/node_modules" ] || [ -d "$REPO_ROOT/web/client/dist" ]; }; then
    cd "$REPO_ROOT/web/client"
    if printf '%s\n' "$CHANGED_FILES" | grep -Eq '^web/client/package(-lock)?\.json$' || [ ! -d node_modules ]; then
      echo "Installing updated frontend dependencies..."
      if [ -f package-lock.json ]; then
        npm ci
      else
        npm install
      fi
    fi
    echo "Building React frontend..."
    npm run build
  else
    echo "Skipping frontend build (npm or client install not present)."
  fi
fi

echo "Update complete."
