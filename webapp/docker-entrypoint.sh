#!/bin/sh
# Start as root only long enough to hand the writable volumes to the app user,
# then drop root for good. Earlier versions ran as root and created every file
# as root, so without this step an update could not save anything.
set -e

APP_UID="${APP_UID:-1000}"
APP_GID="${APP_GID:-1000}"

if [ "$(id -u)" != "0" ]; then
  exec "$@"          # already unprivileged (e.g. `user:` set in compose)
fi

own() {
  # Only entries not already ours: a large recordings folder is walked once,
  # not rewritten on every start.
  find "$@" \( ! -user "$APP_UID" -o ! -group "$APP_GID" \) \
    -exec chown "$APP_UID:$APP_GID" {} + 2>/dev/null || true
}

SETTINGS_DIR="$(dirname "${SETTINGS_FILE:-/app/data/settings.json}")"
RING_DIR="$(dirname "${RING_MQTT_CONFIG:-/ring-mqtt-data/config.json}")"
GO2RTC_FILE="${GO2RTC_CONFIG:-/config/go2rtc.yaml}"

mkdir -p "$SETTINGS_DIR"
own "$SETTINGS_DIR"
[ -d "${VIDEO_PATH:-/videos}" ] && own "${VIDEO_PATH:-/videos}"

# ring-mqtt's folder: the app replaces ring-state.json atomically, which needs
# the directory only. The files in it stay ring-mqtt's.
[ -d "$RING_DIR" ] && chown "$APP_UID:$APP_GID" "$RING_DIR"

# config/ is part of the git checkout: hand over go2rtc.yaml, not the folder.
# An empty file is filled with the default config by the app on start.
if [ -d "$(dirname "$GO2RTC_FILE")" ]; then
  [ -e "$GO2RTC_FILE" ] || : > "$GO2RTC_FILE"
  chown "$APP_UID:$APP_GID" "$GO2RTC_FILE"
fi

# Optional Docker socket (docker-compose.override.yml): join its group so
# container restarts keep working without root.
if [ -S /var/run/docker.sock ]; then
  exec setpriv --reuid="$APP_UID" --regid="$APP_GID" \
    --groups="$(stat -c %g /var/run/docker.sock)" "$@"
fi
exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --clear-groups "$@"
