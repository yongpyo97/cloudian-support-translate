"""Validate web settings and keep Linux secrets out of Windows exports."""

import json
import re
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

import mailbot
import mailbot_reply
from mailbot_gui_worker import account_key


class Settings:
    def __init__(self, path, vault_key):
        self.path = Path(path)
        self.vault = Fernet(vault_key)

    def read(self):
        if not self.path.exists():
            return {"accounts": []}
        with self.path.open(encoding="utf-8") as file:
            settings = json.load(file)
        if "accounts" not in settings:
            settings["accounts"] = mailbot.imap_accounts(settings)
        return settings

    def write(self, settings):
        mailbot.save_accounts(self.path, settings, settings["accounts"])

    def seal(self, plaintext):
        return self.vault.encrypt(plaintext.encode()).decode("ascii")

    def unseal(self, encrypted, message):
        try:
            return self.vault.decrypt(encrypted.encode("ascii")).decode()
        except (InvalidToken, ValueError, AttributeError):
            raise ValueError(message) from None

    def password(self, account):
        return self.unseal(account.get("linux_password", ""),
                           f"{account['imap_user']} 계정의 비밀번호를 입력하세요.")

    def token(self, settings):
        return self.unseal(settings.get("linux_token", ""), "텔레그램 봇 토큰을 입력하세요.")


def account_from_form(form, previous):
    fields = ("imap_host", "imap_user", "imap_port", "mailbox", "smtp_host", "smtp_port", "translation_prompt")
    account = {field: form.get(field, "").strip() for field in fields}
    for field in ("imap_host", "smtp_host"):
        if account[field] and not re.fullmatch(r"[A-Za-z0-9.-]+", account[field]):
            raise ValueError("서버 주소를 확인하세요.")
    account = mailbot.imap_accounts({"accounts": [account]})[0]
    if previous:
        account.update({key: previous[key] for key in ("linux_password",) if key in previous})
    return account


def telegram_from_form(form, previous):
    mode = form.get("telegram_chat_mode", "")
    if mode not in ("group", "private"):
        raise ValueError("채팅 종류를 선택하세요.")
    group = form.get("telegram_group_chat_id", "").strip()
    private = form.get("telegram_private_chat_id", "").strip()
    if group and (not re.fullmatch(r"-[0-9]+", group) or int(group) == 0):
        raise ValueError("그룹 Chat ID는 음수입니다.")
    if private and (not re.fullmatch(r"[0-9]+", private) or int(private) == 0):
        raise ValueError("개인 Chat ID는 양수입니다.")
    chat = int(group or 0) if mode == "group" else int(private or 0)
    if not chat:
        raise ValueError("Telegram Chat ID를 입력하세요.")
    old_chat = previous.get("telegram_chat_id")
    updated = {
        "telegram_chat_mode": mode, "telegram_chat_id": chat,
        "telegram_group_chat_id": group, "telegram_private_chat_id": private,
        "reply_allowed_users": mailbot_reply.parse_reply_users(
            [*form.getlist("known_users"), *mailbot_reply.parse_reply_users(form.get("reply_allowed_users", ""))]
        ) if mode == "group" else [],
    }
    if old_chat and str(old_chat) != str(chat):
        updated["previous_telegram_chat_id"] = old_chat
    return updated


def check_telegram(token, chat, mode):
    mailbot.telegram(token, "getMe")
    result = mailbot.telegram(token, "getChat", chat_id=chat)
    expected = {"group", "supergroup"} if mode == "group" else {"private"}
    if result.get("type") not in expected:
        raise ValueError("텔레그램 채팅 종류와 Chat ID를 확인하세요.")
    return result


def runtime_settings(settings):
    accounts = mailbot.imap_accounts(settings)
    saved = {account_key(account): account for account in settings["accounts"]}
    # The existing normalizer intentionally omits platform-specific secret fields.
    passwords = {account_key(account): saved[account_key(account)] for account in accounts}
    return settings | mailbot.runtime_options(settings), passwords
