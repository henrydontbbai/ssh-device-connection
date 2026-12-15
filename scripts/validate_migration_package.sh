#!/bin/sh
# Compatibility entry point. Validate in memory, without extracting untrusted files.
set -eu
[ "$#" -eq 1 ] || { echo 'usage: validate_migration_package.sh package.zip' >&2; exit 2; }
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if command -v python3 >/dev/null 2>&1; then
    exec python3 -B "$base/ssh_devices.py" validate -- "$1"
fi
exec python -B "$base/ssh_devices.py" validate -- "$1"
