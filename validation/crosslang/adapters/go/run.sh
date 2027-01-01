#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export PATH="/f/WorkBuddy/toolchains/go/bin:$PATH"
export GOTOOLCHAIN=local GOFLAGS=-mod=mod GOPROXY=off GOSUMDB=off GOWORK=off
export GOCACHE=F:/WorkBuddy/toolchains/go-build-cache
export GOTMPDIR=F:/WorkBuddy/toolchains/go-tmp
mkdir -p "$GOCACHE" "$GOTMPDIR"
go build -o main.exe . </dev/null >&2
exec ./main.exe
