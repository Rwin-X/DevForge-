#!/usr/bin/env sh
# Start CipherBox on Linux or macOS. The first run installs the dependencies.
cd "$(dirname "$0")" || exit 1

if command -v python3 >/dev/null 2>&1; then
    exec python3 run.py "$@"
fi

echo "Python 3.10 or newer was not found. Install python3 and try again." >&2
exit 1
