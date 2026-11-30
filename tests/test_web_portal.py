"""HTTP auth/chat and real gateway -> TFTP integration (no external services)."""

from __future__ import annotations

import io
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from tftp.web_upload import COOKIE, create_app, main, private_network
except ModuleNotFoundError as exc:
    if exc.name not in {"flask", "werkzeug"}:
        raise
    create_app = None

from tests.test_e2e import ServerHarness


@unittest.skipIf(create_app is None, 'Install web extras: pip install -e ".[web]"')
class WebTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.config = dict(TESTING=True, FILE_ROOT=base / "files", DATA_DIR=base / "data",
                           MAX_FILE_SIZE=1024, TFTP_TIMEOUT=1, TFTP_RETRIES=1)
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.store = self.app.extensions["web_store"]
        self.csrf = self.client.get("/api/session").json["csrf"]

    def post(self, path, body, *, client=None, csrf=None):
        return (client or self.client).post(path, json=body,
                                           headers={"X-CSRF-Token": csrf or self.csrf,
                                                    "Origin": "http://localhost"})

    def register(self, username="alice", client=None, csrf=None):
        response = self.post("/api/register", {"username": username, "password": "password123"},
                             client=client, csrf=csrf)
        self.assertEqual(response.status_code, 200, response.json)
        if client is None:
            self.csrf = response.json["csrf"]
        return response.json["csrf"]

    def test_page_and_assets(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"portal.js", response.data)
        for name in ["portal.js", "portal.css"]:
            with self.client.get("/web_static/" + name) as asset:
                self.assertEqual(asset.status_code, 200)
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])

    def test_guest_cannot_access_files_or_chat(self):
        for path in ["/api/files", "/api/files/hello.txt", "/api/messages", "/api/stream"]:
            self.assertEqual(self.client.get(path).status_code, 401)
        for path in ["/api/files", "/api/messages"]:
            self.assertEqual(self.post(path, {}).status_code, 401)

    def test_register_rotation_cookie_and_hash(self):
        old = self.client.get_cookie(COOKIE).value
        self.register()
        cookie = self.client.get_cookie(COOKIE)
        self.assertTrue(cookie.http_only)
        self.assertEqual(cookie.same_site, "Lax")
        self.assertNotEqual(cookie.value, old)
        self.assertIsNone(self.store.session(old))
        with self.store.connect() as db:
            password = db.execute("SELECT password_hash FROM users").fetchone()[0]
            tokens = [row[0] for row in db.execute("SELECT token_hash FROM sessions")]
        self.assertNotIn("password123", password)
        self.assertNotIn(cookie.value, tokens)
        self.assertEqual(self.client.get("/api/session").json["user"], "alice")

    def test_case_insensitive_duplicate(self):
        self.register()
        response = self.post("/api/register", {"username": "ALICE", "password": "password123"})
        self.assertEqual(response.status_code, 409)

    def test_registration_validation(self):
        for body in [{}, {"username": "ab", "password": "password123"},
                     {"username": "valid", "password": "short"},
                     {"username": [], "password": "password123"}, []]:
            with self.subTest(body=body):
                self.assertEqual(self.post("/api/register", body).status_code, 400)

    def test_login_logout_and_revocation(self):
        self.register()
        token = self.client.get_cookie(COOKIE).value
        self.csrf = self.post("/api/logout", {}).json["csrf"]
        self.assertIsNone(self.store.session(token))
        self.assertEqual(self.client.get("/api/files").status_code, 401)
        for username, password in [("alice", "wrongpass"), ("unknown", "password123")]:
            self.assertEqual(self.post("/api/login", dict(username=username, password=password))
                             .status_code, 401)
        response = self.post("/api/login", dict(username="ALICE", password="password123"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["user"], "alice")

    def test_session_expiry(self):
        self.register()
        with self.store.connect() as db:
            db.execute("UPDATE sessions SET expires=?", (time.time() - 1,))
        self.assertEqual(self.client.get("/api/messages").status_code, 401)
        session = self.client.get("/api/session").json
        self.assertIsNone(session["user"])
        self.assertNotEqual(session["csrf"], self.csrf)

    def test_csrf_and_origin(self):
        self.register()
        self.assertEqual(self.client.post("/api/messages", json={"body": "hello"}).status_code, 403)
        self.assertEqual(self.client.post("/api/logout", headers={"X-CSRF-Token": "bad"})
                         .status_code, 403)
        response = self.client.post("/api/messages", json={"body": "hello"},
                                    headers={"X-CSRF-Token": self.csrf,
                                             "Origin": "http://other.example"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post("/api/logout", headers={"X-CSRF-Token": "é"})
                         .status_code, 403)

    def test_network_and_spoofed_proxy(self):
        response = self.client.get("/", environ_overrides={"REMOTE_ADDR": "8.8.8.8"},
                                   headers={"X-Forwarded-For": "127.0.0.1"})
        self.assertEqual(response.status_code, 403)
        for network in ["0.0.0.0/0", "8.8.8.0/24", "::/0"]:
            with self.subTest(network=network), self.assertRaises(ValueError):
                private_network(network)
        for network in ["192.168.10.0/24", "10.0.0.0/8", "127.0.0.0/8", "fd12::/64"]:
            private_network(network)

    def test_unsafe_data_directory(self):
        with self.assertRaises(ValueError):
            create_app({**self.config, "DATA_DIR": self.config["FILE_ROOT"] / "secret"})

    def test_persistent_users_session_messages(self):
        self.register()
        self.post("/api/messages", {"body": "persisted"})
        token = self.client.get_cookie(COOKIE).value
        other = create_app(self.config).test_client()
        other.set_cookie(COOKIE, token)
        self.assertEqual(other.get("/api/session").json["user"], "alice")
        self.assertEqual(other.get("/api/messages").json["messages"][0]["body"], "persisted")

    def test_two_accounts_can_chat(self):
        self.register()
        other = self.app.test_client()
        other_csrf = other.get("/api/session").json["csrf"]
        other_csrf = self.register("bobby", client=other, csrf=other_csrf)
        first = self.post("/api/messages", {"body": "  Chào bạn <script>alert(1)</script>  "})
        self.assertEqual(first.status_code, 201)
        messages = other.get("/api/messages").json["messages"]
        self.assertEqual(messages[0]["username"], "alice")
        self.assertEqual(messages[0]["body"], "Chào bạn <script>alert(1)</script>")
        self.post("/api/messages", {"body": "Chào Alice"}, client=other, csrf=other_csrf)
        new = self.client.get(f"/api/messages?after={first.json['id']}").json["messages"]
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["username"], "bobby")

    def test_sse_stream_emits_messages_with_no_cache_headers(self):
        self.register()
        sent = self.post("/api/messages", {"body": "streamed hello"})
        self.assertEqual(sent.status_code, 201, sent.json)
        epoch = self.client.get("/api/messages").json["epoch"]
        captured = {}

        def read_chunk():
            response = self.client.get(
                f"/api/stream?after=0&epoch={epoch}", buffered=False)
            captured["response"] = response
            try:
                captured["chunk"] = next(iter(response.response))
            finally:
                response.close()

        worker = threading.Thread(target=read_chunk, daemon=True)
        worker.start()
        worker.join(2.0)
        self.assertFalse(worker.is_alive(), "SSE stream did not emit within 2s")
        response = captured["response"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/event-stream")
        self.assertEqual(response.headers["Cache-Control"], "no-cache")
        self.assertEqual(response.headers["X-Accel-Buffering"], "no")
        chunk = captured["chunk"]
        self.assertIsInstance(chunk, bytes)
        text = chunk.decode("utf-8")
        self.assertIn("event: messages", text)
        self.assertIn("streamed hello", text)
        self.assertIn("id: ", text)
        semaphore = self.app.config["CHAT_STREAM_SEMAPHORE"]
        self.assertTrue(semaphore.acquire(blocking=False))
        semaphore.release()

    def test_sse_stream_rejects_bad_cursors(self):
        self.register()
        for cursor in ["-1", "abc", "9" * 30]:
            self.assertEqual(
                self.client.get("/api/stream?after=" + cursor).status_code, 400)
        self.assertEqual(self.client.get("/api/stream?epoch=abc").status_code, 400)

    def test_login_attempts_are_audited_without_passwords(self):
        self.register()
        with self.assertLogs("tftp.web", level="INFO") as logs:
            failed = self.post("/api/login",
                               dict(username="alice", password="wrong-password-123"))
        self.assertEqual(failed.status_code, 401)
        output = "\n".join(logs.output)
        self.assertIn("audit event=login", output)
        self.assertIn("result=failed", output)
        self.assertIn("user=alice", output)
        self.assertIn("rid=", output)
        self.assertIn("ip=127.0.0.1", output)
        self.assertNotIn("wrong-password-123", output)

        with self.assertLogs("tftp.web", level="INFO") as logs:
            success = self.post("/api/login",
                                dict(username="alice", password="password123"))
        self.assertEqual(success.status_code, 200, success.json)
        output = "\n".join(logs.output)
        self.assertIn("audit event=login", output)
        self.assertIn("result=ok", output)
        self.assertIn("user=alice", output)
        self.assertNotIn("password123", output)

    def test_chat_validation_limits_and_cursor(self):
        self.register()
        for body in [{"body": " "}, {"body": "a" * 2001}, {"body": 1}, []]:
            self.assertEqual(self.post("/api/messages", body).status_code, 400)
        for cursor in ["-1", "abc", "9" * 30]:
            self.assertEqual(self.client.get("/api/messages?after=" + cursor).status_code, 400)
        for _ in range(30):
            self.assertEqual(self.post("/api/messages", {"body": "hello"}).status_code, 201)
        self.assertEqual(self.post("/api/messages", {"body": "blocked"}).status_code, 429)
        self.assertEqual(self.client.get("/api/messages?after=0").json["messages"][0]["id"], 1)

    def test_chat_backlog_pagination(self):
        self.register()
        user_id = self.store.session(self.client.get_cookie(COOKIE).value)["user_id"]
        with self.store.connect() as db:
            db.executemany("INSERT INTO messages (user_id, body, created) VALUES (?, ?, ?)",
                           [(user_id, str(i), time.time()) for i in range(160)])
        initial = self.client.get("/api/messages").json["messages"]
        self.assertEqual(len(initial), 50)
        self.assertEqual(initial[0]["id"], 111)
        page = self.client.get("/api/messages?after=0").json["messages"]
        self.assertEqual(len(page), 100)
        self.assertEqual(page[-1]["id"], 100)

    def test_login_and_registration_rate_limits(self):
        for _ in range(10):
            self.assertEqual(self.post("/api/login", dict(username="nobody", password="badpass123"))
                             .status_code, 401)
        self.assertEqual(self.post("/api/login", {}).status_code, 429)
        for _ in range(5):
            self.post("/api/register", {})
        self.assertEqual(self.post("/api/register", {}).status_code, 429)
        with self.store.connect() as db:
            db.execute("UPDATE limits SET started=?", (time.time() - 65,))
        self.assertEqual(self.post("/api/login", {}).status_code, 401)

    def test_file_list_and_path_restrictions(self):
        self.register()
        root = self.config["FILE_ROOT"]
        (root / "hello.txt").write_bytes(b"hello")
        (root / "subdir").mkdir()
        listing = self.client.get("/api/files").json["files"]
        self.assertEqual([file["name"] for file in listing], ["hello.txt"])
        for name in ["..", "CON", "a:b", "foo%5Cbar", "trailing."]:
            self.assertEqual(self.client.get("/api/files/" + name).status_code, 400)
        self.assertEqual(self.client.get("/api/files/missing.txt").status_code, 404)

    def test_symlink_not_listed_or_downloaded(self):
        self.register()
        target = Path(self.temp.name) / "secret.txt"
        target.write_text("secret")
        link = self.config["FILE_ROOT"] / "linked.txt"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("OS does not allow creating symlinks")
        self.assertEqual(self.client.get("/api/files").json["files"], [])
        self.assertEqual(self.client.get("/api/files/linked.txt").status_code, 400)

    def test_real_tftp_upload_download_and_empty(self):
        self.register()
        with ServerHarness({"hello.txt": b"hello", "empty.bin": b""},
                           allow_overwrite=False) as server:
            token = self.client.get_cookie(COOKIE).value
            self.app = create_app({**self.config, "FILE_ROOT": server.root,
                                   "TFTP_PORT": server.port})
            self.client = self.app.test_client()
            self.client.set_cookie(COOKIE, token)
            for name, expected in [("hello.txt", b"hello"), ("empty.bin", b"")]:
                response = self.client.get("/api/files/" + name)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, expected)
                self.assertIn("attachment", response.headers["Content-Disposition"])
                response.close()
            response = self.client.post(
                "/api/files", data={"file": (io.BytesIO(b"uploaded"), "up.txt")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(response.status_code, 201, response.json)
            self.assertEqual(server.read("up.txt"), b"uploaded")
            server.server.wait_for_idle()
            self.assertIn("up.txt", [item["name"] for item in
                                     self.client.get("/api/files").json["files"]])
            duplicate = self.client.post(
                "/api/files", data={"file": (io.BytesIO(b"replacement"), "up.txt")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(duplicate.status_code, 201, duplicate.json)
            self.assertTrue(duplicate.json["renamed"])
            self.assertEqual(duplicate.json["filename"], "up (2).txt")
            self.assertEqual(server.read("up.txt"), b"uploaded")
            self.assertEqual(server.read("up (2).txt"), b"replacement")
            vietnamese = self.client.post(
                "/api/files", data={"file": (io.BytesIO(b"vietnamese name"), "Đề tài.txt")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(vietnamese.status_code, 201, vietnamese.json)
            self.assertEqual(vietnamese.json["filename"], "De_tai.txt")
            self.assertEqual(server.read("De_tai.txt"), b"vietnamese name")
            with self.client.get("/api/files/De_tai.txt") as downloaded:
                self.assertEqual(downloaded.data, b"vietnamese name")
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_download_cleanup_when_closed_before_consuming(self):
        self.register()
        (self.config["FILE_ROOT"] / "data.txt").write_bytes(b"x")

        def download(remote, local, **kwargs):
            Path(local).write_bytes(b"payload")

        with patch("tftp.web_upload.TftpClient.download", side_effect=download):
            for _ in range(6):
                response = self.client.get("/api/files/data.txt", buffered=False)
                self.assertEqual(response.status_code, 200)
                response.close()
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_slow_downloads_do_not_hold_transfer_slots(self):
        # Trước đây slot chỉ được nhả trong `call_on_close`, nên 4 client đọc
        # chậm (read(1)/s) giữ hết slot và mọi người khác nhận 503 dù TFTP
        # đã truyền xong. Slot giờ chỉ tính pha TFTP, không tính pha stream.
        self.register()
        (self.config["FILE_ROOT"] / "data.txt").write_bytes(b"x")

        def download(remote, local, **kwargs):
            Path(local).write_bytes(b"payload")

        with patch("tftp.web_upload.TftpClient.download", side_effect=download):
            responses = []
            try:
                for _ in range(4):
                    responses.append(self.client.get("/api/files/data.txt", buffered=False))
                    self.assertEqual(responses[-1].status_code, 200)
                extra = self.client.get("/api/files/data.txt", buffered=False)
                self.assertEqual(extra.status_code, 200)
                extra.close()
            finally:
                for response in responses:
                    response.close()
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_download_temporary_directory_failure_releases_capacity(self):
        self.register()
        (self.config["FILE_ROOT"] / "data.txt").write_bytes(b"x")
        with patch("tftp.web_upload.tempfile.TemporaryDirectory", side_effect=OSError("disk full")):
            with self.assertLogs("tftp.web", level="ERROR"):
                for _ in range(5):
                    self.assertEqual(self.client.get("/api/files/data.txt").status_code, 502)

    def test_small_json_body_limit(self):
        self.register()
        response = self.post("/api/messages", {"body": "x" * 20000})
        self.assertEqual(response.status_code, 413)

    def test_mocked_symlink_is_hidden_even_without_os_privilege(self):
        self.register()
        (self.config["FILE_ROOT"] / "linked.txt").write_text("secret")
        with patch("tftp.web_upload.Path.is_symlink", return_value=True):
            self.assertEqual(self.client.get("/api/files").json["files"], [])
            self.assertEqual(self.client.get("/api/files/linked.txt").status_code, 400)

    def test_transfer_size_limits_and_cleanup(self):
        self.register()
        (self.config["FILE_ROOT"] / "large.txt").write_bytes(b"x" * 1025)
        self.assertEqual(self.client.get("/api/files/large.txt").status_code, 413)
        (self.config["FILE_ROOT"] / "large.txt").write_bytes(b"x")

        def too_large(remote, local, *, progress):
            Path(local).write_bytes(b"x" * 1025)
            progress(1025, 1025)

        with patch("tftp.web_upload.TftpClient.download", side_effect=too_large):
            self.assertEqual(self.client.get("/api/files/large.txt").status_code, 413)
        for payload in [b"x" * 1025, b"x" * 70000]:
            response = self.client.post(
                "/api/files", data={"file": (io.BytesIO(payload), "large.txt")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(response.status_code, 413)
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_five_mib_binary_upload_survives_crlf_at_parser_chunk_edges(self):
        self.register()
        self.app.config.update(MAX_FILE_SIZE=5 * 1024 * 1024,
                               MAX_CONTENT_LENGTH=5 * 1024 * 1024 + 64 * 1024)
        boundary = "regression-upload-boundary"
        prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                  'filename="photo.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode()
        ending = f"\r\n--{boundary}--\r\n".encode()
        for retained in (b"\r", b"\n", b"\r\n"):
            with self.subTest(retained=retained):
                payload = bytearray(b"x" * (5 * 1024 * 1024))
                offset = 64 * 1024 - len(prefix) - len(retained)
                payload[offset:offset + len(retained)] = retained
                body = prefix + payload + ending

                def forward(local, remote, expected=payload):
                    self.assertEqual(remote, "photo.jpg")
                    self.assertEqual(Path(local).read_bytes(), expected)

                with patch("tftp.web_upload.TftpClient.upload", side_effect=forward) as transfer:
                    response = self.client.post(
                        "/api/files", data=body,
                        content_type=f"multipart/form-data; boundary={boundary}",
                        headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
                self.assertEqual(response.status_code, 201, response.json)
                self.assertEqual(response.json["size"], len(payload))
                transfer.assert_called_once()
                self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_five_mib_upload_reaches_real_tftp_server(self):
        self.register()
        # A newline at every possible 64 KiB chunk edge exercises the binary
        # decoder carry-over regardless of the multipart header length.
        payload = b"\r\n" * (5 * 1024 * 1024 // 2)
        with ServerHarness() as server:
            token = self.client.get_cookie(COOKIE).value
            app = create_app({**self.config, "FILE_ROOT": server.root, "TFTP_PORT": server.port,
                              "MAX_FILE_SIZE": 6 * 1024 * 1024})
            client = app.test_client()
            client.set_cookie(COOKIE, token)
            response = client.post(
                "/api/files", data={"file": (io.BytesIO(payload), "photo.jpg")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(response.status_code, 201, response.json)
            self.assertEqual(server.read("photo.jpg"), payload)
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_file_limit_still_rejects_one_byte_over_five_mib(self):
        self.register()
        self.app.config.update(MAX_FILE_SIZE=5 * 1024 * 1024,
                               MAX_CONTENT_LENGTH=5 * 1024 * 1024 + 64 * 1024)
        with patch("tftp.web_upload.TftpClient.upload") as transfer:
            response = self.client.post(
                "/api/files", data={"file": (io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "big.jpg")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
        self.assertEqual(response.status_code, 413)
        transfer.assert_not_called()
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_large_multipart_text_field_is_still_bounded(self):
        self.register()
        self.app.config.update(MAX_FILE_SIZE=5 * 1024 * 1024,
                               MAX_CONTENT_LENGTH=5 * 1024 * 1024 + 64 * 1024)
        with patch("tftp.web_upload.TftpClient.upload") as transfer:
            response = self.client.post(
                "/api/files", data={"note": "x" * (512 * 1024 + 1),
                                    "file": (io.BytesIO(b"ok"), "small.jpg")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
        self.assertEqual(response.status_code, 413)
        transfer.assert_not_called()

    def test_tftp_failure_is_reported_and_cleaned(self):
        self.register()
        (self.config["FILE_ROOT"] / "hello.txt").write_bytes(b"hello")
        from tftp.tftp_errors import TftpTimeout
        with patch("tftp.web_upload.TftpClient.download", side_effect=TftpTimeout()):
            with self.assertLogs("tftp.web", level="ERROR"):
                response = self.client.get("/api/files/hello.txt")
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(self.temp.name, response.get_data(as_text=True))
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_upload_validation(self):
        self.register()
        self.assertEqual(self.post("/api/files", {}).status_code, 400)
        for name in ["../escape.txt", "CON", "C:\\file.txt"]:
            response = self.client.post("/api/files", data={"file": (io.BytesIO(b"x"), name)},
                                        headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
            self.assertEqual(response.status_code, 400)

    def test_upload_closed_udp_port_reports_server_start_instructions(self):
        self.register()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.app.config.update(TFTP_PORT=port)
        with self.assertLogs("tftp.web", level="ERROR"):
            response = self.client.post(
                "/api/files", data={"file": (io.BytesIO(b"real network failure"), "probe.txt")},
                headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
        self.assertEqual(response.status_code, 504, response.json)
        self.assertIn(f"127.0.0.1:{port}", response.json["error"])
        self.assertIn("Khởi động server", response.json["error"])
        self.assertNotIn(self.temp.name, response.json["error"])
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_upload_network_reset_is_not_reported_as_file_error(self):
        self.register()
        with patch("tftp.web_upload.TftpClient.upload", side_effect=ConnectionResetError(10054)):
            with self.assertLogs("tftp.web", level="ERROR"):
                response = self.client.post(
                    "/api/files", data={"file": (io.BytesIO(b"data"), "probe.txt")},
                    headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"})
        self.assertEqual(response.status_code, 504)
        self.assertIn("127.0.0.1:6969", response.json["error"])
        self.assertEqual(list((self.config["DATA_DIR"] / "temporary").iterdir()), [])

    def test_cli_rejects_public_wildcard_and_missing_allowlist(self):
        for args in [["--host", "0.0.0.0"], ["--host", "8.8.8.8"],
                     ["--host", "192.168.10.10"], ["--max-file-size", "0"],
                     ["--tftp-server", "[::1]:70000"],
                     ["--trusted-proxy", "0.0.0.0/0"]]:
            with self.subTest(args=args), patch("sys.stderr", new=io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    main(args)
                self.assertEqual(exc.exception.code, 2)

    def test_database_error_hides_details(self):
        with patch.object(self.store, "session", side_effect=sqlite3.OperationalError("secret")):
            with self.assertLogs("tftp.web", level="ERROR"):
                response = self.client.get("/api/session")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"secret", response.data)


if __name__ == "__main__":
    unittest.main()
