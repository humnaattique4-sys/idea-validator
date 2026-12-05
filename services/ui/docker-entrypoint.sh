#!/bin/sh
set -eu
GATEWAY_URL_VAL="${GATEWAY_URL:-http://localhost:8001}"
cat <<EOF >/usr/share/nginx/html/config.js
window.__APP_CONFIG__ = {
  GATEWAY_URL: "${GATEWAY_URL_VAL}"
};
EOF
exec nginx -g "daemon off;"
