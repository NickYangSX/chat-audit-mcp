#!/usr/bin/env bash
# Build (if needed / always) and run the C adapter.
#   stdin  : raw task JSON (passed through unchanged to main.exe)
#   stdout : only the JSON result produced by main.exe
#   stderr : compiler output / build noise
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GCC="/f/WorkBuddy/toolchains/mingw/mingw64/bin/gcc.exe"

"$GCC" -std=c11 -O2 -Wall -Wextra -o "$DIR/main.exe" "$DIR/main.c" 1>&2
exec "$DIR/main.exe"
