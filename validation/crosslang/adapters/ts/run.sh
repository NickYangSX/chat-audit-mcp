#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec node --experimental-strip-types --no-warnings "$SCRIPT_DIR/main.ts"
