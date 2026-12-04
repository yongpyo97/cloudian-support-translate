"""Keep web-authorized Codex accounts encrypted between CLI operations."""

import json
import logging
import re
import sqlite3
import subprocess
import threading
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from cryptography.fernet import InvalidToken

import mailbot
from mailbot_codex import CodexCommand, codex_environment


LEGACY = "legacy"
DEFAULT_ACCOUNT_LABEL = "ChatGPT 계정 (Codex)"
DEVICE_URL = "https://auth.openai.com/codex/device"
DEVICE_CODE = re.compile(r"\b[A-Z0-9]{4,6}-[A-Z0-9]{4,6}\b")
ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


@contextmanager
def memory_home():
    with TemporaryDirectory(prefix="mailbot-codex-", dir="/dev/shm") as directory:
        environment = codex_environment() | {"HOME": directory, "CODEX_HOME": directory}
        yield Path(directory), environment


class CodexConnections:
    def __init__(self, database, vault, legacy_home):
        self.database = database
        self.vault = vault
        self.legacy_home = legacy_home
        self.lock = threading.RLock()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS connection (
                id TEXT PRIMARY KEY, label TEXT NOT NULL, credential BLOB NOT NULL
            )""")

    def list(self):
        legacy = [(LEGACY, "서버에 연결된 ChatGPT 계정")] if (self.legacy_home / "auth.json").is_file() else []
        with closing(sqlite3.connect(self.database)) as db:
            saved = db.execute("SELECT id, label FROM connection ORDER BY rowid").fetchall()
        # Display the current default name for accounts saved by older versions.
        return legacy + [(connection, DEFAULT_ACCOUNT_LABEL if label == "웹 Codex" else label)
                         for connection, label in saved]

    def selected(self, settings):
        # Existing Linux installations already use the dedicated Codex volume.
        return settings.get("codex_connection", LEGACY if (self.legacy_home / "auth.json").is_file() else "")

    def add(self, label, auth):
        payload = json.loads(auth)
        if not isinstance(payload, dict) or not payload.get("tokens"):
            raise ValueError("유효한 Codex 웹 인증을 받지 못했습니다.")
        connection = uuid4().hex
        with self.lock, closing(sqlite3.connect(self.database)) as db, db:
            db.execute("INSERT INTO connection VALUES (?, ?, ?)",
                       (connection, label, self.vault.encrypt(auth)))
        return connection

    def executable(self, connection):
        executable = mailbot.find_codex()
        if not executable or connection not in dict(self.list()):
            return None
        return CodexCommand(executable, partial(self.environment, connection))

    @contextmanager
    def environment(self, connection):
        with self.lock:
            if connection == LEGACY:
                if not (self.legacy_home / "auth.json").is_file():
                    raise RuntimeError("서버에 연결된 ChatGPT 계정 연결이 해제됐습니다.")
                yield codex_environment() | {"CODEX_HOME": str(self.legacy_home)}
                return
            with closing(sqlite3.connect(self.database)) as db:
                row = db.execute("SELECT credential FROM connection WHERE id=?", (connection,)).fetchone()
            if row is None:
                raise RuntimeError("ChatGPT 계정 연결이 해제됐습니다.")
            try:
                original = self.vault.decrypt(row[0])
            except InvalidToken:
                raise RuntimeError("저장된 ChatGPT 로그인 정보를 읽지 못했습니다.") from None
            with memory_home() as (home, environment):
                auth = home / "auth.json"
                auth.touch(mode=0o600)
                auth.write_bytes(original)
                try:
                    yield environment
                finally:
                    if auth.is_file():
                        updated = auth.read_bytes()
                        if updated != original:
                            with closing(sqlite3.connect(self.database)) as db, db:
                                db.execute("UPDATE connection SET credential=? WHERE id=? AND credential=?",
                                           (self.vault.encrypt(updated), connection, row[0]))

    def remove(self, connection):
        with self.lock:
            if connection == LEGACY:
                if not (self.legacy_home / "auth.json").is_file():
                    return
                codex = mailbot.find_codex()
                if not codex:
                    raise ValueError("서버에서 Codex를 찾지 못했습니다.")
                result = subprocess.run([codex, "logout"],
                                        env=codex_environment() | {"CODEX_HOME": str(self.legacy_home)},
                                        capture_output=True, timeout=15)
                if result.returncode or (self.legacy_home / "auth.json").exists():
                    raise ValueError("서버에 연결된 ChatGPT 계정를 해제하지 못했습니다.")
            else:
                with closing(sqlite3.connect(self.database)) as db, db:
                    db.execute("DELETE FROM connection WHERE id=?", (connection,))


class DeviceLogin:
    def __init__(self, connections):
        self.connections = connections
        self.lock = threading.Lock()
        self.process = None
        self.active = False
        self.code = ""
        self.status = ""
        self.cancelled = False

    def start(self, label):
        with self.lock:
            if self.active:
                return
            codex = mailbot.find_codex()
            if not codex:
                raise ValueError("서버에서 Codex를 찾지 못했습니다.")
            self.code = ""
            self.cancelled = False
            self.status = "ChatGPT 연결에 필요한 인증 코드를 요청하는 중입니다."
            threaded = threading.Thread(target=self.authorize, args=(codex, label), daemon=True)
            # The thread owns the temporary authentication home until it exits.
            self.active = True
            threaded.start()

    def authorize(self, codex, label):
        status = "ChatGPT 계정을 연결하지 못했습니다. ChatGPT 설정에서 기기 코드 로그인을 확인하세요."
        try:
            with memory_home() as (home, environment):
                with self.lock:
                    if self.cancelled:
                        return
                    self.process = subprocess.Popen(
                        [codex, "login", "--device-auth", "-c", 'cli_auth_credentials_store="file"'],
                        env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace",
                    )
                    process = self.process
                self.collect(process)
                with self.lock:
                    if not self.cancelled and process.returncode == 0:
                        self.connections.add(label, (home / "auth.json").read_bytes())
                        status = "ChatGPT 계정을 연결했습니다. 번역 서비스에서 이 계정을 선택할 수 있습니다."
        except (OSError, ValueError, sqlite3.Error) as error:
            logging.warning("Codex 웹 인증 저장 실패 (%s)", type(error).__name__)
        finally:
            with self.lock:
                self.active = False
                self.process = None
                self.code = ""
                self.status = "ChatGPT 계정 연결을 취소했습니다." if self.cancelled else status

    def collect(self, process):
        timeout = threading.Timer(15 * 60, process.kill)
        timeout.start()
        try:
            with process.stdout as lines:
                for line in lines:
                    match = DEVICE_CODE.search(ANSI.sub("", line))
                    if match:
                        with self.lock:
                            if not self.cancelled:
                                self.code = match[0]
                                self.status = "ChatGPT에서 이 인증 코드를 입력하세요."
            process.wait()
        finally:
            timeout.cancel()

    def snapshot(self):
        with self.lock:
            return {"active": self.active, "url": DEVICE_URL, "code": self.code, "status": self.status}

    def close(self):
        with self.lock:
            if self.active:
                self.cancelled = True
                self.code = ""
                if self.process is not None and self.process.poll() is None:
                    self.process.terminate()
