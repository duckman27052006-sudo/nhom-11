"""Điều khiển web gateway ngay trong app (LAN / Tailscale).

Trước đây web gateway do ``tftp.tftp_run`` spawn và bind cứng vào một IP, nên
muốn đổi giữa LAN và Tailscale phải mở ``tftp.bat`` / ``tftp.bat tailscale``.
Module này để GUI tự quản lý tiến trình ``python -m tftp.web_upload``:

* chọn chế độ trong app, gateway được khởi động lại với ``--host`` và
  ``--allowed-network`` tương ứng;
* trên Windows, tiến trình con được gán vào một Job Object có cờ
  ``KILL_ON_JOB_CLOSE`` — đóng GUI (kể cả bị kill) là gateway chết theo, không
  để lại tiến trình giữ cổng 8080;
* output của gateway ghi vào ``web-data/web-gateway.log`` để chẩn đoán.
"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

WEB_PORT = 8080
TAILSCALE_NETWORK = "100.64.0.0/10"
TAILSCALE_PROBE = ("100.100.100.100", 9)  # MagicDNS: có route khi tailnet bật
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ------------------------------------------------------------------ network ---
def discover_tailscale_ipv4() -> str | None:
    """IPv4 của máy trong tailnet; ``None`` nếu Tailscale chưa bật/đăng nhập.

    Dò bằng bảng định tuyến (UDP ``connect`` không gửi gói nào) nên **không cần
    quyền admin** — khác với CLI ``tailscale ip -4`` trên Windows.
    """
    network = ipaddress.ip_network(TAILSCALE_NETWORK)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(TAILSCALE_PROBE)
            candidate = probe.getsockname()[0]
        if ipaddress.IPv4Address(candidate) in network:
            return candidate
    except (OSError, ValueError):
        pass
    return None


def prefix_length(ip: str) -> int | None:
    """Độ dài prefix của địa chỉ IPv4 trên máy (dùng cho dải ACL của web)."""
    if os.name != "nt":
        return None
    command = (
        f"(Get-NetIPAddress -IPAddress '{ip}' -AddressFamily IPv4 "
        "-ErrorAction SilentlyContinue).PrefixLength"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in result.stdout.splitlines():
        text = line.strip()
        if text.isdigit():
            value = int(text)
            if 1 <= value <= 32:
                return value
    return None


def allowed_network_for(mode: str, ip: str) -> str:
    """Dải ACL cho chế độ đang chọn: tailnet cố định, LAN lấy prefix thật."""
    if mode == "tailscale":
        return TAILSCALE_NETWORK
    length = prefix_length(ip)
    if length is None:
        # Không đọc được prefix: /24 là mặc định an toàn cho LAN gia đình.
        length = 24
    return f"{ip}/{length}"


def port_is_free(host: str = "0.0.0.0", port: int = WEB_PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def wait_port_free(port: int = WEB_PORT, timeout: float = 6.0) -> bool:
    """Chờ cổng nhả sau khi kill gateway cũ (Windows giữ TIME_WAIT vài giây)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if port_is_free("0.0.0.0", port):
            return True
        time.sleep(0.2)
    return port_is_free("0.0.0.0", port)


def port_accepts(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- job object ---
class _KillJob:
    """Job Object Windows: đóng handle là toàn bộ tiến trình con bị kill."""

    def __init__(self) -> None:
        self._handle = None
        self._kernel32 = None
        if os.name != "nt":
            return
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.CreateJobObjectW(None, None)
            if not handle:
                return

            class _BasicLimits(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", ctypes.c_uint32),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", ctypes.c_uint32),
                    ("SchedulingClass", ctypes.c_uint32),
                ]

            class _IoCounters(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_uint64),
                    ("WriteOperationCount", ctypes.c_uint64),
                    ("OtherOperationCount", ctypes.c_uint64),
                    ("ReadTransferCount", ctypes.c_uint64),
                    ("WriteTransferCount", ctypes.c_uint64),
                    ("OtherTransferCount", ctypes.c_uint64),
                ]

            class _ExtendedLimits(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _BasicLimits),
                    ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = _ExtendedLimits()
            info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
            kernel32.SetInformationJobObject(
                handle, 9, ctypes.byref(info), ctypes.sizeof(info)
            )
            self._handle = handle
            self._kernel32 = kernel32
        except (OSError, AttributeError):
            self._handle = None

    def assign(self, pid: int) -> None:
        if not self._handle or not self._kernel32 or pid <= 0:
            return
        try:
            process = self._kernel32.OpenProcess(0x1F0FFF, False, int(pid))
            if process:
                self._kernel32.AssignProcessToJobObject(self._handle, process)
                self._kernel32.CloseHandle(process)
        except (OSError, AttributeError):
            pass

    def close(self) -> None:
        if self._handle and self._kernel32:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


