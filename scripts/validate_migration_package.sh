#!/bin/sh

# Validate the portable, non-secret structure of ssh-device-migration.zip.
# This script never prints archive contents and never opens an SSH connection.

set -eu

usage() {
    echo "usage: $0 path/to/ssh-device-migration.zip" >&2
    exit 2
}

[ "$#" -eq 1 ] || usage

archive=$1
case "$archive" in
    /*) ;;
    *) archive="$(pwd)/$archive" ;;
esac

[ -f "$archive" ] || {
    echo "archive not found: $archive" >&2
    exit 1
}

command -v unzip >/dev/null 2>&1 || {
    echo "unzip is required" >&2
    exit 1
}
command -v ssh >/dev/null 2>&1 || {
    echo "ssh is required for config validation" >&2
    exit 1
}
command -v zipinfo >/dev/null 2>&1 || {
    echo "zipinfo is required for archive entry validation" >&2
    exit 1
}

unzip -tq "$archive" >/dev/null || {
    echo "invalid ZIP archive" >&2
    exit 1
}

tmp_root=$(mktemp -d "${TMPDIR:-/tmp}/ssh-device-migration-validate.XXXXXX")
cleanup() {
    rm -rf "$tmp_root"
}
trap cleanup EXIT HUP INT TERM

extract_root="$tmp_root/extracted"
mkdir -p "$extract_root"
unzip -q "$archive" -d "$extract_root"

package_root="$extract_root/ssh-device-migration"
[ -d "$package_root" ] || {
    echo "archive must contain a top-level ssh-device-migration/ directory" >&2
    exit 1
}

if zipinfo -l "$archive" | awk 'NR > 1 && $1 ~ /^l/ { found = 1 } END { exit found ? 0 : 1 }'; then
    echo "symbolic links are not allowed in migration packages" >&2
    exit 1
fi

entries=$(unzip -Z1 "$archive" 2>/dev/null || zipinfo -1 "$archive")
printf '%s\n' "$entries" | awk '
    NF == 0 { next }
    $0 !~ /^ssh-device-migration\// { bad = 1; next }
    $0 ~ /\\/ { bad = 1; next }
    $0 ~ /^\// { bad = 1; next }
    {
        count = split($0, parts, "/")
        for (i = 1; i <= count; i++) {
            if (parts[i] == "..") { bad = 1 }
        }
    }
    END {
        if (bad) {
            print "unsafe archive path" > "/dev/stderr"
            exit 1
        }
    }
'

[ -f "$package_root/manifest.json" ] || {
    echo "missing manifest.json" >&2
    exit 1
}
[ -f "$package_root/client/config" ] || {
    echo "missing client/config" >&2
    exit 1
}

grep -q '"format"[[:space:]]*:[[:space:]]*"ssh-device-migration/v1"' "$package_root/manifest.json" || {
    echo "manifest format must be ssh-device-migration/v1" >&2
    exit 1
}

# Recreate the destination layout so relative Include and ~/.ssh paths are
# checked without consulting the user's real SSH directory.
isolated_home="$tmp_root/home"
isolated_ssh="$isolated_home/.ssh"
mkdir -p "$isolated_ssh"
cp -R "$package_root/client/." "$isolated_ssh/"

HOME="$isolated_home" ssh -G -F "$isolated_ssh/config" __ssh_device_migration_validation_probe__ >/dev/null 2>&1 || {
    echo "client/config cannot be evaluated by ssh -G" >&2
    exit 1
}

echo "migration package structure and client config: OK"
