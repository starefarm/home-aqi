#!/usr/bin/env bash
set -euo pipefail

PLIST_PATH="/Library/LaunchDaemons/com.starefarm.home-aqi.ip-alias.plist"
HELPER_DIR="/Library/Application Support/HomeAQI"
HELPER_PATH="${HELPER_DIR}/ensure_ip_aliases.sh"
LABEL="com.starefarm.home-aqi.ip-alias"

usage() {
  cat <<'EOF'
Usage:
  sudo ./scripts/install_macos_ip_alias.sh <interface> <alias_ip[,alias_ip2,...]> [netmask]
  sudo ./scripts/install_macos_ip_alias.sh --uninstall [interface] [alias_ip[,alias_ip2,...]]

Examples:
  sudo ./scripts/install_macos_ip_alias.sh en1 192.168.1.190 255.255.255.0
  sudo ./scripts/install_macos_ip_alias.sh en1 192.168.1.190,192.168.31.190 255.255.255.0

Installs a macOS LaunchDaemon that binds one or more secondary IP aliases on
boot and re-applies them if Wi-Fi reconnects (useful when a dual-DHCP router/
mesh puts clients on multiple subnets on the same L2 LAN). Automatically uses
/32 when the interface already has another IP in the same /24 subnet and /24
otherwise, and clears stale ARP entries so local loopback routes stay healthy.
EOF
}

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: please run with sudo." >&2
  usage
  exit 1
fi

if [[ "${1:-}" == "--uninstall" ]]; then
  launchctl bootout system "${PLIST_PATH}" 2>/dev/null || launchctl unload -w "${PLIST_PATH}" 2>/dev/null || true
  rm -f "${PLIST_PATH}" "${HELPER_PATH}"
  if [[ -n "${2:-}" && -n "${3:-}" ]]; then
    IFS=',' read -r -a UNINSTALL_IPS <<< "$3"
    for ip in "${UNINSTALL_IPS[@]}"; do
      [[ -n "${ip}" ]] && /sbin/ifconfig "$2" -alias "${ip}" 2>/dev/null || true
    done
  fi
  echo "Uninstalled ${LABEL}."
  exit 0
fi

IFACE="${1:-}"
ALIAS_IPS_RAW="${2:-}"
NETMASK="${3:-255.255.255.0}"

if [[ -z "${IFACE}" || -z "${ALIAS_IPS_RAW}" ]]; then
  usage
  exit 1
fi

if ! /sbin/ifconfig "${IFACE}" >/dev/null 2>&1; then
  echo "Error: network interface '${IFACE}' not found." >&2
  exit 1
fi

IFS=',' read -r -a ALIAS_IPS <<< "${ALIAS_IPS_RAW}"
CLEAN_IPS=()
for raw_ip in "${ALIAS_IPS[@]}"; do
  ip="${raw_ip// /}"
  [[ -z "${ip}" ]] && continue
  if [[ ! "${ip}" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
    echo "Error: invalid IPv4 address '${ip}'." >&2
    exit 1
  fi
  CLEAN_IPS+=("${ip}")
done

if [[ "${#CLEAN_IPS[@]}" -eq 0 ]]; then
  echo "Error: no valid alias IPs supplied." >&2
  usage
  exit 1
fi

IP_LIST_SPACE="${CLEAN_IPS[*]}"

mkdir -p "${HELPER_DIR}"
cat > "${HELPER_PATH}" <<'HELPER_EOF'
#!/usr/bin/env bash
set -uo pipefail

IFACE="$1"
DEFAULT_MASK="$2"
shift 2

if ! /sbin/ifconfig "${IFACE}" >/dev/null 2>&1; then
  exit 0
fi

# Hex mask helper for common masks
mask_to_hex() {
  case "$1" in
    255.255.255.255) echo "0xffffffff" ;;
    255.255.255.0)   echo "0xffffff00" ;;
    255.255.0.0)     echo "0xffff0000" ;;
    *)               echo "" ;;
  esac
}

for ip in "$@"; do
  prefix="${ip%.*}."
  if_out="$(/sbin/ifconfig "${IFACE}" 2>/dev/null || true)"

  # Check if another IP on the same /24 subnet already exists on this interface.
  # macOS BSD routing requires /32 (255.255.255.255) for same-subnet aliases,
  # and /24 (DEFAULT_MASK) when this alias is the sole IP in that subnet.
  other_same_subnet="$(printf '%s\n' "${if_out}" | /usr/bin/awk -v pfx="${prefix}" -v self="${ip}" '
    $1 == "inet" && $2 != self && index($2, pfx) == 1 { print $2; exit }
  ')"

  if [[ -n "${other_same_subnet}" ]]; then
    want_mask="255.255.255.255"
  else
    want_mask="${DEFAULT_MASK}"
  fi
  want_hex="$(mask_to_hex "${want_mask}")"

  cur_line="$(printf '%s\n' "${if_out}" | /usr/bin/awk -v self="${ip}" '$1 == "inet" && $2 == self { print; exit }')"
  route_ok="$(/usr/sbin/netstat -rn -f inet 2>/dev/null | /usr/bin/awk -v self="${ip}" '$1 == self && $4 == "lo0" { print 1; exit }')"

  need_fix=0
  if [[ -z "${cur_line}" ]]; then
    need_fix=1
  elif [[ -n "${want_hex}" ]] && ! printf '%s\n' "${cur_line}" | /usr/bin/grep -q "netmask ${want_hex}"; then
    need_fix=1
  elif printf '%s\n' "${cur_line}" | /usr/bin/grep -q "broadcast ${DEFAULT_MASK}"; then
    need_fix=1
  elif [[ -z "${route_ok}" ]]; then
    need_fix=1
  fi

  if [[ "${need_fix}" -eq 1 ]]; then
    /sbin/ifconfig "${IFACE}" -alias "${ip}" 2>/dev/null || true
    /usr/sbin/arp -d "${ip}" 2>/dev/null || true
    /sbin/route -n delete -host "${ip}" 2>/dev/null || true
    /sbin/ifconfig "${IFACE}" alias "${ip}" netmask "${want_mask}" 2>/dev/null || true
  fi
done
HELPER_EOF

chown root:wheel "${HELPER_PATH}"
chmod 755 "${HELPER_PATH}"

PROGRAM_ARGS=""
for ip in "${CLEAN_IPS[@]}"; do
  PROGRAM_ARGS="${PROGRAM_ARGS}    <string>${ip}</string>
"
done

cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${HELPER_PATH}</string>
    <string>${IFACE}</string>
    <string>${NETMASK}</string>
${PROGRAM_ARGS}  </array>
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

# Apply immediately
"${HELPER_PATH}" "${IFACE}" "${NETMASK}" "${CLEAN_IPS[@]}"

echo "Installed ${LABEL}: ${IFACE} -> aliases [${IP_LIST_SPACE}] (base netmask ${NETMASK})"
/sbin/ifconfig "${IFACE}" | /usr/bin/grep "inet "
/usr/sbin/netstat -rn -f inet | /usr/bin/awk -v ips=" ${IP_LIST_SPACE} " 'index(ips, " " $1 " ") > 0 { print }' || true
