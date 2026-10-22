#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"
optimizer_dir="$repo_root/tools/optimizer"

cd "$optimizer_dir"
export MPLBACKEND="${MPLBACKEND:-Agg}"
exec python "$repo_root/scripts/managed_environment.py" python -m pytest "$@"