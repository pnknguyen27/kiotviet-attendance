import traceback
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import sync_playwright

from config import OUTPUT, period
from email_sender import send
from excel_processor import report
from kiotviet_bot import capture, collect


def main():
    stage = "Khởi tạo"
    debug = Path("debug") / uuid4().hex
    try:
        target = period()
        with TemporaryDirectory() as folder, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh")
            try:
                stage = "Đăng nhập và tải bảng chấm công"
                groups = collect(page, target.month, Path(folder))
                stage = "Tạo báo cáo"
                summary = report(groups, target.month, OUTPUT, day=target.day)
                stage = "Gửi báo cáo"
                send(f"Bảng chấm công {target.label}", f"Báo cáo {target.label}\n\n{summary}", [OUTPUT])
            except Exception:
                debug.mkdir(parents=True, exist_ok=True)
                with suppress(Exception):
                    if page.locator('iframe[src*="captcha"], [id*=captcha i], [class*=captcha i]').filter(visible=True).count():
                        stage = "KiotViet yêu cầu CAPTCHA"
                capture(page, debug)
                raise
            finally:
                with suppress(Exception):
                    browser.close()
    except Exception as exc:
        debug.mkdir(parents=True, exist_ok=True)
        trace = "\n".join(f"{Path(f.filename).name}:{f.lineno} {f.name}"
                          for f in traceback.extract_tb(exc.__traceback__))
        message = f"{stage} thất bại ({type(exc).__name__}).\n{trace}"
        print(message)
        (debug / "error.txt").write_text(message, encoding="utf8")
        try:
            send("Cảnh báo lỗi chấm công KiotViet", message, list(debug.glob("*.png")))
        except Exception as alert:
            print("Alert failed:", type(alert).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
