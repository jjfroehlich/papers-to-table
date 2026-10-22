#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"
app_dir="$repo_root/app"

cd "$app_dir"
if ! python "$repo_root/scripts/managed_environment.py" python -c "import backend.app" >/dev/null 2>&1 || ! python "$repo_root/scripts/managed_environment.py" python -c "import respx" >/dev/null 2>&1; then
  cat >&2 <<'EOF'
Backend test dependencies are missing for this environment.
Install them from the repo root with:
  python scripts/papers_to_table.py install
Then rerun:
  bash scripts/test-main-backend.sh
EOF
  exit 2
fi
exec python "$repo_root/scripts/managed_environment.py" python -m pytest tests/backend -m "not e2e and not smoke" "$@"