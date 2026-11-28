"""Rà soát repo trước khi commit lên GitHub.

Repo này public, nên mỗi lần commit cần chắc chắn không có: báo cáo/slide có họ
tên, khoá riêng, cấu hình bí mật, dữ liệu người dùng hay file quá nặng.

Dùng trực tiếp:

    python -m tools.privacy_guard          # chặn commit nếu có vi phạm
    python -m tools.privacy_guard --all    # kèm cảnh báo về email commit

Hoặc cài làm pre-commit hook (một lần):

    git config core.hooksPath .githooks

``tests/test_privacy.py`` gọi lại :func:`scan` nên CI cũng chạy cùng bộ luật.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# File lớn hơn mức này không nên nằm trong git (đã có file mẫu nhỏ hơn nhiều).
MAX_TRACKED_BYTES = 2 * 1024 * 1024

# Hai file này chứa chính các mẫu regex bên dưới nên phải bỏ qua khi quét nội dung.
SELF_PATHS = frozenset({"tools/privacy_guard.py", "tests/test_privacy.py"})

# Đường dẫn không bao giờ được track (so khớp trên tên đã chuẩn hoá, dùng '/').
FORBIDDEN_PATHS: tuple[tuple[str, str], ...] = (
    (r"^report_build/", "thư mục báo cáo"),
    (r"^deck_build/", "thư mục slide"),
    (r"^make_(?:report|contributions)_pptx\.py$", "script dựng báo cáo"),
    (r"^build_deck\.py$", "script dựng slide"),
    (r"^deploy/wireguard/generated/", "khoá WireGuard sinh tự động"),
    (r"^web-data/", "dữ liệu người dùng (tài khoản, chat)"),
    (r"\.(?:docx?|pptx?|xlsx?|pdf|odt|odp|ods|rtf|msi)$", "tài liệu/binary không thuộc mã nguồn"),
    (r"(?:^|/)\.env$", "tệp biến môi trường"),
    (r"\.(?:key|pem|p12|pfx|kdbx)$", "khoá/chứng chỉ"),
    (r"(?:^|/)id_(?:rsa|ed25519|ecdsa)(?:\.pub)?$", "khoá SSH"),
    # files/ chỉ giữ đúng ba file mẫu; mọi thứ khác là dữ liệu người dùng.
    (r"^files/(?!empty\.dat$|hello\.txt$|sample\.bin$)", "dữ liệu người dùng trong files/"),
)

# Nội dung cho thấy một khoá riêng bị commit nhầm.
SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?:PrivateKey|PresharedKey)\s*=\s*[A-Za-z0-9+/]{40,}={0,2}"),
    re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)

# Đường dẫn tuyệt đối trên máy cá nhân làm lộ tên tài khoản Windows.
LOCAL_PATH = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}[A-Za-z0-9._-]+")

# Các quy tắc .gitignore phải còn để lớp bảo vệ không bị xoá nhầm.
REQUIRED_IGNORE = (
    "report_build/",
    "deck_build/",
    "build_deck.py",
    "make_report_pptx.py",
    "make_contributions_pptx.py",
    "*.docx",
    "*.pptx",
    "*.pdf",
    "~$*",
    "deploy/wireguard/generated/",
    "web-data/",
    "files/*",
)

NOREPLY = "users.noreply.github.com"


@dataclass(frozen=True)
class Finding:
    """Một vấn đề phát hiện trong repo."""

    path: str
    rule: str
    detail: str = ""

    def __str__(self) -> str:
        suffix = f" — {self.detail}" if self.detail else ""
        return f"{self.path}: {self.rule}{suffix}"


def tracked_files() -> list[str] | None:
    """Tên các file trong index; None nếu không có git (bản sdist/wheel)."""
    git = shutil.which("git")
    if git is None:
        return None
    try:
        result = subprocess.run(
            [git, "ls-files", "-z"],
            cwd=REPO,
            capture_output=True,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return [name for name in result.stdout.decode("utf-8", "replace").split("\0") if name]


def read_text(path: Path) -> str | None:
    """Nội dung file nếu là text; None với file nhị phân hoặc không đọc được."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None
    return raw.decode("utf-8", "replace")


def check_paths(files: Sequence[str]) -> list[Finding]:
    findings = []
    for name in files:
        for pattern, reason in FORBIDDEN_PATHS:
            if re.search(pattern, name, re.IGNORECASE):
                findings.append(Finding(name, "đường dẫn bị cấm", reason))
                break
    return findings


def check_sizes(files: Sequence[str]) -> list[Finding]:
    findings = []
    for name in files:
        try:
            size = (REPO / name).stat().st_size
        except OSError:
            continue
        if size > MAX_TRACKED_BYTES:
            findings.append(Finding(name, "file quá lớn",
                                    f"{size / 1024 / 1024:.1f} MB > 2 MB"))
    return findings


def check_content(files: Sequence[str]) -> list[Finding]:
    findings = []
    for name in files:
        if name in SELF_PATHS:
            continue
        text = read_text(REPO / name)
        if text is None:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(Finding(name, "chứa khoá/bí mật", pattern.pattern[:28]))
                break
        match = LOCAL_PATH.search(text)
        if match:
            findings.append(Finding(name, "lộ đường dẫn máy cá nhân", match.group(0)[:40]))
    return findings


def check_gitignore() -> list[Finding]:
    try:
        lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [Finding(".gitignore", "không đọc được", str(exc))]
    rules = {line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")}
    return [
        Finding(".gitignore", "thiếu quy tắc bảo vệ", rule)
        for rule in REQUIRED_IGNORE
        if rule not in rules
    ]


def check_identity() -> list[Finding]:
    """Cảnh báo (không chặn) khi email commit là email cá nhân."""
    git = shutil.which("git")
    if git is None:
        return []
    try:
        result = subprocess.run([git, "config", "user.email"],
                                cwd=REPO, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    email = result.stdout.strip()
    if email and NOREPLY not in email:
        return [Finding("git config user.email", "email commit là email cá nhân",
                        f"{email} — bật 'Keep my email addresses private' hoặc dùng "
                        f"địa chỉ @{NOREPLY}")]
    return []


def scan(include_identity: bool = False) -> list[Finding]:
    """Chạy toàn bộ luật; trả về danh sách vi phạm (rỗng là sạch)."""
    files = tracked_files()
    if files is None:
        return []
    findings = [
        *check_paths(files),
        *check_sizes(files),
        *check_content(files),
        *check_gitignore(),
    ]
    if include_identity:
        findings.extend(check_identity())
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="privacy-guard", description="Rà soát dữ liệu nhạy cảm trước khi commit."
    )
    parser.add_argument("--all", action="store_true",
                        help="kèm cảnh báo về email commit (không chặn)")
    args = parser.parse_args(argv)

    problems = scan(include_identity=False)
    for problem in problems:
        print(f"  [LỖI] {problem}")
    if args.all:
        for warning in check_identity():
            print(f"  [CẢNH BÁO] {warning}")

    if problems:
        print(f"\n{len(problems)} vấn đề — KHÔNG nên commit. Xem .gitignore và README.")
        return 1
    count = len(tracked_files() or [])
    print(f"OK: {count} file đang track, không có dữ liệu nhạy cảm.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
