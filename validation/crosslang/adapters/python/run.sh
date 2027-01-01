#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$DIR/../../../.." && pwd)"
if [ -d "$REPO/packages/evidence-mcp/src/evidence_mcp" ]; then
  ORACLE="$(cygpath -w "$REPO/packages/evidence-mcp/src")"
else
  ORACLE="$(cygpath -w "$DIR/../../oracle")"
fi
export PYTHONPATH="$ORACLE${PYTHONPATH:+;$PYTHONPATH}"
exec python -B "$DIR/main.py"
