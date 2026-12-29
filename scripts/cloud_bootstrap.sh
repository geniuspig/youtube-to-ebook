#!/usr/bin/env bash
set -euo pipefail

# One-command cloud bootstrap for Antigravity Remote (Linux) hosts.
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

echo "==> [1/4] Installing Python dependencies..."
python3 -m pip install -r requirements.txt

echo "==> [2/4] Checking .env configuration..."
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example."
  echo "Please edit $REPO_DIR/.env and fill in:"
  echo "  - YOUTUBE_API_KEY"
  echo "  - SUPADATA_API_KEY"
  echo "  - TRANSCRIPT_PROVIDER=supadata  (strongly recommended on cloud IPs)"
else
  echo ".env already exists (keeping current values)."
fi

echo "==> [3/4] Checking pipeline status..."
python3 main.py status

echo "==> [4/4] Generating Antigravity weekly automation config (DISABLED by default)..."
python3 scripts/setup_automation.py --gdrive-verified

cat <<'EOF'

Done! Next steps on this cloud host:
1. Ensure .env contains YOUTUBE_API_KEY, SUPADATA_API_KEY, and TRANSCRIPT_PROVIDER=supadata.
2. Enable "YouTube to Ebook Weekly" in Antigravity Automations (runs Sundays 16:00 Asia/Shanghai).
3. Optional: trigger one manual run in Antigravity to catch up on the past 7 days immediately.
EOF
