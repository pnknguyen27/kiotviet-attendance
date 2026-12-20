"""Private, single-user web interface for attendance reports."""

import io
import os
import secrets
import traceback
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread, Timer
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request, send_file
from playwright.sync_api import sync_playwright
from waitress import serve

from config import OUTPUT, required
from excel_processor import report
from kiotviet_bot import KiotVietCredentials, collect
from web_auth import csrf_token, public_base_url, register_auth, send_reset_email, valid_csrf

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
RESULT_TTL = 15 * 60


def select_dates(payload, today=None):
    today = today or datetime.now(VIETNAM).date()
    mode = payload.get("mode")
    if mode == "today":
        return today, today
    if mode == "manual":
        return today.replace(day=1), today
    if mode != "custom":
        raise ValueError("Chọn kiểu báo cáo hợp lệ.")
    try:
        start = date.fromisoformat(payload.get("start") or "")
        end = date.fromisoformat(payload.get("end") or "")
    except (TypeError, ValueError):
        raise ValueError("Nhập ngày bắt đầu và kết thúc hợp lệ.") from None
    if start > end or end > today:
        raise ValueError("Khoảng ngày phải theo thứ tự và không vượt quá hôm nay.")
    return start, end


def months_between(start, end):
    current = start.replace(day=1)
    while current <= end:
        yield current
        if current.year == end.year and current.month == end.month:
            break
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)


def generate_report(credentials, start, end, update):
    groups = {}
    months = list(months_between(start, end))
    with TemporaryDirectory() as folder, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for index, month in enumerate(months, 1):
                update(f"Đang kết nối KiotViet · tháng {month:%m/%Y}")
                context = browser.new_context(locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh")
                try:
                    page = context.new_page()
                    data = collect(
                        page, month, Path(folder), credentials=credentials,
                        progress=lambda branch, total: update(
                            f"Tháng {index}/{len(months)} · chi nhánh {branch}/{total}"
                        ),
                    )
                finally:
                    context.close()
                for branch, shifts in data.items():
                    groups.setdefault(branch, []).extend(shifts)
            update("Đang tạo file Excel…")
            output = Path(folder) / OUTPUT.name
            summary = report(groups, start.replace(day=1), output, date_range=(start, end))
            return output.read_bytes(), summary
        finally:
            browser.close()


def create_app(access_password, report_generator=generate_report, *,
               state_dir=Path(".web-state"), reset_sender=send_reset_email, base_url=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    lock = Lock()
    jobs = {}
    register_auth(app, access_password, state_dir, reset_sender, base_url or public_base_url())

    @app.after_request
    def security_headers(response):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        return response

    @app.get("/")
    def index():
        today = datetime.now(VIETNAM).date()
        return render_template("index.html", csrf=csrf_token(), today=today.isoformat(),
                               first=today.replace(day=1).isoformat())

    def expire(job_id):
        with lock:
            jobs.pop(job_id, None)

    def run_job(job_id, credentials, start, end):
        def update(message):
            with lock:
                jobs[job_id]["message"] = message

        try:
            content, summary = report_generator(credentials, start, end, update)
            with lock:
                jobs[job_id].update(state="done", message="Báo cáo đã sẵn sàng.",
                                    content=content, summary=summary)
        except Exception as exc:
            # Never expose Playwright call logs or screenshots from web jobs.
            frames = traceback.extract_tb(exc.__traceback__)
            print("Web report failed:", type(exc).__name__,
                  " -> ".join(f"{Path(frame.filename).name}:{frame.lineno}" for frame in frames),
                  flush=True)
            with lock:
                jobs[job_id].update(state="error", message=(
                    "Không thể tải báo cáo. Kiểm tra tài khoản, quyền chấm công "
                    "và yêu cầu xác minh của KiotViet rồi thử lại."
                ))
        finally:
            timer = Timer(RESULT_TTL, expire, args=(job_id,))
            timer.daemon = True
            timer.start()

    @app.post("/api/reports")
    def start_report():
        if not valid_csrf(request.headers.get("X-CSRF-Token", "")):
            return jsonify(error="Phiên không hợp lệ. Hãy tải lại trang."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Dữ liệu không hợp lệ."), 400
        try:
            start, end = select_dates(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        try:
            credentials = KiotVietCredentials(
                required("KIOTVIET_RETAILER"), required("KIOTVIET_USERNAME"), required("KIOTVIET_PASSWORD")
            )
        except ValueError:
            return jsonify(error="Máy chủ chưa cấu hình tài khoản KiotViet."), 503
        with lock:
            if any(job["state"] == "running" for job in jobs.values()):
                return jsonify(error="Một báo cáo đang được xử lý. Vui lòng chờ."), 409
            jobs.clear()
            job_id = secrets.token_urlsafe(24)
            jobs[job_id] = {"state": "running", "message": "Đang chuẩn bị báo cáo…",
                            "start": start.isoformat(), "end": end.isoformat()}
        worker = Thread(target=run_job, args=(job_id, credentials, start, end), daemon=True)
        worker.start()
        return jsonify(id=job_id), 202

    @app.get("/api/reports/<job_id>")
    def status(job_id):
        with lock:
            job = jobs.get(job_id)
            if job is None:
                return jsonify(error="Báo cáo đã hết hạn."), 404
            return jsonify({key: value for key, value in job.items() if key != "content"})

    @app.get("/api/reports/current")
    def current_report():
        with lock:
            job_id = next(iter(jobs), None)
            return jsonify(id=job_id)

    @app.get("/api/reports/<job_id>/download")
    def download(job_id):
        with lock:
            job = jobs.get(job_id)
            if job is None or job["state"] != "done":
                return jsonify(error="Báo cáo chưa sẵn sàng hoặc đã hết hạn."), 404
            content = job["content"]
        return send_file(io.BytesIO(content), as_attachment=True, download_name=OUTPUT.name,
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    return app


if __name__ == "__main__":
    password = os.getenv("WEB_ACCESS_PASSWORD")
    if not password and not Path(".web-state/admin-password.hash").is_file():
        if os.getenv("CODESPACES") == "true":
            raise SystemExit("Hãy tạo Codespaces secret WEB_ACCESS_PASSWORD trước khi chạy.")
        password = secrets.token_urlsafe(24)
        print(f"Mật khẩu truy cập web tạm thời: {password}", flush=True)
    print("Mở http://127.0.0.1:8000 · tên đăng nhập web: admin", flush=True)
    serve(create_app(password), host="127.0.0.1", port=8000, threads=4)
