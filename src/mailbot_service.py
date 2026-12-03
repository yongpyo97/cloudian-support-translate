"""Own the MailWorker lifecycle for the Linux service."""

import fcntl
import queue
from collections import deque
from contextlib import contextmanager

import mailbot
from mailbot_gui_worker import MailWorker, account_key


@contextmanager
def service_lock(config):
    with config.with_suffix(".lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("같은 데이터 볼륨에 MailBot이 실행 중입니다.") from None
        yield


class BotService:
    def __init__(self, config, *, engine=mailbot):
        self.engine = engine
        self.config = config
        self.events = queue.Queue()
        self.messages = deque(maxlen=100)
        self.status = "설정 필요"
        self.paused = False
        self.worker = MailWorker(engine, config, self.events)

    def apply(self, settings, password_for, token, codex):
        accounts = self.engine.imap_accounts(settings)
        passwords = {account_key(account): password_for(account) for account in accounts}
        if not self.worker.thread.is_alive():
            raise RuntimeError("메일 처리 작업을 시작하지 못했습니다.")
        self.worker.request("apply", (settings, passwords, token, codex))

    def snapshot(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "worker-status":
                    self.status = value
                    self.paused = value == "일시정지"
                elif kind == "notice":
                    self.messages.appendleft(value)
        except queue.Empty:
            return self.status, list(self.messages)

    def close(self):
        self.worker.request("exit")
        for thread in (self.worker.thread, self.worker.telegram_thread, self.worker.reply_thread):
            thread.join()
