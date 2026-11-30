"""Test chốt an toàn repo public — gọi lại bộ luật trong `tools/privacy_guard.py`.

Bộ luật thật nằm ở `tools/privacy_guard.py` để dùng được cả từ pre-commit hook
lẫn từ CI; file này chỉ kiểm tra rằng repo hiện tại sạch và các luật hoạt động.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import privacy_guard as guard


class TestRepoIsClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if guard.tracked_files() is None:
            raise unittest.SkipTest("không chạy được git ls-files (bản đóng gói?)")

    def test_no_sensitive_files_or_secrets_tracked(self):
        findings = guard.scan()
        self.assertEqual([str(item) for item in findings], [],
                         "repo public không được track dữ liệu nhạy cảm")

    def test_gitignore_keeps_protective_rules(self):
        self.assertEqual([str(item) for item in guard.check_gitignore()], [],
                         "thiếu quy tắc .gitignore")

    def test_no_oversized_tracked_file(self):
        files = guard.tracked_files() or []
        self.assertEqual([str(item) for item in guard.check_sizes(files)], [])


class TestRulesDetectProblems(unittest.TestCase):
    def test_forbidden_report_and_slide_paths(self):
        bad = ["report_build/frontmatter.py", "Nhom11-TFTP.pptx",
               "make_report_pptx.py", "deploy/wireguard/generated/wg-server.conf",
               "web-data/portal.sqlite3", "files/tieu_luan.docx", "deploy/.env"]
        found = {item.path for item in guard.check_paths(bad)}
        self.assertEqual(found, set(bad))

    def test_sample_files_are_allowed(self):
        allowed = ["files/empty.dat", "files/hello.txt", "files/sample.bin",
                   "tftp/tftp_server.py", "docs/web-api.md"]
        self.assertEqual(guard.check_paths(allowed), [])

    def test_private_key_patterns(self):
        rsa = "-----BEGIN RSA " + "PRIVATE KEY-----"
        wireguard = "PrivateKey = " + "uGrOFeBmanj+W6XUoYhI/Vc7CP9RhJIeTSqsos/l60I="
        for sample in (rsa, wireguard):
            with self.subTest(sample=sample[:24]):
                self.assertTrue(any(pattern.search(sample) for pattern in guard.SECRET_PATTERNS))

    def test_local_windows_path_is_detected(self):
        self.assertTrue(guard.LOCAL_PATH.search(r"C:\Users\svc-tftp\project\file.py"))
        self.assertIsNone(guard.LOCAL_PATH.search("C:\\Program Files\\app"))

    def test_scan_is_empty_when_git_is_unavailable(self):
        with mock.patch.object(guard, "tracked_files", return_value=None):
            self.assertEqual(guard.scan(), [])

    def test_cli_returns_zero_for_clean_repo(self):
        with mock.patch.object(guard, "scan", return_value=[]), \
                mock.patch.object(guard, "tracked_files", return_value=["a.py"]):
            self.assertEqual(guard.main([]), 0)

    def test_cli_returns_one_when_findings(self):
        with mock.patch.object(guard, "scan", return_value=[guard.Finding("x", "test")]):
            self.assertEqual(guard.main([]), 1)


if __name__ == "__main__":
    unittest.main()
