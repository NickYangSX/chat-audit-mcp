#!/usr/bin/env bash
# Entry point for the C# (net10.0) conformance adapter.
# Reads one JSON task from stdin, writes exactly one JSON object to stdout (UTF-8, no BOM).
# Build output / dotnet CLI banners are always redirected away from stdout.
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Convert MSYS/Git-Bash paths to Windows-style paths for the dotnet host.
to_win() {
  if command -v cygpath >/dev/null 2>&1; then
    cygpath -m "$1"
  else
    printf '%s' "$1"
  fi
}

DIR_WIN="$(to_win "$SCRIPT_DIR")"
PROJ="$DIR_WIN/CsAdapter.csproj"
SRC="$DIR_WIN/Program.cs"
DLL="$DIR_WIN/bin/Release/net10.0/CsAdapter.dll"

export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_NOLOGO=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
export DOTNET_CLI_UI_LANGUAGE=en
export MSBUILDDISABLENODEREUSE=1

needs_build=0
if [ ! -f "$DLL" ]; then
  needs_build=1
elif [ "$PROJ" -nt "$DLL" ] || [ "$SRC" -nt "$DLL" ]; then
  needs_build=1
fi

if [ "$needs_build" -eq 1 ]; then
  LOG="$SCRIPT_DIR/obj/build.log"
  mkdir -p "$SCRIPT_DIR/obj"
  if ! dotnet build "$PROJ" -c Release -v quiet --nologo -nodeReuse:false -p:UseSharedCompilation=false >"$LOG" 2>&1; then
    cat "$LOG" >&2
    exit 1
  fi
fi

exec dotnet "$DLL"
