#!/usr/bin/env bash
set -euo pipefail

PLIST_PATH="/Library/LaunchDaemons/com.starefarm.home-aqi.ip-alias.plist"
LABEL="com.starefarm.home-aqi.ip-alias"

usage() {
  cat <<'EOF'
Usage:
  sudo ./scripts/install_macos_ip_alias.sh <interface> <alias_ip> [netmask]
  sudo ./scripts/install_macos_ip_alias.sh --uninstall [interface] [alias_ip]

Example:
  sudo ./scripts/install_macos_ip_alias.sh en1 192.168.1.190 255.255.255.0

Installs a macOS LaunchDaemon that automatically binds a secondary IP alias on boot
and re-applies it if Wi-Fi reconnects (useful when a dual-DHCP router/mesh puts
clients on a second subnet on the same L2 LAN).
EOF
}

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: please run with sudo." >&2
  usage
  exit 1
fi

if [[ "${1:-}" == "--uninstall" ]]; then
  launchctl bootout system "${PLIST_PATH}" 2>/dev/null || launchctl unload -w "${PLIST_PATH}" 2>/dev/null || true
  rm -f "${PLIST_PATH}"
  if [[ -n "${2:-}" && -n "${3:-}" ]]; then
    /sbin/ifconfig "$2" -alias "$3" 2>/dev/null || true
  fi
  echo "Uninstalled ${LABEL}."
  exit 0
fi

IFACE="${1:-}"
ALIAS_IP="${2:-}"
NETMASK="${3:-255.255.255.0}"

if [[ -z "${IFACE}" || -z "${ALIAS_IP}" ]]; then
  usage
  exit 1
fi

if ! /sbin/ifconfig "${IFACE}" >/dev/null 2>&1; then
  echo "Error: network interface '${IFACE}' not found." >&2
  exit 1
fi

cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>/sbin/ifconfig ${IFACE} 2>/dev/null | /usr/bin/grep -q "inet ${ALIAS_IP} " || /sbin/ifconfig ${IFACE} alias ${ALIAS_IP} ${NETMASK} 2>/dev/null || true</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>StartInterval</key>
  <integer>15</integer>
  <key>WatchPaths</key>
  <array>
    <string>/Library/Preferences/SystemConfiguration/NetworkInterfaces.plist</string>
    <string>/Library/Preferences/SystemConfiguration/preferences.plist</string>
    <string>/Library/Preferences/SystemConfiguration/com.apple.airport.preferences.plist</string>
  </array>
</dict>
</plist>
EOF

chown root:wheel "${PLIST_PATH}"
chmod 644 "${PLIST_PATH}"

launchctl bootout system "${PLIST_PATH}" 2>/dev/null || true
launchctl bootstrap system "${PLIST_PATH}" 2>/dev/null || launchctl load -w "${PLIST_PATH}"

# Ensure it is applied immediately
/sbin/ifconfig "${IFACE}" | /usr/bin/grep -q "inet ${ALIAS_IP} " || /sbin/ifconfig "${IFACE}" alias "${ALIAS_IP}" "${NETMASK}"

echo "Installed ${LABEL}: ${IFACE} -> alias ${ALIAS_IP}/${NETMASK}"
/sbin/ifconfig "${IFACE}" | /usr/bin/grep "inet "
