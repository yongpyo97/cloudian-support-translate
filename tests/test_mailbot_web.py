import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    from cryptography.fernet import Fernet
    from mailbot_imap import ImapLoginError
    from mailbot_service import BotService, service_lock
    from mailbot_web import LogBuffer, create_app
    from mailbot_web_codex import DeviceLogin
    from mailbot_web_settings import Settings
except ImportError as error:
    if error.name not in {"fcntl", "cryptography", "flask", "waitress"}:
        raise
    WEB_AVAILABLE = False
else:
    WEB_AVAILABLE = True


@unittest.skipUnless(WEB_AVAILABLE, "Linux requirements are not installed")
class WebTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Settings(Path(temporary.name) / "settings.json", Fernet.generate_key())
        service = BotService(self.store.path)
        self.addCleanup(service.close)
        self.service = service
        self.password = "an-ephemeral-test-password"
        application, _ = create_app(self.store, service, DeviceLogin(), LogBuffer(), password=self.password,
                                    session_key=b"temporary-key", secure=False, hosts=["localhost"])
        application.testing = True
        self.client = application.test_client()

    def csrf(self, path="/"):
        page = self.client.get(path)
        return re.search(rb'name="csrf" value="([^"]+)', page.data)[1].decode()

    def signin(self):
        response = self.client.post("/login", data={"csrf": self.csrf("/login"), "password": self.password})
        self.assertEqual(response.status_code, 302)
        return self.csrf()

    def test_auth_and_settings_round_trip(self):
        self.assertEqual(self.client.get("/").location, "/login")
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.post("/login", data={"password": self.password}).status_code, 403)
        csrf = self.signin()
        changed = self.client.post("/settings/appearance", data={
            "csrf": csrf, "ui_theme": "dark", "company_name": "Support",
        }, follow_redirects=True)
        self.assertIn(b'data-theme="dark"', changed.data)
        self.assertEqual(self.store.read()["company_name"], "Support")
        self.assertEqual(self.client.post("/logout", data={"csrf": csrf}).status_code, 302)
        self.assertEqual(self.client.get("/").location, "/login")

    def test_account_and_telegram_credentials_are_saved_and_redacted(self):
        csrf = self.signin()
        account = {"csrf": csrf, "action": "save", "imap_user": "test@example.com", "imap_host": "imap.example.com",
                   "imap_port": "993", "mailbox": "INBOX", "smtp_host": "smtp.example.com", "smtp_port": "465",
                   "password": "an-imap-password"}
        with patch("mailbot.verify_imap_account") as imap, patch("mailbot_reply.verify_smtp") as smtp:
            self.assertEqual(self.client.post("/accounts/0", data=account).status_code, 302)
            imap.assert_called_once()
            smtp.assert_called_once()
        saved = self.store.read()["accounts"][0]
        self.assertEqual(self.store.password(saved), account["password"])
        self.assertNotIn(account["password"], self.store.path.read_text())
        token = "123456789:sensitive-test-token"
        telegram = {"csrf": csrf, "token": token, "telegram_chat_mode": "private", "telegram_private_chat_id": "101"}
        with patch("mailbot_web_settings.mailbot.telegram", side_effect=[{}, {"type": "private", "id": 101}]):
            self.assertEqual(self.client.post("/settings/telegram", data=telegram).status_code, 302)
        self.assertEqual(self.store.token(self.store.read()), token)
        self.assertNotIn(token.encode(), self.client.get("/").data)

    def test_imap_rejection_renders_account_form_without_saving_password(self):
        csrf = self.signin()
        account = {"csrf": csrf, "action": "save", "imap_user": "test@example.com", "imap_host": "imap.example.com",
                   "imap_port": "993", "mailbox": "INBOX", "password": "unsaved-imap-password"}
        with patch("mailbot.verify_imap_account", side_effect=ImapLoginError("remote response")):
            response = self.client.post("/accounts/0", data=account)
        self.assertEqual(response.status_code, 422)
        self.assertIn("IMAP 로그인을 거부했습니다".encode(), response.data)
        self.assertNotIn(account["password"].encode(), response.data)
        self.assertNotIn(b"remote response", response.data)
        self.assertEqual(self.store.read()["accounts"], [])

    def test_data_volume_has_one_worker_owner(self):
        with service_lock(self.store.path):
            with self.assertRaises(RuntimeError), service_lock(self.store.path):
                self.fail("The second owner acquired the lock")


if __name__ == "__main__":
    unittest.main()
