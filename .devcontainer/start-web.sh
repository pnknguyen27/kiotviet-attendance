#!/usr/bin/env bash
set -euo pipefail

if curl -fsS -o /dev/null http://127.0.0.1:8000/login; then
  echo "Web báo cáo đã hoạt động tại cổng 8000."
  exit 0
fi

if [[ -z "${WEB_ACCESS_PASSWORD:-}" && ! -f .web-state/admin-password.hash ]]; then
  echo "Tạo Codespaces secret WEB_ACCESS_PASSWORD, sau đó khởi động lại Codespace."
  exit 1
fi

nohup python web_app.py > /tmp/attendance-web.log 2>&1 < /dev/null &
web_pid=$!
for attempt in {1..15}; do
  if curl -fsS -o /dev/null http://127.0.0.1:8000/login; then
    echo "Web báo cáo: cổng 8000. Giữ Port Visibility = Private."
    exit 0
  fi
  if ! kill -0 "$web_pid" 2>/dev/null; then
    break
  fi
  sleep 1
done
echo "Web chưa khởi động. Kiểm tra /tmp/attendance-web.log."
exit 1
