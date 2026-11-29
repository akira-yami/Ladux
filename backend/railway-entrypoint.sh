#!/bin/sh
set -eu

# The platform mounts /data as root. Initialize the media directory before dropping privileges.
mkdir -p "$UPLOAD_ROOT"
chown ladux:ladux "$UPLOAD_ROOT"

seed_marker="$(dirname "$UPLOAD_ROOT")/.ladux-bundled-media-initialized"
if [ ! -e "$seed_marker" ]; then
    su-exec ladux:ladux cp -Rn /app/bundled-uploads/. "$UPLOAD_ROOT/"
    touch "$seed_marker"
fi

exec su-exec ladux:ladux "$@"
