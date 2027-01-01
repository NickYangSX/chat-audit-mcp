#!/usr/bin/env bash
# Entry point for the Rust (std-only) evidence integrity adapter.
# stdin: one JSON task; stdout: exactly one JSON object.
set -u

export PATH="/f/WorkBuddy/toolchains/mingw/mingw64/bin:/f/WorkBuddy/toolchains/cargo/bin:$PATH"
export RUSTUP_HOME="F:/WorkBuddy/toolchains/rustup"
export CARGO_HOME="F:/WorkBuddy/toolchains/cargo"

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SELF_DIR" || exit 1

BIN="$SELF_DIR/target/release/evidence-adapter-rust.exe"
LOG="$SELF_DIR/build.log"

# Build output goes to a log file, never to stdout.
if ! cargo build --release --offline >"$LOG" 2>&1; then
  cat "$LOG" >&2
  exit 1
fi

if [ ! -x "$BIN" ]; then
  BIN="$SELF_DIR/target/release/evidence-adapter-rust"
fi

if [ ! -x "$BIN" ]; then
  echo "rust adapter binary not found after build" >&2
  exit 1
fi

exec "$BIN" "$@"
