#!/usr/bin/env bash
set -euo pipefail
echo "Non-M5 internet check (expected FAIL):"
if kubectl -n idea-validator exec deployment/analyst -- python -c 'import urllib.request; urllib.request.urlopen("https://example.com", timeout=5)' >/dev/null 2>&1; then
  echo "FAIL: analyst reached the public internet"; exit 1
else
  echo "PASS: analyst egress is blocked"
fi
echo "M5 internet check (expected SUCCEED):"
kubectl -n idea-validator exec deployment/tools -- python -c 'import urllib.request; print(urllib.request.urlopen("https://example.com", timeout=15).status)'
echo "PASS: tools egress is allowed"
