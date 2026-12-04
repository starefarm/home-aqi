#!/usr/bin/env bash
set -euo pipefail

AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_NUM="$(id -u)"

for label in com.starefarm.home-aqi.menubar com.starefarm.home-aqi.server com.starefarm.home-aqi.mosquitto; do
  launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
  rm -f "$AGENTS_DIR/$label.plist"
done

echo "Stopped and removed HomeAQI macOS LaunchAgents."
