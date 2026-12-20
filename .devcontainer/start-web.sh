#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${WEB_ACCESS_PASSWORD:-}" ]]; then
  echo "Tạo Codespaces secret WEB_ACCESS_PASSWORD, sau đó khởi động lại Codespace."
  exit 0
fi

nohup python web_app.py > /tmp/attendance-web.log 2>&1 < /dev/null &
echo "Web báo cáo: cổng 8000. Giữ Port Visibility = Private."
