"""Run the supported Codex device login without collecting account passwords."""

import re
import subprocess
import threading

import mailbot
from mailbot_codex import codex_environment


DEVICE_URL = "https://auth.openai.com/codex/device"
DEVICE_CODE = re.compile(r"\b[A-Z0-9]{4,6}-[A-Z0-9]{4,6}\b")
ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


class DeviceLogin:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.code = ""
        self.status = ""

    def start(self):
        with self.lock:
            if self.process is not None:
                return
            codex = mailbot.find_codex()
            if not codex:
                raise ValueError("Codex CLI를 찾지 못했습니다.")
            self.code = ""
            self.status = "기기 코드를 요청하는 중입니다."
            self.process = subprocess.Popen(
                [codex, "login", "--device-auth"], env=codex_environment(),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            )
            threading.Thread(target=self.collect, args=(self.process,), daemon=True).start()

    def collect(self, process):
        timeout = threading.Timer(15 * 60, process.kill)
        timeout.start()
        try:
            with process.stdout as lines:
                for line in lines:
                    match = DEVICE_CODE.search(ANSI.sub("", line))
                    if match:
                        with self.lock:
                            self.code = match[0]
                            self.status = "ChatGPT에서 기기 코드를 입력하세요."
            process.wait()
        finally:
            timeout.cancel()
            with self.lock:
                self.process = None
                self.code = ""
                self.status = ("Codex 연결이 완료됐습니다." if process.returncode == 0 else
                               "Codex 연결에 실패했습니다. ChatGPT 설정에서 기기 코드 로그인을 확인하세요.")

    def snapshot(self):
        with self.lock:
            return {"active": self.process is not None, "url": DEVICE_URL, "code": self.code, "status": self.status}

    def close(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
