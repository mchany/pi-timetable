#!/bin/sh
set -eu

cd /opt/pi-timetable
output=$(xrandr --query | awk '$1 ~ /^DSI-/ && $2 == "connected" { print $1; exit }')
if [ -z "$output" ]; then
    echo "The DSI display is not connected." >&2
    exit 1
fi

case "$#:$*" in
    0:) ;;
    1:--demo) ;;
    *) echo "Usage: pi-timetable-session [--demo]" >&2; exit 2 ;;
esac

xrandr --output "$output" --auto --primary --pos 0x0 --rotate "${TIMETABLE_ROTATION:-left}"
xinput list --short | awk '
    /slave[[:space:]]+pointer/ && tolower($0) ~ /raspberrypi-ts|ft5x06|ft5406/ {
        for (i = 1; i <= NF; i++) {
            if ($i ~ /^id=[0-9]+$/) { sub(/^id=/, "", $i); print $i }
        }
    }
' | while IFS= read -r touch_id; do
    xinput map-to-output "$touch_id" "$output" || true
done
xset s off
xset s noblank
xset -dpms 2>/dev/null || true

exec /opt/pi-timetable/.venv/bin/python -m dashboard "$@"
