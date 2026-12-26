#!/bin/sh
# Start as root only long enough to hand the recordings folder to the app user,
# then drop root for good. Clips from older versions were written as root.
set -e

APP_UID="${APP_UID:-1000}"
APP_GID="${APP_GID:-1000}"

if [ "$(id -u)" != "0" ]; then
  exec "$@"
fi

VIDEOS="${VIDEO_PATH:-/videos}"
mkdir -p "$VIDEOS"
find "$VIDEOS" \( ! -user "$APP_UID" -o ! -group "$APP_GID" \) \
  -exec chown "$APP_UID:$APP_GID" {} + 2>/dev/null || true

exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --clear-groups "$@"
