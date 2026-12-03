import re
from types import SimpleNamespace
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import jwt
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives.asymmetric import rsa
    from mailbot_imap import ImapLoginError
    from mailbot_service import BotService, service_lock
    from mailbot_web import LogBuffer, create_app
    from mailbot_web_access import CloudflareAccess
    from mailbot_web_codex import CodexConnections, DeviceLogin
    from mailbot_web_settings import Settings
except ImportError as error:
    if error.name not in {"fcntl", "cryptography", "flask", "waitress", "jwt"}:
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
        self.legacy_home = Path(temporary.name) / "legacy"
        self.legacy_home.mkdir()
        self.connections = CodexConnections(self.store.path.with_suffix(".codex.sqlite3"), self.store.vault,
                                            self.legacy_home)
        application, _ = create_app(self.store, service, DeviceLogin(self.connections), LogBuffer(), password=self.password,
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

    def test_encrypted_web_connection_and_targeted_disconnect(self):
        csrf = self.signin()
        legacy = self.legacy_home / "auth.json"
        legacy.write_bytes(b"legacy-auth")
        initial = b'{"tokens":{"access_token":"test-web-credential"}}'
        first = self.connections.add("Web connection", initial)
        second = self.connections.add("Another web connection", initial)
        self.assertEqual(self.connections.selected(self.store.read()), "legacy")
        self.assertNotIn(b"test-web-credential", self.connections.database.read_bytes())
        with self.connections.environment(first) as environment:
            home = Path(environment["CODEX_HOME"])
            self.assertEqual((home / "auth.json").read_bytes(), initial)
            (home / "auth.json").write_bytes(b'{"tokens":{"access_token":"refreshed-test-web-credential"}}')
        self.assertFalse(home.exists())
        with self.connections.environment(first) as environment:
            self.assertIn(b"refreshed-test-web-credential", (Path(environment["CODEX_HOME"]) / "auth.json").read_bytes())
        self.assertNotIn(b"refreshed-test-web-credential", self.connections.database.read_bytes())
        self.assertIn(b"Web connection", self.client.get("/").data)
        self.assertEqual(self.client.post("/codex/disconnect", data={"csrf": csrf, "connection": first}).status_code, 400)
        removed = self.client.post("/codex/disconnect", data={"csrf": csrf, "connection": first, "confirm": "1"})
        self.assertEqual(removed.status_code, 302)
        self.assertNotIn(first, dict(self.connections.list()))
        self.assertIn(second, dict(self.connections.list()))
        self.assertEqual(legacy.read_bytes(), b"legacy-auth")

    def test_device_login_saves_in_web_vault(self):
        stub = self.store.path.with_name("test-codex")
        stub.write_text(
            "#!" + sys.executable + "\n"
            "import os\n"
            "from pathlib import Path\n"
            "home = Path(os.environ['CODEX_HOME'])\n"
            "home.joinpath('auth.json').write_text("
            "'{\"tokens\":{\"access_token\":\"temporary-device-credential\"}}')\n"
        )
        stub.chmod(0o700)
        device = DeviceLogin(self.connections)
        with patch("mailbot.find_codex", return_value=str(stub)):
            device.start("Device account")
        deadline = time.monotonic() + 3
        while device.snapshot()["active"] and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(device.snapshot()["active"])
        [(connection, label)] = self.connections.list()
        self.assertEqual(label, "Device account")
        self.assertFalse((self.legacy_home / "auth.json").exists())
        self.assertNotIn(b"temporary-device-credential", self.connections.database.read_bytes())
        with self.connections.environment(connection) as environment:
            self.assertIn(b"temporary-device-credential", (Path(environment["CODEX_HOME"]) / "auth.json").read_bytes())

    def test_disconnect_active_connection_pauses_worker(self):
        csrf = self.signin()
        connection = self.connections.add("Active", b'{"tokens":{"access_token":"temporary"}}')
        self.store.write({"accounts": [], "codex_connection": connection})
        response = self.client.post("/codex/disconnect", data={"csrf": csrf, "connection": connection, "confirm": "1"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.store.read()["web_paused"])
        self.assertEqual(self.store.read()["codex_connection"], "")

    def test_access_mode_requires_valid_application_token_and_keeps_csrf(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        audience = "2" * 64
        access = CloudflareAccess("test-tenant", audience)
        application, _ = create_app(self.store, self.service, DeviceLogin(self.connections), LogBuffer(),
                                    password=None, session_key=b"access-session", secure=False, access=access)
        client = application.test_client()
        now = int(time.time())
        claims = {"sub": "admin", "email": "admin@example.invalid", "iat": now,
                  "exp": now + 60, "iss": access.issuer, "aud": [audience]}

        def headers(**overrides):
            token = jwt.encode(claims | overrides, key, algorithm="RS256", headers={"kid": "test"})
            return {"Cf-Access-Jwt-Assertion": token}

        with patch.object(access.keys, "get_signing_key_from_jwt", return_value=SimpleNamespace(key=key.public_key())):
            self.assertEqual(client.get("/healthz").status_code, 200)
            self.assertEqual(client.get("/").status_code, 403)
            self.assertEqual(client.get("/", headers={"Cf-Access-Authenticated-User-Email": claims["email"]}).status_code, 403)
            self.assertEqual(client.get("/", headers=headers(aud=["3"*64])).status_code, 403)
            self.assertEqual(client.get("/", headers=headers(exp=now-1)).status_code, 403)
            valid = headers()
            self.assertEqual(client.get("/login", headers=valid).location, "/")
            dashboard = client.get("/", headers=valid)
            self.assertEqual(dashboard.status_code, 200)
            self.assertNotIn("관리자 비밀번호".encode(), dashboard.data)
            self.assertEqual(client.get("/").status_code, 403)
            fields = {"ui_theme": "dark", "company_name": "Support"}
            self.assertEqual(client.post("/settings/appearance", headers=valid, data=fields).status_code, 403)
            fields["csrf"] = re.search(rb'name="csrf" value="([^"]+)', dashboard.data)[1].decode()
            self.assertEqual(client.post("/settings/appearance", headers=valid, data=fields).status_code, 302)
            other = headers(sub="another-admin")
            self.assertEqual(client.post("/settings/appearance", headers=other, data=fields).status_code, 403)

    def test_data_volume_has_one_worker_owner(self):
        with service_lock(self.store.path):
            with self.assertRaises(RuntimeError), service_lock(self.store.path):
                self.fail("The second owner acquired the lock")


if __name__ == "__main__":
    unittest.main()
