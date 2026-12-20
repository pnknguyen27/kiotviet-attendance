"""Private, single-user web interface for attendance reports."""

import io
import os
import re
import secrets
import traceback
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread, Timer
from zoneinfo import ZoneInfo

from flask import Flask, Response, jsonify, render_template, request, send_file
from playwright.sync_api import sync_playwright
from waitress import serve

from config import OUTPUT
from excel_processor import report
from kiotviet_bot import KiotVietCredentials, collect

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


def create_app(access_password, report_generator=generate_report):
    if not access_password:
        raise ValueError("WEB_ACCESS_PASSWORD chưa được cấu hình.")
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    csrf_token = secrets.token_urlsafe(32)
    lock = Lock()
    jobs = {}

    @app.before_request
    def authenticate():
        auth = request.authorization
        if not auth or auth.type != "basic" or auth.username != "admin" or not secrets.compare_digest(
            (auth.password or "").encode("utf-8"), access_password.encode("utf-8")
        ):
            return Response("Yêu cầu đăng nhập", 401,
                            {"WWW-Authenticate": 'Basic realm="Bao cao cham cong", charset="UTF-8"'})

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
        return render_template("index.html", csrf=csrf_token, today=today.isoformat(),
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
        if not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf_token):
            return jsonify(error="Phiên không hợp lệ. Hãy tải lại trang."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Dữ liệu không hợp lệ."), 400
        retailer = data.get("retailer")
        username = data.get("username")
        password = data.get("password")
        if not all(isinstance(value, str) and value.strip() for value in (retailer, username, password)):
            return jsonify(error="Nhập đầy đủ thông tin KiotViet."), 400
        retailer = retailer.strip()
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,63}", retailer):
            return jsonify(error="Tên gian hàng chỉ gồm chữ, số và dấu gạch ngang."), 400
        try:
            start, end = select_dates(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with lock:
            if any(job["state"] == "running" for job in jobs.values()):
                return jsonify(error="Một báo cáo đang được xử lý. Vui lòng chờ."), 409
            jobs.clear()
            job_id = secrets.token_urlsafe(24)
            jobs[job_id] = {"state": "running", "message": "Đang chuẩn bị báo cáo…",
                            "start": start.isoformat(), "end": end.isoformat()}
        credentials = KiotVietCredentials(retailer, username.strip(), password)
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
    if not password:
        if os.getenv("CODESPACES") == "true":
            raise SystemExit("Hãy tạo Codespaces secret WEB_ACCESS_PASSWORD trước khi chạy.")
        password = secrets.token_urlsafe(24)
        print(f"Mật khẩu truy cập web tạm thời: {password}", flush=True)
    print("Mở http://127.0.0.1:8000 · tên đăng nhập web: admin", flush=True)
    serve(create_app(password), host="127.0.0.1", port=8000, threads=4)