# ------------------------------------------------------------------ gateway ---
class WebGateway(QObject):
    """Quản lý tiến trình web gateway (một instance tại một thời điểm)."""

    state_changed = Signal(str, str)  # (state, message)
    url_changed = Signal(str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        data_dir: str | Path = "web-data",
        port: int = WEB_PORT,
    ) -> None:
        super().__init__(parent)
        self._data_dir = Path(data_dir)
        self._port = port
        self._process: QProcess | None = None
        self._job = _KillJob()
        self._mode = "off"
        self._url = ""
        self._ready_timer = QTimer(self)
        self._ready_timer.setInterval(350)
        self._ready_timer.timeout.connect(self._poll_ready)
        self._ready_attempts = 0
        self._target = ""

    # ------------------------------------------------------------- trạng thái ---
    def mode(self) -> str:
        return self._mode

    def url(self) -> str:
        return self._url

    def state_text(self) -> str:
        if self._mode == "off":
            return "Đang tắt"
        return f"Đang chạy · {self._mode}"

    def is_running(self) -> bool:
        return self._process is not None and self._process.state() == QProcess.ProcessState.Running

    # --------------------------------------------------------------- điều khiển
    def start(self, mode: str, *, root: str, tftp_port: int,
              lan_ip: str | None) -> None:
        """Khởi động gateway cho ``mode`` (``lan`` hoặc ``tailscale``)."""
        self.stop(quiet=True)
        self._mode = mode
        if mode == "off":
            self._emit("off", "Đã tắt cổng web")
            return
        target = lan_ip if mode == "lan" else discover_tailscale_ipv4()
        if not target:
            self._mode = "off"
            self._emit(
                "error",
                "Không tìm thấy IP LAN" if mode == "lan"
                else "Không tìm thấy IP Tailscale — Tailscale chưa bật/đăng nhập?",
            )
            return
        if not wait_port_free(self._port):
            self._mode = "off"
            self._emit(
                "occupied",
                f"Cổng {self._port} đang bận — tắt bản đang chạy (stop.bat) rồi thử lại.",
            )
            return

        acl = allowed_network_for(mode, target)
        self._target = target
        self._url = f"http://{target}:{self._port}"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        log_path = self._data_dir / "web-gateway.log"
        try:
            log = log_path.open("a", encoding="utf-8")
            log.write(f"\n--- {mode} {target} ---\n")
            log.close()
        except OSError:
            log_path = None

        process = QProcess(self)
        process.setProgram(sys.executable)
        process.setArguments([
            "-m", "tftp.web_upload",
            "--host", target,
            "--port", str(self._port),
            "--root", str(root),
            "--data-dir", str(self._data_dir),
            "--tftp-server", f"127.0.0.1:{tftp_port}",
            "--allowed-network", acl,
        ])
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        if log_path is not None:
            process.setStandardOutputFile(str(log_path), QProcess.OpenModeFlag.Append)
        process.finished.connect(self._on_finished)
        process.errorOccurred.connect(self._on_error)
        self._process = process
        process.start()
        if not process.waitForStarted(6000):
            self._fail("Không chạy được tiến trình web gateway")
            return
        self._job.assign(int(process.processId()))
        self._ready_attempts = 0
        self._ready_timer.start()
        self._emit("starting", f"Đang khởi động cổng web trên {target}…")
        self.url_changed.emit(self._url)

    def stop(self, *, quiet: bool = False) -> None:
        self._ready_timer.stop()
        process, self._process = self._process, None
        if process is not None:
            process.finished.disconnect(self._on_finished)
            process.errorOccurred.disconnect(self._on_error)
            process.kill()
            process.waitForFinished(3000)
            process.deleteLater()
        self._url = ""
        self.url_changed.emit("")
        if not quiet:
            self._mode = "off"
            self._emit("off", "Đã tắt cổng web")

    def shutdown(self) -> None:
        """Dọn tài nguyên khi đóng app (kill gateway + đóng job object)."""
        self.stop(quiet=True)
        self._job.close()

    # ------------------------------------------------------------------ nội bộ
    def _poll_ready(self) -> None:
        self._ready_attempts += 1
        if self._process is None:
            self._ready_timer.stop()
            return
        if port_accepts(self._target, self._port):
            self._ready_timer.stop()
            self._emit("running", f"Cổng web sẵn sàng: {self._url}")
            return
        if self._ready_attempts * self._ready_timer.interval() > 12000:
            self._ready_timer.stop()
            self._fail("Web gateway không mở cổng sau 12 giây")
            self.stop(quiet=True)

    def _on_finished(self, code: int, _status) -> None:
        if self._process is None:
            return
        tail = self._log_tail()
        self._process = None
        self._ready_timer.stop()
        self._mode = "off"
        self._url = ""
        self.url_changed.emit("")
        message = f"Web gateway dừng (mã {code})"
        if tail:
            message = f"{message} — {tail}"
        self._emit("error", message)

    def _on_error(self, error) -> None:
        if self._process is None:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._fail("Không chạy được tiến trình web gateway")

    def _fail(self, message: str) -> None:
        self.stop(quiet=True)
        self._mode = "off"
        self._emit("error", message)

    def _log_tail(self, lines: int = 1) -> str:
        path = self._data_dir / "web-gateway.log"
        try:
            text = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        meaningful = [line.strip() for line in text if line.strip()
                      and not line.startswith("---")]
        return meaningful[-1][:220] if meaningful else ""

    def _emit(self, state: str, message: str) -> None:
        self.state_changed.emit(state, message)
