"""Single-administrator authentication and password recovery."""

import hashlib
import os
import secrets
import time
from datetime import timedelta
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode

from flask import jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from config import required
from email_sender import send

RESET_TTL = 15 * 60


def send_reset_email(link):
    recipient = os.getenv("WEB_ADMIN_EMAIL") or required("SMTP_USER")
    send("Đặt lại mật khẩu quản trị chấm công",
         "Bạn đã yêu cầu đặt lại mật khẩu web báo cáo chấm công.\n\n"
         f"Mở liên kết sau trong 15 phút để đặt mật khẩu mới:\n{link}\n\n"
         "Nếu bạn không yêu cầu, có thể bỏ qua email này.",
         [], to=recipient)


def public_base_url():
    if os.getenv("CODESPACES") == "true":
        name = required("CODESPACE_NAME")
        domain = required("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
        return f"https://{name}-8000.{domain}"
    return "http://127.0.0.1:8000"


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def valid_csrf(value):
    expected = session.get("csrf")
    return isinstance(value, str) and bool(expected) and secrets.compare_digest(
        value.encode(), expected.encode()
    )


def register_auth(app, bootstrap_password, state_dir, reset_sender, base_url, on_logout=None):
    state_dir = Path(state_dir)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    password_file = state_dir / "admin-password.hash"
    lock = Lock()

    def save_password(password):
        value = generate_password_hash(password)
        temp = password_file.with_suffix(".tmp")
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
                       "w", encoding="utf-8") as handle:
            handle.write(value)
        temp.replace(password_file)
        return value

    if password_file.exists():
        password_hash = password_file.read_text(encoding="utf-8").strip()
    elif bootstrap_password:
        password_hash = save_password(bootstrap_password)
    else:
        raise ValueError("WEB_ACCESS_PASSWORD chưa được cấu hình.")

    app.secret_key = secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_NAME="attendance_session", SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SECURE=base_url.startswith("https://"),
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(hours=8))
    reset = None
    last_reset_request = None
    failed_logins = []

    def generation():
        return hashlib.sha256(password_hash.encode()).hexdigest()

    def auth_page(mode, *, error=None, notice=None, token=""):
        return render_template("auth.html", mode=mode, error=error, notice=notice,
                               csrf=csrf_token(), token=token)

    @app.before_request
    def authenticate():
        if request.endpoint in {"login", "forgot", "reset_password", "static"}:
            return None
        if not secrets.compare_digest(session.get("admin", ""), generation()):
            if request.path.startswith("/api/"):
                return jsonify(error="Phiên đăng nhập đã hết hạn."), 401
            return redirect(url_for("login"))
        session.setdefault("sid", secrets.token_urlsafe(24))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            if secrets.compare_digest(session.get("admin", ""), generation()):
                return redirect(url_for("index"))
            return auth_page("login")
        if not valid_csrf(request.form.get("csrf")):
            return auth_page("login", error="Phiên không hợp lệ. Hãy thử lại."), 403
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        with lock:
            now = time.monotonic()
            failed_logins[:] = [stamp for stamp in failed_logins if now - stamp < 300]
            if len(failed_logins) >= 8:
                return auth_page("login", error="Quá nhiều lần thử. Vui lòng chờ 5 phút."), 429
            if username != "admin" or not check_password_hash(password_hash, password):
                failed_logins.append(now)
                return auth_page("login", error="Tên đăng nhập hoặc mật khẩu không đúng."), 401
            failed_logins.clear()
            session.clear()
            session["admin"] = generation()
            session["sid"] = secrets.token_urlsafe(24)
            session.permanent = True
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        if not valid_csrf(request.form.get("csrf")):
            return "Phiên không hợp lệ.", 403
        if on_logout and session.get("sid"):
            on_logout(session["sid"])
        session.clear()
        return redirect(url_for("login"))

    @app.route("/forgot", methods=["GET", "POST"])
    def forgot():
        nonlocal reset, last_reset_request
        if request.method == "GET":
            return auth_page("forgot")
        if not valid_csrf(request.form.get("csrf")):
            return auth_page("forgot", error="Phiên không hợp lệ. Hãy thử lại."), 403
        with lock:
            now = time.monotonic()
            if last_reset_request is not None and now - last_reset_request < 60:
                return auth_page("forgot", error="Vui lòng chờ 1 phút trước khi gửi lại."), 429
            token = secrets.token_urlsafe(32)
            digest = hashlib.sha256(token.encode()).digest()
            reset = (digest, now + RESET_TTL)
            last_reset_request = now
        link = base_url.rstrip("/") + url_for("reset_password") + "?" + urlencode({"token": token})
        try:
            reset_sender(link)
        except Exception as exc:
            with lock:
                if reset and reset[0] == digest:
                    reset = None
            print("Password reset email failed:", type(exc).__name__, flush=True)
            return auth_page("forgot", error="Không gửi được email. Kiểm tra cấu hình Gmail."), 502
        return auth_page("forgot", notice="Đã gửi liên kết đặt lại mật khẩu đến Gmail quản trị.")

    @app.route("/reset", methods=["GET", "POST"])
    def reset_password():
        nonlocal reset, password_hash
        token = request.form.get("token", "") if request.method == "POST" else request.args.get("token", "")
        digest = hashlib.sha256(token.encode()).digest()
        with lock:
            if not reset or time.monotonic() >= reset[1] or not secrets.compare_digest(digest, reset[0]):
                return auth_page("reset", error="Liên kết không hợp lệ hoặc đã hết hạn."), 400
            if request.method == "GET":
                return auth_page("reset", token=token)
            if not valid_csrf(request.form.get("csrf")):
                return auth_page("reset", error="Phiên không hợp lệ.", token=token), 403
            password = request.form.get("password", "")
            if len(password) < 12 or password != request.form.get("confirm", ""):
                return auth_page("reset", error="Mật khẩu cần ít nhất 12 ký tự và hai lần nhập phải giống nhau.",
                                 token=token), 400
            password_hash = save_password(password)
            reset = None
            failed_logins.clear()
            session.clear()
        return auth_page("login", notice="Đã đổi mật khẩu. Hãy đăng nhập lại.")
