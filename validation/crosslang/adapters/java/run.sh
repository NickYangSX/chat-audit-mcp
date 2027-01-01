#!/usr/bin/env bash
# Run the Java 21 implementation: stdin -> stdout (JSON only).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if command -v cygpath >/dev/null 2>&1; then
  DIR="$(cygpath -m "$DIR")"
fi

if [ ! -f "$DIR/Main.class" ] || [ "$DIR/Main.java" -nt "$DIR/Main.class" ]; then
  javac -encoding UTF-8 -d "$DIR" "$DIR/Main.java" >&2
fi

exec java -Dfile.encoding=UTF-8 -cp "$DIR" Main
