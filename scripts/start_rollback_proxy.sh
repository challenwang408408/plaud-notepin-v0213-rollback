#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
FW_FILE="${FIRMWARE_PATH:-$PROJECT_ROOT/firmware/MFOTA_V0213_20260130131147.bin}"
OFFICIAL_FW_URL="https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin"
EXPECTED_MD5="0e0aa905dda32556f79422ea2b2a6e8c"
EXPECTED_SHA256="00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4"
PORT="${PORT:-8888}"

mkdir -p "$(dirname "$FW_FILE")" "$PROJECT_ROOT/logs"

calc_md5() {
  if command -v md5 >/dev/null 2>&1; then
    md5 -q "$1"
  elif command -v md5sum >/dev/null 2>&1; then
    md5sum "$1" | awk '{print $1}'
  else
    python3 -c 'import hashlib,sys; print(hashlib.md5(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
  fi
}

calc_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
  fi
}

detect_lan_ip() {
  if command -v ipconfig >/dev/null 2>&1; then
    ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<YOUR_LAN_IP>"
  elif command -v hostname >/dev/null 2>&1; then
    hostname -I 2>/dev/null | awk '{print $1}' || echo "<YOUR_LAN_IP>"
  else
    echo "<YOUR_LAN_IP>"
  fi
}

if [[ ! -f "$FW_FILE" ]]; then
  echo "Local V0213 firmware not found at: $FW_FILE"
  echo "Downloading official V0213 firmware from Plaud CDN:"
  echo "  $OFFICIAL_FW_URL"
  TMP_FW="${FW_FILE}.tmp.$$"
  if ! curl -fL --connect-timeout 15 --max-time 120 -o "$TMP_FW" "$OFFICIAL_FW_URL"; then
    rm -f "$TMP_FW"
    cat >&2 <<EOF

ERROR: Failed to download MFOTA_V0213_20260130131147.bin from the official Plaud URL.
If Plaud has removed this firmware from their CDN, you can email wangchallen@gmail.com
to request the archived copy, then place it at:
  $FW_FILE
and re-run this script (checksums will still be verified automatically).
EOF
    exit 1
  fi
  mv "$TMP_FW" "$FW_FILE"
fi

ACTUAL_MD5="$(calc_md5 "$FW_FILE")"
ACTUAL_SHA256="$(calc_sha256 "$FW_FILE")"

if [[ "$ACTUAL_MD5" != "$EXPECTED_MD5" || "$ACTUAL_SHA256" != "$EXPECTED_SHA256" ]]; then
  echo "ERROR: Checksum mismatch for $FW_FILE" >&2
  echo "  expected MD5   : $EXPECTED_MD5" >&2
  echo "  actual   MD5   : $ACTUAL_MD5" >&2
  echo "  expected SHA256: $EXPECTED_SHA256" >&2
  echo "  actual   SHA256: $ACTUAL_SHA256" >&2
  echo "Refusing to start proxy with an unverified firmware image." >&2
  exit 1
fi

LAN_IP="$(detect_lan_ip)"

if command -v mitmdump >/dev/null 2>&1; then
  MITM_CMD=(mitmdump)
elif command -v uvx >/dev/null 2>&1; then
  MITM_CMD=(uvx --from mitmproxy mitmdump)
else
  echo "ERROR: Neither 'mitmdump' nor 'uvx' is installed. Install mitmproxy or uv first." >&2
  exit 1
fi

cat <<EOF
========================================================================
 Plaud NotePin (Gen 1 / Model 880) -> Official V0213 Rollback Proxy
========================================================================
 Local firmware : $FW_FILE
 MD5 verified   : $ACTUAL_MD5
 SHA-256        : $ACTUAL_SHA256
 Listen address : ${LAN_IP}:${PORT}
 Log file       : $PROJECT_ROOT/logs/proxy.log

 iPhone Steps:
   1. Keep NotePin on its charging dock (medium/full battery); phone & computer on same Wi-Fi.
   2. Settings -> Wi-Fi -> (i) -> Configure Proxy -> Manual:
        Server: ${LAN_IP}
        Port:   ${PORT}
   3. Open http://mitm.it in Safari -> download profile ->
      Settings -> General -> VPN & Device Management -> install mitmproxy ->
      Settings -> General -> About -> Certificate Trust Settings -> enable full trust.
   4. Open the Plaud App -> connect NotePin -> Firmware Update -> Update Now -> Start Update.
      (Note: After transfer reaches 100%, NotePin flashes and reboots into V0213.
       The App may stay on "Restarting..." because it expects the spoofed version number;
       wait 1 to 2 minutes without disconnecting power, then leave the page and reconnect.)
   5. After completion, press Ctrl+C to stop this script, turn OFF iPhone Wi-Fi proxy,
      and REMOVE the mitmproxy profile from VPN & Device Management.
========================================================================
EOF

export FIRMWARE_PATH="$FW_FILE"
exec "${MITM_CMD[@]}" \
  --listen-host 0.0.0.0 \
  --listen-port "$PORT" \
  --allow-hosts "^(api|ota)\.plaud\.ai|^mitm\.it" \
  --set flow_detail=0 \
  -s "$SCRIPT_DIR/rollback_v0213.py"
