#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export PATH="/f/WorkBuddy/toolchains/mingw/mingw64/bin:$PATH"
export TMPDIR="$PWD"
/f/WorkBuddy/toolchains/mingw/mingw64/bin/g++.exe -std=c++17 -O2 -Wall -o main.exe main.cpp </dev/null >&2
exec ./main.exe
