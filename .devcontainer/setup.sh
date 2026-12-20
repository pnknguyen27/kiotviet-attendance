#!/usr/bin/env bash
set -euo pipefail

python -m pip install -r requirements.txt

# The image is Debian Bookworm. Use its signed official Debian repositories
# for Chromium rather than relying on unrelated third-party package sources.
source_file="$(mktemp --suffix=.list)"
trap 'rm -f -- "$source_file"' EXIT
cat > "$source_file" <<'EOF'
deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] http://deb.debian.org/debian bookworm main
deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] http://deb.debian.org/debian bookworm-updates main
deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] http://deb.debian.org/debian-security bookworm-security main
EOF
chmod 644 "$source_file"
apt_options=(-o "Dir::Etc::sourcelist=$source_file" -o "Dir::Etc::sourceparts=-")
sudo apt-get "${apt_options[@]}" update
# Chromium and font dependencies for Playwright 1.56 on Debian 12.
sudo apt-get "${apt_options[@]}" install -y --no-install-recommends \
  xvfb fonts-noto-color-emoji fonts-unifont libfontconfig1 libfreetype6 \
  xfonts-scalable fonts-liberation fonts-ipafont-gothic fonts-wqy-zenhei \
  fonts-tlwg-loma-otf fonts-freefont-ttf libasound2 libatk-bridge2.0-0 \
  libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 \
  libgbm1 libglib2.0-0 libnspr4 libnss3 libpango-1.0-0 libx11-6 \
  libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2

python -m playwright install --only-shell chromium
python - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    browser.close()
print("Chromium đã khởi động thành công.")
PY
