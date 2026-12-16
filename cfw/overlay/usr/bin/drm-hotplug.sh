#!/bin/sh
# Audio routing only. The stock RetroArch binary discovers its own display.
# Avoid DRM master probes and never re-enter the UI from an event handler.
# Preserve mixer levels restored by S49alsa across resets and cable changes.
set -e
if [ "$(cat /sys/class/drm/card0-HDMI-A-1/status 2>/dev/null)" = connected ]; then
    printf 'hdmi\n' > /tmp/alsa_device.cfg
    amixer cset name='Playback Path' 'OFF'
else
    printf 'internal\n' > /tmp/alsa_device.cfg
    amixer cset name='Playback Path' 'HP'
fi
