"""Authenticated administration for the Linux Docker service."""

import hmac
import imaplib
import logging
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import threading
import time
from collections import deque
from contextlib import closing
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.error import URLError
from zoneinfo import ZoneInfo

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from waitress import create_server

import mailbot
import mailbot_reply
from mailbot_codex import codex_session
from mailbot_gui_worker import NETWORK_ERRORS, account_key
from mailbot_imap import ImapLoginError
from mailbot_service import BotService, service_lock
from mailbot_web_access import CloudflareAccess
from mailbot_web_codex import CodexConnections, DeviceLogin
from mailbot_web_settings import Settings, account_from_form, check_telegram, runtime_settings, telegram_from_form


TOKEN_PATTERN = re.compile(r"[0-9]+:[A-Za-z0-9_-]+")
SEOUL = ZoneInfo("Asia/Seoul")


class LogBuffer(logging.Handler):
    def __init__(self, path=None):
        super().__init__()
        self.lines = deque(maxlen=200)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        if path and path.is_file():
            with path.open(encoding="utf-8", errors="replace") as file:
                for line in file:
                    self.lines.appendleft(line.rstrip())

    def emit(self, record):
        self.lines.appendleft(self.format(record))


def codex_ready(codex):
    if not codex:
        return False
    with codex_session(codex) as (executable, environment):
        result = subprocess.run([executable, "login", "status", "-c", mailbot.CHATGPT_AUTH],
                                env=environment, capture_output=True, timeout=15)
        return result.returncode == 0


