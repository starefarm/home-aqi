#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS_DIR="$HOME/Library/LaunchAgents"
LOG_DIR="$HOME/Library/Logs/home-aqi"
UID_NUM="$(id -u)"

MOSQUITTO_BIN="$(command -v mosquitto || echo /opt/homebrew/sbin/mosquitto)"
SERVER_BIN="$REPO_DIR/server/.venv/bin/aqi-server"
MENUBAR_BIN="$REPO_DIR/menubar/HomeAQI.app/Contents/MacOS/HomeAQI"

mkdir -p "$AGENTS_DIR" "$LOG_DIR"

# 1. Mosquitto MQTT Broker
cat > "$AGENTS_DIR/com.starefarm.home-aqi.mosquitto.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.starefarm.home-aqi.mosquitto</string>
  <key>ProgramArguments</key>
  <array>
    <string>$MOSQUITTO_BIN</string>
    <string>-c</string>
    <string>$REPO_DIR/mosquitto/mosquitto.conf</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>5</integer>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/mosquitto.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/mosquitto.log</string>
</dict>
</plist>
EOF

# 2. AQI Local Server & Dashboard
cat > "$AGENTS_DIR/com.starefarm.home-aqi.server.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.starefarm.home-aqi.server</string>
  <key>WorkingDirectory</key>
  <string>$REPO_DIR/server</string>
  <key>ProgramArguments</key>
  <array>
    <string>$SERVER_BIN</string>
    <string>--config</string>
    <string>$REPO_DIR/server/config.yaml</string>
    <string>serve</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>5</integer>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/server.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/server.log</string>
</dict>
</plist>
EOF

# 3. macOS Menu Bar App (RunAtLoad only, so clicking Quit actually quits)
if [ -x "$MENUBAR_BIN" ]; then
cat > "$AGENTS_DIR/com.starefarm.home-aqi.menubar.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.starefarm.home-aqi.menubar</string>
  <key>ProgramArguments</key>
  <array>
    <string>$MENUBAR_BIN</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <false/>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/menubar.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/menubar.log</string>
</dict>
</plist>
EOF
fi

for label in com.starefarm.home-aqi.mosquitto com.starefarm.home-aqi.server com.starefarm.home-aqi.menubar; do
  plist="$AGENTS_DIR/$label.plist"
  if [ -f "$plist" ]; then
    launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
    for _ in $(seq 1 20); do
      launchctl print "gui/$UID_NUM/$label" >/dev/null 2>&1 || break
      sleep 0.2
    done
    launchctl bootstrap "gui/$UID_NUM" "$plist"
  fi
done

echo "Installed & started macOS LaunchAgents. Logs: $LOG_DIR"
