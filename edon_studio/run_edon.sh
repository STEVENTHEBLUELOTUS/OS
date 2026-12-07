#!/usr/bin/env bash
# Short-command wrapper: ./run_edon.sh <test|audit|convert|package> [options]
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/edon_studio_runner.py" "$@"
