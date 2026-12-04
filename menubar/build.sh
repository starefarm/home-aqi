#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$DIR/HomeAQI.app"
BIN="$APP/Contents/MacOS/HomeAQI"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"

swiftc -O -module-cache-path /tmp/swift-module-cache -framework AppKit -framework Foundation \
  "$DIR/HomeAQIMenuBar.swift" -o "$BIN"

cat > "$APP/Contents/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>HomeAQI</string>
  <key>CFBundleIdentifier</key>
  <string>com.starefarm.home-aqi-menubar</string>
  <key>CFBundleName</key>
  <string>HomeAQI</string>
  <key>CFBundleVersion</key>
  <string>1.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
EOF

echo "Built: $APP"