def create_app(settings_store, service, device_login, logs, *, password, session_key, secure=True, hosts=None,
               access=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=session_key, SESSION_COOKIE_SECURE=secure, SESSION_COOKIE_SAMESITE="Strict",
                      MAX_CONTENT_LENGTH=192 * 1024, TRUSTED_HOSTS=hosts, ACCESS_LOGIN=access is not None)
    changes = threading.RLock()
    config = settings_store.path
    connections = device_login.connections
    start_retry = 0.0
    applied = False

    def start_saved(settings):
        nonlocal applied, start_retry
        applied = False
        start_retry = time.monotonic() + 15
        if not settings["accounts"] or not settings.get("linux_token"):
            return False
        codex = connections.executable(connections.selected(settings))
        if not codex_ready(codex):
            return False
        normalized, saved = runtime_settings(settings)
        if settings.get("web_paused"):
            service.worker.request("pause")
        service.apply(normalized, lambda account: settings_store.password(saved[account_key(account)]),
                      settings_store.token(settings), codex)
        if not settings.get("web_paused"):
            service.worker.request("resume")
        applied = True
        return True

    def save(settings, *, restart=False):
        settings_store.write(settings)
        if restart:
            try:
                if not start_saved(settings):
                    service.worker.request("pause")
            except NETWORK_ERRORS:
                service.worker.request("pause")
                raise

    @app.before_request
    def authorize():
        if request.endpoint in {"static", "health"}:
            return
        if access is not None:
            subject = access.identity(request.headers.get("Cf-Access-Jwt-Assertion"))
            if subject is None:
                abort(403)
            if session.get("access_subject") != subject:
                session.clear()
                session["access_subject"] = subject
            g.admin = True
        else:
            g.admin = bool(session.get("admin"))
            if request.endpoint != "login" and not g.admin:
                return redirect(url_for("login"))
        if request.method == "POST" and not hmac.compare_digest(
            request.form.get("csrf", "").encode(), session.get("csrf", "").encode() or b"-",
        ):
            abort(403)

    @app.after_request
    def secure_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.context_processor
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {"csrf": session["csrf"]}

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if access is not None:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            if hmac.compare_digest(request.form.get("password", "").encode(), password.encode()):
                session.clear()
                session["admin"] = True
                return redirect(url_for("dashboard"))
            time.sleep(1)
            return render_template("login.html", error="관리자 비밀번호를 확인하세요."), 401
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect("/cdn-cgi/access/logout" if access is not None else url_for("login"))

    @app.get("/healthz")
    def health():
        return ("ok", 200) if service.worker.thread.is_alive() else ("worker", 503)

    @app.get("/")
    def dashboard():
        with changes:
            settings = settings_store.read()
            status, notices = service.snapshot()
            chats, members = [], []
            if settings.get("linux_token"):
                scope = mailbot_reply.scope_for(settings_store.token(settings))
                with closing(mailbot.open_state(config)) as database:
                    chats = database.execute(
                        "SELECT chat, name, kind FROM telegram_known_chats WHERE scope=? ORDER BY name", (scope,),
                    ).fetchall()
                    members = database.execute(
                        "SELECT author, name FROM reply_group_members WHERE scope=? AND chat=? ORDER BY name",
                        (scope, settings.get("telegram_group_chat_id") or 0),
                    ).fetchall()
            known = {author for author, _ in members}
            allowed = mailbot_reply.parse_reply_users(settings.get("reply_allowed_users", []))
            manual = [author for author in allowed if author not in known]
            visible = {k: v for k, v in settings.items() if k not in {"linux_token", "background_token", "accounts"}}
            return render_template("dashboard.html", settings=visible, accounts=settings["accounts"], status=status,
                                   notices=notices, chats=chats, members=members, allowed=allowed, manual=manual,
                                   device=device_login.snapshot(), log_lines=list(logs.lines.copy()), applied=applied,
                                   default_prompt=mailbot.DEFAULT_REPLY_PROMPT, reply_model=mailbot_reply.REPLY_MODEL,
                                   has_token=bool(settings.get("linux_token")), codex_connections=connections.list(),
                                   selected_codex=connections.selected(settings))

    @app.post("/settings/<section>")
    def settings_action(section):
        form = request.form
        with changes:
            settings = settings_store.read()
            if section == "translation":
                fields = ("language", "poll_seconds", "codex_model", "reply_codex_model", "global_translation_prompt",
                          "reply_translation_prompt", "reply_greeting", "reply_signature")
                values = {field: form.get(field, "").strip() for field in fields}
                values["codex_model"] = values["codex_model"] or None
                connection = form.get("codex_connection", "")
                if connection and connection not in dict(connections.list()):
                    raise ValueError("사용할 Codex 연결을 다시 선택하세요.")
                settings.update(mailbot.runtime_options(settings | values), codex_connection=connection)
                save(settings, restart=True)
            elif section == "appearance":
                theme = form.get("ui_theme")
                company = " ".join(form.get("company_name", "").split())
                if theme not in ("system", "light", "dark") or len(company) > 32:
                    raise ValueError("회사명 또는 화면 테마를 확인하세요.")
                settings.update(ui_theme=theme, company_name=company)
                save(settings)
            elif section == "telegram":
                updated = telegram_from_form(form, settings)
                token = form.get("token", "").strip() or settings_store.token(settings)
                if not TOKEN_PATTERN.fullmatch(token):
                    raise ValueError("BotFather에서 발급한 텔레그램 봇 토큰을 입력하세요.")
                result = check_telegram(token, updated["telegram_chat_id"], updated["telegram_chat_mode"])
                if form.get("action") == "test":
                    flash(f"텔레그램 연결 확인 · {result.get('title') or result.get('first_name') or result['id']}")
                    return redirect(url_for("dashboard", _anchor="telegram"))
                if str(settings.get("telegram_group_chat_id") or "") != updated["telegram_group_chat_id"]:
                    updated["reply_allowed_users"] = []
                settings.update(updated, linux_token=settings_store.seal(token))
                settings.pop("background_token", None)
                save(settings, restart=True)
            else:
                abort(404)
        flash("변경을 저장했습니다.")
        return redirect(url_for("dashboard", _anchor=section))

    @app.post("/telegram/discover")
    def discover():
        with changes:
            settings = settings_store.read()
            token = request.form.get("token", "").strip() or settings_store.token(settings)
            if not TOKEN_PATTERN.fullmatch(token):
                raise ValueError("텔레그램 봇 토큰을 입력하세요.")
            if applied and not settings.get("web_paused") and settings.get("linux_token") and (
                token == settings_store.token(settings)
            ):
                flash("최근에 확인된 채팅을 표시합니다.")
            else:
                updates = mailbot.telegram(token, "getUpdates",
                                           allowed_updates=["message", "channel_post", "my_chat_member"])
                scope = mailbot_reply.scope_for(token)
                with closing(mailbot.open_state(config)) as database, database:
                    for update in updates:
                        for kind in ("message", "channel_post", "my_chat_member"):
                            chat = (update.get(kind) or {}).get("chat")
                            if chat and "id" in chat:
                                mailbot_reply.remember_chat(database, scope, chat)
                if not settings.get("linux_token") or token != settings_store.token(settings):
                    with closing(mailbot.open_state(config)) as database:
                        chats = database.execute(
                            "SELECT chat, name, kind FROM telegram_known_chats WHERE scope=? ORDER BY name", (scope,),
                        ).fetchall()
                    return render_template("chats.html", chats=chats)
        return redirect(url_for("dashboard", _anchor="telegram"))

    def get_account(settings, index):
        accounts = settings["accounts"]
        if not 0 <= index < len(accounts):
            abort(404)
        return accounts[index]

    @app.route("/accounts/<int:index>", methods=["GET", "POST"])
    def account_editor(index):
        with changes:
            settings = settings_store.read()
            accounts = settings["accounts"]
            previous = get_account(settings, index) if index != len(accounts) else {}
            if request.method == "GET":
                return render_template("account.html", account=previous, index=index, settings=settings)
            if request.form.get("account_identity", "") != identity(previous):
                raise ValueError("계정 목록이 바뀌었습니다. 화면을 새로 열어주세요.")
            action = request.form.get("action")
            if action == "delete" and previous:
                accounts.pop(index)
            elif action in {"save", "test"}:
                account = account_from_form(request.form, previous)
                new_password = request.form.get("password")
                password = new_password or settings_store.password(account)
                if any(account_key(account) == account_key(item) for i, item in enumerate(accounts) if i != index):
                    raise ValueError("이미 등록된 메일함입니다.")
                try:
                    mailbot.verify_imap_account(account, password)
                except ImapLoginError:
                    message = "메일 서버가 IMAP 로그인을 거부했습니다. 이 이메일 계정의 비밀번호를 확인하세요."
                except (imaplib.IMAP4.abort, OSError):
                    message = "IMAP 서버에 연결하지 못했습니다. 서버 주소와 TLS 포트를 확인하세요."
                except (imaplib.IMAP4.error, RuntimeError):
                    message = "IMAP 로그인 후 메일함을 열 수 없습니다. 메일함 이름과 접근 권한을 확인하세요."
                else:
                    message = None
                    if account.get("smtp_host"):
                        try:
                            mailbot_reply.verify_smtp(account, password)
                        except RuntimeError:
                            message = "IMAP 연결은 정상입니다. SMTP 서버 주소, TLS 포트, 발송 권한을 확인하세요."
                if message:
                    logging.warning("이메일 계정 검증 실패: %s", message)
                    return render_template("account.html", account=account, index=index, settings=settings,
                                           revision=identity(previous), error=message), 422
                if action == "test":
                    flash("메일 서버 연결을 확인했습니다.")
                    return render_template("account.html", account=account, index=index, settings=settings,
                                           revision=identity(previous))
                account["linux_password"] = settings_store.seal(password)
                accounts[index:index + 1] = [account]
            else:
                abort(400)
            save(settings, restart=True)
        flash("이메일 계정 변경을 저장했습니다.")
        return redirect(url_for("dashboard", _anchor="accounts"))

    @app.template_global()
    def identity(account):
        if not account:
            return ""
        return "|".join(map(str, account_key(mailbot.imap_accounts({"accounts": [account]})[0])))

    @app.route("/accounts/<int:index>/uid", methods=["GET", "POST"])
    def uid_directory(index):
        with changes:
            settings = settings_store.read()
            account = get_account(settings, index)
            if request.method == "POST":
                if not applied or request.form.get("account_identity") != identity(account):
                    raise ValueError("현재 연결과 메일 계정을 확인하세요.")
                uid = int(request.form["uid"])
                raw_validity = request.form.get("validity")
                validity = int(raw_validity) if raw_validity else None
                if not 1 <= uid <= 4294967295 or (validity is not None and validity < 1) or settings.get("web_paused"):
                    raise ValueError("메일 UID와 봇 실행 상태를 확인하세요.")
                key = mailbot.mailbox_key(settings | account)
                with closing(mailbot.open_state(config)) as database, database:
                    database.execute("INSERT OR IGNORE INTO manual_retranslation VALUES (?, ?, ?, NULL)",
                                     (key, uid, validity))
                normalized = mailbot.imap_accounts({"accounts": [account]})[0]
                service.worker.request("retranslate", (account_key(normalized), uid, validity))
                flash(f"메일 UID {uid} 재번역을 요청했습니다.")
                return redirect(url_for("uid_directory", index=index, source="saved"))
            source = request.args.get("source", "inbox")
            raw_cursor = request.args.get("before", "")
            before = tuple(map(int, raw_cursor.split(","))) if raw_cursor else None
            if before and (len(before) != (3 if source == "saved" else 2) or min(before) < 0):
                raise ValueError("메일 목록 페이지를 확인하세요.")
            with closing(mailbot.open_state(config)) as database:
                if source == "saved":
                    rows, next_page = mailbot.saved_uid_page(database, account, before)
                else:
                    rows, next_page = mailbot.inbox_uid_page(account, settings_store.password(account), before)
                    mailbot.remember_mail_uids(database, account, rows)
            query = request.args.get("q", "").strip()
            results = []
            for uid, validity, received, subject in rows:
                date = datetime.fromtimestamp(received, SEOUL).strftime("%Y-%m-%d %H:%M:%S") if received else "—"
                if query.casefold() in f"{subject} {uid} {date}".casefold():
                    results.append((uid, validity, date, subject))
            return render_template("uid.html", account=account, index=index, rows=results, source=source,
                                   next_page=",".join(map(str, next_page)) if next_page else "", query=query, applied=applied and not settings.get("web_paused"))

    @app.get("/codex/device")
    def device_status():
        return device_login.snapshot()

    @app.get("/codex")
    def codex_info():
        connection = request.args.get("connection")
        if connection is None:
            with changes:
                connection = connections.selected(settings_store.read())
        codex = connections.executable(connection)
        if codex is None:
            return {"models": [], "account": None, "limits": None, "device": device_login.snapshot()}
        models, account, limits = mailbot.read_codex_info(codex, include_account=True)
        return {"models": models, "account": account, "limits": limits, "device": device_login.snapshot()}

    @app.post("/codex/login")
    def connect_codex():
        label = " ".join(request.form.get("label", "").split()) or "웹 Codex"
        if len(label) > 40:
            raise ValueError("Codex 연결 이름은 40자 이내로 입력하세요.")
        device_login.start(label)
        return redirect(url_for("dashboard", _anchor="translation"))

    @app.post("/codex/cancel")
    def cancel_codex():
        device_login.close()
        return redirect(url_for("dashboard", _anchor="translation"))

    @app.post("/codex/disconnect")
    def disconnect_codex():
        nonlocal applied
        if request.form.get("confirm") != "1":
            abort(400)
        connection = request.form.get("connection", "")
        with changes:
            registered = dict(connections.list())
            if connection not in registered:
                return redirect(url_for("dashboard", _anchor="translation"))
            settings = settings_store.read()
            selected = connections.selected(settings) == connection
            if selected:
                service.worker.request("pause")
            try:
                connections.remove(connection)
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
                if selected and not settings.get("web_paused"):
                    service.worker.request("resume")
                raise ValueError("Codex 연결을 해제하지 못했습니다. 다시 시도하세요.") from None
            if selected:
                applied = False
                settings.update(codex_connection="", web_paused=True)
                save(settings)
        flash(f"{registered[connection]} 연결을 삭제했습니다.")
        return redirect(url_for("dashboard", _anchor="translation"))

    @app.post("/worker/<action>")
    def worker_action(action):
        with changes:
            settings = settings_store.read()
            if action == "pause":
                settings["web_paused"] = True
                save(settings)
                service.worker.request("pause")
            elif action == "resume":
                settings["web_paused"] = False
                save(settings)
                if not start_saved(settings):
                    raise ValueError("메일 계정과 텔레그램, Codex 연결을 먼저 확인하세요.")
                service.worker.request("resume")
            else:
                abort(404)
        return redirect(url_for("dashboard"))

    @app.errorhandler(ValueError)
    def invalid(error):
        return render_template("error.html", message=str(error)), 400

    def network_failure(error):
        logging.warning("웹 관리 작업 실패 (%s)", type(error).__name__)
        return render_template("error.html", message="연결 또는 저장을 완료하지 못했습니다. 로그를 확인하세요."), 502

    for error in {*NETWORK_ERRORS, URLError} - {ValueError}:
        app.register_error_handler(error, network_failure)

    def maintain(stop):
        while not stop.is_set():
            with changes:
                if not applied and time.monotonic() >= start_retry and not device_login.snapshot()["active"]:
                    try:
                        start_saved(settings_store.read())
                    except NETWORK_ERRORS as error:
                        logging.warning("저장된 연결 확인 실패 (%s)", type(error).__name__)
            stop.wait(2)

    return app, maintain


