#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"
frontend_dir="$repo_root/app/frontend"

cd "$frontend_dir"
exec python "$repo_root/scripts/managed_environment.py" npm test -- --run "$@"