def main():
    os.umask(0o077)
    config = Path(os.environ.get("MAILBOT_SETTINGS", "/data/settings.json"))
    mode = os.environ.get("MAILBOT_AUTH_MODE", "password")
    if mode == "cloudflare":
        access = CloudflareAccess(os.environ.get("MAILBOT_CF_ACCESS_TEAM", ""),
                                  os.environ.get("MAILBOT_CF_ACCESS_AUD", ""))
        password = None
    elif mode == "password":
        access = None
        password = Path(os.environ.get("MAILBOT_ADMIN_PASSWORD_FILE", "/run/secrets/admin_password")).read_text().strip()
        if len(password) < 16:
            raise SystemExit("관리자 비밀번호는 16자 이상이어야 합니다.")
    else:
        raise SystemExit("MAILBOT_AUTH_MODE는 password 또는 cloudflare입니다.")
    vault_key = Path(os.environ.get("MAILBOT_VAULT_KEY_FILE", "/run/secrets/vault_key")).read_bytes().strip()
    config.parent.mkdir(parents=True, exist_ok=True)
    with service_lock(config):
        log_path = config.with_suffix(".log")
        log_buffer = LogBuffer(log_path)
        file_log = RotatingFileHandler(log_path, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
        file_log.setFormatter(log_buffer.formatter)
        logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), log_buffer, file_log])
        service = BotService(config)
        stop = threading.Event()
        maintenance = device = None
        try:
            store = Settings(config, vault_key)
            legacy_home = Path(os.environ.get("CODEX_HOME", "/codex"))
            device = DeviceLogin(CodexConnections(config.with_suffix(".codex.sqlite3"), store.vault, legacy_home))
            hosts = os.environ.get("MAILBOT_TRUSTED_HOSTS", "localhost,127.0.0.1,translate.soultreelee.com").split(",")
            app, maintain = create_app(store, service, device, log_buffer, password=password,
                                       session_key=secrets.token_bytes(32), hosts=hosts, access=access,
                                       secure=os.environ.get("MAILBOT_LOCAL_HTTP") != "1")
            maintenance = threading.Thread(target=maintain, args=(stop,), name="mailbot-maintenance")
            maintenance.start()
            server = create_server(app, host="0.0.0.0", port=8080, threads=6)
            def shutdown(*_):
                raise KeyboardInterrupt
            signal.signal(signal.SIGTERM, shutdown)
            try:
                server.run()
            except KeyboardInterrupt:
                pass
            finally:
                server.close()
        finally:
            stop.set()
            if maintenance:
                maintenance.join()
            if device:
                device.close()
            service.close()


if __name__ == "__main__":
    main()
