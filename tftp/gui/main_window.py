"""Cửa sổ chính của GUI TFTP Console — giao diện Frutiger Aero.

Bố cục chia theo **4 trang** thay vì dồn tất cả vào một màn hình dài:

    0. Tổng quan      — trạng thái server, số liệu, hoạt động, lối tắt
    1. Truyền file    — Tải về | Gửi lên (dùng chung một ô "đích đến")
    2. Máy chủ        — cổng web, cấu hình đầy đủ + bảng file trong thư mục gốc
    3. Nhật ký        — luồng gói, log thời gian thực, lọc và lưu file

Cửa sổ **không viền**: thanh tiêu đề, thanh trạng thái và phông nền đều tự vẽ
(`theme`/`scene`/`widgets`), hiệu ứng kính mờ do DWM lo (`window_frame`).
Server chạy ở QThread, truyền file chạy ở worker thread nên giao diện không bao
giờ bị treo. Phần logic (QSettings, hàng đợi truyền, log, web gateway) giữ
nguyên như bản trước — chỉ lớp trình bày được thay.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from PySide6.QtCore import (
    QByteArray,
    QCoreApplication,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSettings,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QResizeEvent,
    QTextBlockUserData,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..tftp_client import TftpClient, _parse_server
from ..tftp_config import DEFAULT_MAX_TOTAL_BYTES
from ..tftp_errors import TftpCancelled, TftpError
from ..tftp_net import FamilyMode
from ..tftp_server import TftpServer, is_servable_name
from . import motion, scene, theme
from .components import (
    ActionTile,
    ActivityFeed,
    AeroCheckBox,
    AeroGlossyButton,
    AeroIcon,
    AeroIconButton,
    AeroLineEdit,
    AeroWindowButton,
    BrandOrb,
    Card,
    CardHeader,
    ChevronComboBox,
    DataTable,
    DropZone,
    ElidedLabel,
    EmptyState,
    ErrorBanner,
    Field,
    FilePicker,
    NumberInput,
    ShimmerProgressBar,
    StatTile,
    ThemedButton,
    Toast,
    make_button,
    restyle_tree,
)
from .logging_bridge import LogBridge
from .web_gateway import WebGateway
from .widgets import AeroSeparator, AeroStatusPill, AeroSurface
from .window_frame import AeroFramelessWindow

APP_TITLE = "TFTP Console"
ORG_NAME = "Nhom11"
MODE_ITEMS = ("octet", "netascii")
DEFAULT_TRANSFER_TIMEOUT = 5
DEFAULT_TRANSFER_RETRIES = 5
SETTINGS_SAVE_DELAY_MS = 400
TRANSFER_JOIN_MS = 2000
TRANSFER_CLOSE_JOIN_MS = 3000
MAX_LOG_LINES = 1000
PACKET_FLUSH_MS = 120
PACKET_BUFFER_MAX = 4000
TITLE_BAR_HEIGHT = 64
STATUS_BAR_HEIGHT = 34

PAGE_OVERVIEW = 0
PAGE_TRANSFER = 1
PAGE_SERVER = 2
PAGE_LOG = 3
NAV_ITEMS = ("Tổng quan", "Truyền file", "Máy chủ", "Nhật ký")
PAGE_MARGINS = (26, 18, 26, 24)


def ensure_application_identity() -> None:
    """Đặt org/app cho QSettings nếu app chưa có (ví dụ khi test dựng tay)."""
    if not QCoreApplication.organizationName():
        QCoreApplication.setOrganizationName(ORG_NAME)
    # QApplication([]) lấy tên file thực thi làm applicationName: khi chạy
    # `python script.py` là "python", dưới `coverage run` lại là tên module
    # test ("test_gui_features.py"). Chỉ giữ lại khi đã đúng tên sản phẩm,
    # còn không thì đặt lại để QSettings không rơi vào org/Nhom11/<tên lạ>.
    if QCoreApplication.applicationName() != APP_TITLE:
        QCoreApplication.setApplicationName(APP_TITLE)


@dataclass(frozen=True)
class TransferJob:
    """Một việc truyền trong hàng đợi FIFO."""

    direction: str
    client: TftpClient
    source: str
    target: str
    cancel_event: threading.Event = field(default_factory=threading.Event)


class _LogBlockData(QTextBlockUserData):
    """Gắn mức log vào từng `QTextBlock` để bộ lọc không phải đoán từ nội dung.

    Trước đây `_rebuild_log` tìm chuỗi `" INFO "` trong text hiển thị, nhưng
    formatter chỉ in `"HH:MM:SS  nội dung"` — nên chọn "Cảnh báo + lỗi" cho ra
    nhật ký rỗng.
    """

    __slots__ = ("level",)

    def __init__(self, level: str) -> None:
        super().__init__()
        self.level = level


def human_size(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def discover_lan_ipv4() -> str | None:
    """Tìm IPv4 riêng mà máy dùng cho tuyến mặc định."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError:
        try:
            candidates = socket.getaddrinfo(
                socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM
            )
        except OSError:
            return None
        for candidate in candidates:
            parsed = ipaddress.ip_address(candidate[4][0])
            if parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
                return str(parsed)
        return None
    finally:
        probe.close()

    parsed = ipaddress.ip_address(address)
    if parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
        return str(parsed)
    return None


def muted(widget: QWidget, key: str = "text_muted") -> QWidget:
    """Tô màu chữ theo token; nhớ token để đổi theme còn cập nhật lại màu."""
    widget.setProperty("tokenColor", key)
    widget.setStyleSheet(f"color: {theme.current_tokens()[key]};")
    return widget


# ------------------------------------------------------------------- workers ---
class ServerThread(QThread):
    """Chạy `TftpServer.serve_forever` ngoài thread giao diện."""

    failed = Signal(str)
    ready = Signal(int)

    def __init__(self, server: TftpServer, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.server = server

    def run(self) -> None:  # noqa: D102
        try:
            # `ready` chỉ phát SAU khi listener đã bind xong, nhờ vậy GUI không
            # báo "đang chạy" trước khi server thật sự phục vụ được.
            self.server.serve_forever(on_ready=self.ready.emit)
        except OSError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - lỗi bất ngờ vẫn phải báo lên UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class TransferWorker(QObject):
    """Chạy download/upload ở thread riêng, báo tiến trình về UI."""

    progress = Signal(int, object)
    finished_ok = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, client: TftpClient, direction: str, source: str, target: str) -> None:
        super().__init__()
        self.client = client
        self.direction = direction
        self.source = source
        self.target = target
        # Cùng một Event với client: nút Hủy chỉ cần set() là client dừng ở
        # điểm kiểm tra kế tiếp và dọn file dở.
        self.cancel_event = client.cancel_event

    @Slot()
    def run(self) -> None:
        try:
            if self.direction == "download":
                result = self.client.download(self.source, self.target, progress=self._emit)
            else:
                result = self.client.upload(self.source, self.target, progress=self._emit)
        except TftpCancelled:
            # Hủy theo yêu cầu là trạng thái trung tính, không phải lỗi mạng.
            self.cancelled.emit()
        except TftpError as exc:
            self.failed.emit(str(exc))
        except OSError as exc:
            self.failed.emit(f"Lỗi hệ thống: {exc}")
        except Exception as exc:  # noqa: BLE001 - thread không được chết im lặng
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.finished_ok.emit(result)

    def _emit(self, done: int, total: int | None) -> None:
        self.progress.emit(done, total)


# --------------------------------------------------------------- title bar ---
class TopBar(QWidget):
    """Thanh tiêu đề tự vẽ: brand orb, tiêu đề, nav pill, trạng thái, nút cửa sổ."""

    nav_changed = Signal(int)
    theme_toggled = Signal()
    window_action = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(TITLE_BAR_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 14, 12)
        row.setSpacing(12)

        self.brand = BrandOrb(34)
        row.addWidget(self.brand, 0, Qt.AlignmentFlag.AlignVCenter)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel(APP_TITLE)
        self.title.setFont(theme.bold(13.0))
        titles.addWidget(self.title)
        self.subtitle = QLabel("LAN OASIS · RFC 1350")
        self.subtitle.setFont(theme.caps_font(7.0))
        titles.addWidget(self.subtitle)
        row.addLayout(titles)
        row.addSpacing(4)

        self.nav_trough = AeroSurface(
            radius=18, bg_key="surface_sunken", border_key="border"
        )
        self.nav_trough.setFixedHeight(38)
        self.nav_trough.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        nav_layout = QHBoxLayout(self.nav_trough)
        nav_layout.setContentsMargins(4, 3, 4, 3)
        nav_layout.setSpacing(2)
        self.nav_buttons: list[AeroGlossyButton] = []
        for index, label in enumerate(NAV_ITEMS):
            button = AeroGlossyButton(label, "ghost", minimum_height=30)
            button.setFont(theme.medium(9.5))
            button.set_radius(15)
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, i=index: self.nav_changed.emit(i))
            self.nav_buttons.append(button)
            nav_layout.addWidget(button)
        row.addWidget(self.nav_trough, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        self.status = AeroStatusPill("Server đang tắt", "idle", width=178)
        row.addWidget(self.status, 0, Qt.AlignmentFlag.AlignVCenter)

        self.theme_button = AeroIconButton("moon", "Đổi nền sáng / tối", 32, "subtle")
        self.theme_button.clicked.connect(self.theme_toggled)
        row.addWidget(self.theme_button, 0, Qt.AlignmentFlag.AlignVCenter)

        controls = QHBoxLayout()
        controls.setSpacing(3)
        controls.setContentsMargins(0, 0, 0, 0)
        for kind, action in (("min", "min"), ("max", "max"), ("close", "close")):
            caption = AeroWindowButton(kind)
            caption.clicked.connect(lambda _=False, a=action: self.window_action.emit(a))
            controls.addWidget(caption)
        row.addLayout(controls)
        self.select_nav(0)
        self._restyle_labels()

    # ---------------------------------------------------------------- API ---
    def select_nav(self, index: int) -> None:
        for position, button in enumerate(self.nav_buttons):
            active = position == index
            button.setVariant("nav_active" if active else "ghost")
            button.setChecked(active)
            button.setFont(theme.bold(9.5) if active else theme.medium(9.5))
            button.update()

    def set_status(self, state: str, text: str) -> None:
        self.status.set_state(state, text)

    def set_theme_icon(self, name: str) -> None:
        self.theme_button.set_icon("moon" if name == "light" else "sun")
        self._restyle_labels()

    def _restyle_labels(self) -> None:
        tokens = theme.current_tokens()
        self.title.setStyleSheet(
            f"color: {tokens['text']}; background: transparent;"
        )
        self.subtitle.setStyleSheet(
            f"color: {tokens['primary']}; background: transparent;"
        )

    # ---------------------------------------------------------------- vẽ ---
    def paintEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        tokens = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = float(self.width()), float(self.height())
        window = self.window()
        radius = window.frame_radius() if hasattr(window, "frame_radius") else 16.0

        path = QPainterPath()
        # Bo góc trên theo khung cửa sổ; cạnh dưới vuông để nối liền nội dung.
        path.addRoundedRect(QRectF(0.0, 0.0, width, height + radius), radius, radius)
        if theme.is_light():
            stops = (
                (0.0, "#F0FFFFFF"),
                (0.42, "#E2FFFEFF"),
                (0.78, "#CFF0FCFF"),
                (1.0, "#C4DDF4FF"),
            )
        else:
            stops = (
                (0.0, "#5CFFFFFF"),
                (0.42, "#3AFFFFFF"),
                (0.78, "#1E8CD4FF"),
                (1.0, "#1A8CD4FF"),
            )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.brush(theme.linear_gradient(
            QRectF(0.0, 0.0, 0.0, height), stops, key="titlebar")))
        painter.drawPath(path)
        painter.save()
        painter.setClipPath(path)
        sheen = theme.linear_gradient(
            QRectF(0.0, 0.0, 0.0, height * 0.62),
            ((0.0, theme.with_alpha("#FFFFFF", 190).name(QColor.NameFormat.HexArgb)),
             (1.0, "#00FFFFFF")),
            key="titlebar-sheen",
        )
        painter.setBrush(theme.brush(sheen))
        painter.drawRect(QRectF(0.0, 0.0, width, height * 0.62))
        painter.restore()

        # Đường phân cách dưới thanh tiêu đề: sáng trên, tối dưới.
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 190), 1.0))
        painter.drawLine(QPointF(0.0, height - 1.6), QPointF(width, height - 1.6))
        painter.setPen(theme.pen(theme.with_alpha(tokens["shadow"], 70), 1.0))
        painter.drawLine(QPointF(0.0, height - 0.6), QPointF(width, height - 0.6))
        painter.end()

    # ---------------------------------------------------------- kéo cửa sổ ---
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            starter = getattr(window, "start_drag", None)
            if callable(starter) and starter():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.window_action.emit("max")
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


# --------------------------------------------------------------- status bar ---
class StatusBar(QWidget):
    """Dải dưới cùng: thông báo ngắn + gợi ý phím tắt, kính mờ bo góc dưới."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(STATUS_BAR_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 2, 20, 6)
        layout.setSpacing(12)
        # Elided: thông báo lỗi có thể chứa đường dẫn dài; QLabel thường sẽ
        # đẩy cả dải trạng thái rộng ra ngoài cửa sổ.
        self.message = ElidedLabel("Sẵn sàng — chọn file để bắt đầu")
        self.message.setFont(theme.font(8.5, mono=True))
        muted(self.message, "text")
        layout.addWidget(self.message, 1)
        self.hint = QLabel("Ctrl+L: xóa nhật ký · Ctrl+K: dừng server")
        self.hint.setFont(theme.caps_font(7.2))
        muted(self.hint, "text_muted")
        layout.addWidget(self.hint)

    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = float(self.width()), float(self.height())
        window = self.window()
        radius = window.frame_radius() if hasattr(window, "frame_radius") else 16.0
        path = QPainterPath()
        path.addRoundedRect(QRectF(0.0, -radius, width, height + radius), radius, radius)
        if theme.is_light():
            stops = ((0.0, "#B8E6F7FF"), (0.55, "#D6F2FDFF"), (1.0, "#E8FFFFFF"))
        else:
            stops = ((0.0, "#1A0A2233"), (0.55, "#38FFFFFF"), (1.0, "#4AFFFFFF"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.brush(theme.linear_gradient(
            QRectF(0.0, 0.0, 0.0, height), stops, key="statusbar")))
        painter.drawPath(path)
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 170), 1.0))
        painter.drawLine(QPointF(0.0, 0.8), QPointF(width, 0.8))
        painter.setPen(theme.pen(theme.with_alpha(tokens["shadow"], 60), 1.0))
        painter.drawLine(QPointF(0.0, 1.8), QPointF(width, 1.8))
        painter.end()


# -------------------------------------------------------------- main window ---
class MainWindow(AeroFramelessWindow):
    def __init__(self, settings: QSettings | None = None, *,
                 web_mode: str = "off") -> None:
        super().__init__()
        ensure_application_identity()
        self.settings = settings if settings is not None else QSettings()
        self.setWindowTitle(APP_TITLE)
        self.resize(1360, 880)
        self.setMinimumSize(1000, 660)

        self.server: TftpServer | None = None
        self.server_thread: ServerThread | None = None
        self.transfer_thread: QThread | None = None
        self.transfer_worker: TransferWorker | None = None
        self._transfer_queue: deque[TransferJob] = deque()
        self._active_job: TransferJob | None = None
        self.theme_name = "light"
        self._intro_fade: QPropertyAnimation | None = None
        self._log_lines: list[tuple[str, str]] = []
        self._closing = False
        self._stopping = False

        # Cổng web do GUI tự quản lý: chọn LAN/Tailscale ngay trong app.
        self._initial_web_mode = web_mode
        self._web_mode = "off"
        self._web_url = ""
        self.web_gateway = WebGateway(
            self, data_dir=Path(__file__).resolve().parents[2] / "web-data"
        )
        self.web_gateway.state_changed.connect(self._on_web_state)
        self.web_gateway.url_changed.connect(self._on_web_url)

        # Ghi cấu hình theo nhịp debounce: chỉ chạm đĩa sau khi người dùng
        # ngừng gõ, và luôn ghi lần cuối khi đóng cửa sổ.
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(SETTINGS_SAVE_DELAY_MS)
        self._settings_timer.timeout.connect(self._save_settings)

        self.log_bridge = LogBridge(self)
        self.uptime = motion.Ticker(1000, self)
        self.uptime.tick.connect(self._on_tick)

        # Gom gói TFTP rồi đổ vào bảng theo lô: một transfer sinh hàng nghìn
        # gói, chèn từng hàng (kèm relayout/scroll) sẽ treo GUI và làm chậm cả
        # phiên TFTP vì server chạy cùng process.
        self._pending_packets: deque[tuple[float, str, str]] = deque()
        self._packet_timer = QTimer(self)
        self._packet_timer.setSingleShot(True)
        self._packet_timer.setInterval(PACKET_FLUSH_MS)
        self._packet_timer.timeout.connect(self._flush_packets)

        outer = QVBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setLayout(outer)

        self.top_bar = TopBar()
        self.top_bar.nav_changed.connect(self.go_to)
        self.top_bar.theme_toggled.connect(self._toggle_theme)
        self.top_bar.window_action.connect(self._on_window_action)
        outer.addWidget(self.top_bar)

        self.stack = motion.PageStack()
        self.stack.changed.connect(self._on_page_changed)
        outer.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_overview())
        self.stack.addWidget(self._build_transfer())
        self.stack.addWidget(self._build_server_page())
        self.stack.addWidget(self._build_log_page())

        self.status_bar = StatusBar()
        outer.addWidget(self.status_bar)
        self.toast = Toast(self)
        self.toast.hide()

        self.log_bridge.attach(callback=self._on_log)
        self.log_bridge.packet.connect(self._on_packet)
        self._install_shortcuts()
        self._load_settings()
        self._connect_settings_signals()
        self._refresh_transfer_controls()
        self._set_running(False)
        self._set_backgrounds()
        self._sync_frame()
        self._refresh_files(quiet=True)
        # Feed "Hoạt động gần đây" không bao giờ trống: có sẵn 1 dòng chào.
        logging.getLogger("tftp.gui").info(
            "giao diện sẵn sàng — thư mục gốc: %s", self._root_path()
        )
        # Mở cổng web sau khi cửa sổ đã dựng xong và TFTP kịp bind loopback.
        QTimer.singleShot(350, self._autostart_web)

    # ---------------------------------------------------------------- frame ---
    def _sync_frame(self) -> None:
        """Canh lề nội dung theo khung kính (bỏ lề khi phóng to)."""
        margin = self.frame_margin()
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(margin, margin, margin, margin)
        self.top_bar.update()
        self.status_bar.update()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - tên do Qt đặt
        if self.toast.isVisible():
            self.toast.reposition()
        super().resizeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_frame()

    @Slot(str)
    def _on_window_action(self, action: str) -> None:
        if action == "min":
            self.minimize_window()
        elif action == "max":
            self.toggle_maximize()
        elif action == "close":
            self.close_window()

    def _install_shortcuts(self) -> None:
        for sequence, slot in (("Ctrl+L", self._clear_log), ("Ctrl+K", self._stop_server)):
            action = QAction(self)
            action.setShortcut(sequence)
            action.triggered.connect(slot)
            self.addAction(action)

    # --------------------------------------------------------------- settings ---
    def _setting_text(self, key: str, default: str = "") -> str:
        value = self.settings.value(key, default)
        return default if value is None else str(value)

    def _setting_int(self, key: str, default: int) -> int:
        value = self.settings.value(key, default)
        if isinstance(value, int):
            return value
        try:
            return int(str(value))
        except (TypeError, ValueError):
            return default

    def _load_settings(self) -> None:
        """Khôi phục cấu hình lần chạy trước; thiếu khoá thì giữ mặc định."""
        self.host_edit.setText(self._setting_text("server/host", self.host_edit.text()))
        self.port_spin.setValue(self._setting_int("server/port", self.port_spin.value()))
        root = self._setting_text("server/root", self.root_edit.text())
        if root:
            self.root_edit.setText(root)
            self.root_edit.setCursorPosition(len(root))
        self.blksize_spin.setValue(
            self._setting_int("server/blksize", self.blksize_spin.value())
        )
        for spin in (self.download_blksize, self.upload_blksize):
            spin.setValue(self._setting_int("transfer/blksize", spin.value()))
        for spin in (self.download_timeout, self.upload_timeout):
            spin.setValue(self._setting_int("transfer/timeout", spin.value()))
        for spin in (self.download_retries, self.upload_retries):
            spin.setValue(self._setting_int("transfer/retries", spin.value()))
        mode = self._setting_text("transfer/mode", self.download_mode.currentText())
        for combo in (self.download_mode, self.upload_mode):
            index = combo.findText(mode)
            if index >= 0:
                combo.setCurrentIndex(index)
        target = self._setting_text("transfer/target", self.target_edit.text())
        if target:
            self.target_edit.setText(target)
        save_path = self._setting_text("transfer/download_path")
        if save_path:
            self.download_save.setText(save_path)
        upload_path = self._setting_text("transfer/upload_path")
        if upload_path:
            self.upload_pick.setText(upload_path)
        self._set_theme(self._setting_text("ui/theme", self.theme_name))
        geometry = self._setting_text("ui/geometry")
        if geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
            except (TypeError, ValueError):
                pass

    def _save_settings(self) -> None:
        self.settings.setValue("server/host", self.host_edit.text().strip())
        self.settings.setValue("server/port", self.port_spin.value())
        self.settings.setValue("server/root", self.root_edit.text().strip())
        self.settings.setValue("server/blksize", self.blksize_spin.value())
        self.settings.setValue("transfer/blksize", self.download_blksize.value())
        self.settings.setValue("transfer/timeout", self.download_timeout.value())
        self.settings.setValue("transfer/retries", self.download_retries.value())
        self.settings.setValue("transfer/mode", self.download_mode.currentText())
        self.settings.setValue("transfer/target", self.target_edit.text().strip())
        self.settings.setValue("transfer/download_path", self.download_save.text())
        self.settings.setValue("transfer/upload_path", self.upload_pick.text())
        self.settings.setValue("ui/theme", self.theme_name)
        self.settings.setValue("web/mode", self._web_mode)
        self.settings.setValue(
            "ui/geometry",
            bytes(self.saveGeometry().toBase64().data()).decode("ascii"),
        )
        self.settings.sync()

    def _schedule_settings_save(self, *_args: object) -> None:
        self._settings_timer.start()

    def _connect_settings_signals(self) -> None:
        self.host_edit.textChanged.connect(self._schedule_settings_save)
        self.port_spin.spin.valueChanged.connect(self._schedule_settings_save)
        self.root_edit.textChanged.connect(self._schedule_settings_save)
        self.blksize_spin.spin.valueChanged.connect(self._schedule_settings_save)
        self.download_blksize.spin.valueChanged.connect(self._schedule_settings_save)
        self.upload_blksize.spin.valueChanged.connect(self._schedule_settings_save)
        self.download_timeout.spin.valueChanged.connect(self._schedule_settings_save)
        self.upload_timeout.spin.valueChanged.connect(self._schedule_settings_save)
        self.download_retries.spin.valueChanged.connect(self._schedule_settings_save)
        self.upload_retries.spin.valueChanged.connect(self._schedule_settings_save)
        self.download_mode.currentTextChanged.connect(self._schedule_settings_save)
        self.upload_mode.currentTextChanged.connect(self._schedule_settings_save)
        self.target_edit.textChanged.connect(self._schedule_settings_save)
        self.download_save.edit.textChanged.connect(self._schedule_settings_save)
        self.upload_pick.edit.textChanged.connect(self._schedule_settings_save)

    @staticmethod
    def _page(content: QWidget) -> QScrollArea:
        """Bọc nội dung trong vùng cuộn để cửa sổ nhỏ không cắt form.

        Trang để trong suốt để cảnh nền phía sau hiện qua; panel kính tự vẽ
        trên nền đó nên không cần tô màu nền cho từng trang.
        """
        content.setAutoFillBackground(False)
        content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        scroll.setAutoFillBackground(False)
        scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        viewport = scroll.viewport()
        viewport.setAutoFillBackground(False)
        viewport.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        palette = viewport.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        viewport.setPalette(palette)
        theme.apply_scroll_style(scroll)
        return scroll

    @staticmethod
    def _page_layout(content: QWidget, spacing: int = 18) -> QVBoxLayout:
        grid = QVBoxLayout(content)
        grid.setContentsMargins(*PAGE_MARGINS)
        grid.setSpacing(spacing)
        return grid

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setFont(theme.caps_font(theme.SIZE_EYEBROW))
        muted(label, "text_muted")
        return label

    # ================================================== trang 0: Tổng quan ===
    def _build_overview(self) -> QWidget:
        content = QWidget()
        grid = self._page_layout(content)

        grid.addWidget(self._build_hero())

        stats = QWidget()
        stats_row = QHBoxLayout(stats)
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(16)
        self.stat_files = StatTile("File trong root", icon="file")
        self.stat_size = StatTile("Tổng dung lượng", icon="folder")
        self.stat_sessions = StatTile("Phiên đang mở", icon="globe")
        self.stat_blksize = StatTile("Blksize", icon="sliders")
        for tile in (self.stat_files, self.stat_size, self.stat_sessions,
                     self.stat_blksize):
            stats_row.addWidget(tile, 1)
        grid.addWidget(stats)

        mid = QHBoxLayout()
        mid.setSpacing(18)
        activity = Card()
        head_row = QHBoxLayout()
        head_row.setSpacing(12)
        head_row.addWidget(
            CardHeader("Hoạt động gần đây", "6 dòng log mới nhất.", icon="log"), 1
        )
        open_log = make_button("Mở nhật ký", "ghost", minimum_height=32)
        open_log.clicked.connect(lambda: self.go_to(PAGE_LOG))
        head_row.addWidget(open_log, 0, Qt.AlignmentFlag.AlignVCenter)
        activity.add_layout(head_row)
        activity.add(AeroSeparator())
        self.activity = ActivityFeed(6)
        activity.add(self.activity)
        self.activity_card = activity
        mid.addWidget(activity, 3)

        shortcuts = Card()
        shortcuts.add(CardHeader(
            "Lối tắt", "Hai thao tác dùng nhiều nhất trong ngày.", icon="bolt"
        ))
        shortcuts.add(AeroSeparator())
        self.tile_download = ActionTile(
            "Tải file về", "Chọn file trên server và tải xuống máy.", "download"
        )
        self.tile_download.setAccessibleName(
            "Tải file về — mở trang Truyền file để chọn file cần tải"
        )
        self.tile_download.clicked.connect(lambda: self.go_to(PAGE_TRANSFER))
        self.tile_upload = ActionTile(
            "Gửi file lên", "Kéo thả file hoặc chọn từ đĩa để ghi lên server.", "upload"
        )
        self.tile_upload.setAccessibleName(
            "Gửi file lên — mở trang Truyền file để chọn file cần gửi"
        )
        self.tile_upload.clicked.connect(lambda: self.go_to(PAGE_TRANSFER))
        for action_tile in (self.tile_download, self.tile_upload):
            shortcuts.add(action_tile)
        links = QHBoxLayout()
        links.setSpacing(8)
        self.link_server = make_button("Cấu hình máy chủ", "tertiary", minimum_height=32)
        self.link_server.clicked.connect(lambda: self.go_to(PAGE_SERVER))
        self.link_log = make_button("Nhật ký", "tertiary", minimum_height=32)
        self.link_log.clicked.connect(lambda: self.go_to(PAGE_LOG))
        links.addWidget(self.link_server)
        links.addWidget(self.link_log)
        links.addStretch(1)
        shortcuts.add_layout(links)
        mid.addWidget(shortcuts, 2)
        grid.addLayout(mid)
        grid.addStretch(1)
        return self._page(content)

    def _build_hero(self) -> Card:
        hero = Card(elevated=True)
        hero.setObjectName("heroCard")
        row = QHBoxLayout()
        row.setSpacing(22)

        self.hero_icon = AeroIcon("shield", 26, box=62)
        row.addWidget(self.hero_icon, 0, Qt.AlignmentFlag.AlignTop)

        hero_text = QVBoxLayout()
        hero_text.setSpacing(5)
        hero_text.setContentsMargins(0, 2, 0, 0)
        eyebrow = QLabel("TRẠNG THÁI MÁY CHỦ")
        eyebrow.setFont(theme.caps_font(theme.SIZE_EYEBROW))
        muted(eyebrow, "accent_text")
        hero_text.addWidget(eyebrow)

        self.hero_title = QLabel("Server đang tắt")
        self.hero_title.setFont(theme.bold(theme.SIZE_HERO))
        hero_text.addWidget(self.hero_title)

        self.hero_detail = QLabel(
            "Bấm “Khởi động server” để phục vụ file trong thư mục gốc."
        )
        self.hero_detail.setFont(theme.font(theme.SIZE_BODY))
        self.hero_detail.setWordWrap(True)
        muted(self.hero_detail, "text_muted")
        hero_text.addWidget(self.hero_detail)

        meta = QHBoxLayout()
        meta.setSpacing(14)
        meta.setContentsMargins(0, 4, 0, 0)
        clock_icon = AeroIcon("clock", 11, box=22)
        meta.addWidget(clock_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hero_clock = QLabel("00:00")
        self.hero_clock.setFont(theme.bold(9.5, mono=True))
        muted(self.hero_clock, "text")
        meta.addWidget(self.hero_clock, 0, Qt.AlignmentFlag.AlignVCenter)
        net_icon = AeroIcon("globe", 11, box=22)
        meta.addWidget(net_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hero_endpoint = QLabel("chưa lắng nghe")
        self.hero_endpoint.setFont(theme.font(9, mono=True))
        muted(self.hero_endpoint, "text_muted")
        meta.addWidget(self.hero_endpoint, 0, Qt.AlignmentFlag.AlignVCenter)
        root_icon = AeroIcon("folder", 11, box=22)
        meta.addWidget(root_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hero_root = ElidedLabel("files")
        self.hero_root.setFont(theme.font(9, mono=True))
        self.hero_root.setMinimumWidth(64)
        self.hero_root.setMaximumWidth(260)
        muted(self.hero_root, "text_muted")
        meta.addWidget(self.hero_root, 0, Qt.AlignmentFlag.AlignVCenter)
        meta.addStretch(1)
        hero_text.addLayout(meta)
        row.addLayout(hero_text, 1)

        actions = QVBoxLayout()
        actions.setSpacing(8)
        actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.hero_start = make_button("Khởi động server", "success", minimum_height=46)
        self.hero_start.setMinimumWidth(184)
        self.hero_start.setFont(theme.bold(10.5))
        self.hero_start.set_icon("bolt")
        self.hero_start.clicked.connect(self._start_server)
        self.hero_stop = make_button("Dừng server", "danger", minimum_height=46)
        self.hero_stop.setMinimumWidth(184)
        self.hero_stop.setFont(theme.bold(10.5))
        self.hero_stop.set_icon("x")
        self.hero_stop.clicked.connect(self._stop_server)
        actions.addWidget(self.hero_start, 0, Qt.AlignmentFlag.AlignRight)
        actions.addWidget(self.hero_stop, 0, Qt.AlignmentFlag.AlignRight)

        secondary = QHBoxLayout()
        secondary.setSpacing(8)
        self.hero_files = make_button("Mở thư mục", "ghost", minimum_height=32)
        self.hero_files.setFont(theme.medium(9.5))
        self.hero_files.clicked.connect(self._open_root_folder)
        self.hero_config = make_button("Cấu hình", "ghost", minimum_height=32)
        self.hero_config.setFont(theme.medium(9.5))
        self.hero_config.clicked.connect(lambda: self.go_to(PAGE_SERVER))
        secondary.addWidget(self.hero_files)
        secondary.addWidget(self.hero_config)
        secondary.addStretch(1)
        actions.addLayout(secondary)
        row.addLayout(actions, 0)
        hero.add_layout(row)
        return hero

    # ================================================= trang 1: Truyền ===
    def _build_transfer(self) -> QWidget:
        content = QWidget()
        grid = self._page_layout(content)

        session = Card()
        head_row = QHBoxLayout()
        head_row.setSpacing(12)
        head_row.addWidget(
            CardHeader("Phiên truyền", "Một đích đến dùng chung cho cả hai chiều.",
                       icon="bolt"), 1
        )
        session.add_layout(head_row)
        session.add(AeroSeparator())
        target_row = QHBoxLayout()
        target_row.setSpacing(14)
        self.target_edit = AeroLineEdit("127.0.0.1:6969")
        self.target_edit.setMinimumHeight(38)
        self.target_edit.setFont(theme.font(10.5, mono=True))
        self.target_edit.setPlaceholderText("127.0.0.1:6969")
        self.target_edit.editingFinished.connect(self._refresh_server_files)
        target_row.addWidget(Field("Đích đến (host:port)", self.target_edit), 1)
        sync_button = make_button("Dùng server đang chạy", "subtle", minimum_height=38)
        sync_button.setFont(theme.medium(9.5))
        sync_button.clicked.connect(self._use_running_server)
        target_row.addWidget(sync_button, 0, Qt.AlignmentFlag.AlignBottom)
        session.add_layout(target_row)

        queue_row = QHBoxLayout()
        queue_row.setSpacing(10)
        self.queue_status = QLabel("Không có phiên truyền nào · hàng đợi trống")
        self.queue_status.setFont(theme.font(8.5))
        self.queue_status.setAccessibleName("Trạng thái hàng đợi truyền file")
        muted(self.queue_status, "text_subtle")
        queue_row.addWidget(self.queue_status, 1)
        self.cancel_button = make_button(
            "Hủy phiên đang truyền", "danger",
            "Dừng phiên đang chạy; file dở được dọn sạch", minimum_height=34,
        )
        self.cancel_button.setAccessibleName("Hủy phiên truyền đang chạy")
        self.cancel_button.setFont(theme.medium(9.5))
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel_transfer)
        queue_row.addWidget(self.cancel_button, 0)
        self.queue_clear_button = make_button("Xóa hàng đợi", "ghost", minimum_height=34)
        self.queue_clear_button.setAccessibleName("Xóa các việc đang chờ trong hàng đợi")
        self.queue_clear_button.setFont(theme.medium(9.5))
        self.queue_clear_button.setEnabled(False)
        self.queue_clear_button.clicked.connect(self._clear_transfer_queue)
        queue_row.addWidget(self.queue_clear_button, 0)
        session.add_layout(queue_row)
        grid.addWidget(session)

        columns = QHBoxLayout()
        columns.setSpacing(18)
        self.download_card = self._build_download_card()
        self.upload_card = self._build_upload_card()
        columns.addWidget(self.download_card, 1)
        columns.addWidget(self.upload_card, 1)
        grid.addLayout(columns)

        server_card = Card()
        head_row = QHBoxLayout()
        head_row.setSpacing(12)
        head_row.addWidget(
            CardHeader("File trên server", "Bấm một hàng để điền vào ô tải về.",
                       icon="file"), 1
        )
        refresh_files = make_button("Làm mới", "subtle", minimum_height=32)
        refresh_files.setFont(theme.medium(9.5))
        refresh_files.clicked.connect(self._refresh_server_files)
        head_row.addWidget(refresh_files, 0, Qt.AlignmentFlag.AlignVCenter)
        server_card.add_layout(head_row)
        self.server_files = DataTable(
            ["Tên file", "Kích thước"], minimum_height=190, numeric_columns=(1,)
        )
        self.server_files.table.cellClicked.connect(self._on_server_file_clicked)
        server_card.add(self.server_files)
        self.server_files_card = server_card
        grid.addWidget(server_card)

        grid.addStretch(1)
        return self._page(content)

    def _options_row(self, prefix: str):
        """Hàng tuỳ chọn truyền dùng chung cho 2 card (mode/blksize/timeout/retries)."""
        row = QHBoxLayout()
        row.setSpacing(10)
        mode = ChevronComboBox()
        mode.addItems(MODE_ITEMS)
        mode.setFixedWidth(122)
        mode.setAccessibleName(f"Chế độ truyền của phiên {prefix}")
        blksize = NumberInput(8, 65464, 1468, width=76)
        blksize.spin.setAccessibleName(f"Kích thước block khi {prefix}")
        timeout = NumberInput(1, 120, DEFAULT_TRANSFER_TIMEOUT, suffix=" s", width=64)
        timeout.spin.setAccessibleName(f"Timeout mỗi gói khi {prefix}, giây")
        retries = NumberInput(1, 20, DEFAULT_TRANSFER_RETRIES, width=64)
        retries.spin.setAccessibleName(f"Số lần thử lại khi {prefix}")
        row.addWidget(Field("Chế độ", mode), 2)
        row.addWidget(Field("blksize", blksize), 2)
        row.addWidget(Field("timeout", timeout), 2)
        row.addWidget(Field("Thử lại", retries), 2)
        return row, mode, blksize, timeout, retries

    def _build_download_card(self) -> Card:
        card = Card()
        self.download_header = CardHeader(
            "Tải về", "RRQ — server đẩy file về máy này.", icon="download"
        )
        card.add(self.download_header)
        card.add(AeroSeparator())

        self.download_name = AeroLineEdit()
        self.download_name.setPlaceholderText("sample.bin")
        self.download_name.setAccessibleName("Tên file cần tải trên server")
        self.download_save = FilePicker("Lưu thành", save_mode=True)
        self.download_save.edit.setAccessibleName("Đường dẫn lưu file tải về")

        form = QVBoxLayout()
        form.setSpacing(12)
        form.addWidget(Field("Tên file trên server", self.download_name))
        form.addWidget(self.download_save)
        options, self.download_mode, self.download_blksize, \
            self.download_timeout, self.download_retries = self._options_row("tải về")
        form.addLayout(options)
        card.add_layout(form)

        self.download_button = make_button("Tải về", "primary", minimum_height=42)
        self.download_button.setFont(theme.bold(10))
        self.download_button.set_icon("down")
        self.download_button.setMinimumWidth(168)
        self.download_button.setAccessibleName("Tải file về máy")
        self.download_button.clicked.connect(self._start_download)

        self.download_banner = ErrorBanner()
        self.download_progress = ShimmerProgressBar()
        self.download_status = QLabel("Chưa tải file nào trong phiên này")
        self.download_status.setFont(theme.font(8.5))
        muted(self.download_status, "text_subtle")
        self.download_status.setWordWrap(True)
        # Khoảng trống dồn lên đây (không nở header) để nút bám đáy card,
        # thẳng hàng với nút Gửi lên ở card cạnh.
        card.add_stretch(1)
        cta = QHBoxLayout()
        cta.setSpacing(12)
        self.download_hint = QLabel("Nhập tên file rồi bấm Tải về")
        self.download_hint.setFont(theme.font(9))
        muted(self.download_hint, "text_subtle")
        cta.addWidget(self.download_hint, 1, Qt.AlignmentFlag.AlignVCenter)
        cta.addWidget(self.download_button, 0)
        card.add_layout(cta)
        card.add(self.download_banner)
        card.add(self.download_progress)
        card.add(self.download_status)
        return card

    def _build_upload_card(self) -> Card:
        card = Card()
        self.upload_header = CardHeader(
            "Gửi lên", "WRQ — máy này đẩy file lên server.", icon="upload"
        )
        card.add(self.upload_header)
        card.add(AeroSeparator())

        self.upload_pick = FilePicker("Chọn file nguồn")
        self.upload_pick.edit.setAccessibleName("Đường dẫn file cần gửi lên server")
        self.upload_remote = AeroLineEdit()
        self.upload_remote.setPlaceholderText("uploaded.bin")
        self.upload_remote.setAccessibleName("Tên file khi lưu trên server")

        form = QVBoxLayout()
        form.setSpacing(12)
        form.addWidget(self.upload_pick)
        form.addWidget(Field("Tên trên server", self.upload_remote))
        options, self.upload_mode, self.upload_blksize, \
            self.upload_timeout, self.upload_retries = self._options_row("gửi lên")
        form.addLayout(options)
        self.upload_drop = DropZone("Kéo file vào đây\nhoặc bấm để chọn")
        self.upload_drop.fileDropped.connect(self._on_upload_dropped)
        form.addWidget(self.upload_drop)
        card.add_layout(form)

        self.upload_button = make_button("Gửi lên", "primary", minimum_height=42)
        self.upload_button.setFont(theme.bold(10))
        self.upload_button.set_icon("upload")
        self.upload_button.setMinimumWidth(168)
        self.upload_button.setAccessibleName("Gửi file lên server")
        self.upload_button.clicked.connect(self._start_upload)

        self.upload_banner = ErrorBanner()
        self.upload_progress = ShimmerProgressBar()
        self.upload_status = QLabel("Chưa gửi file nào trong phiên này")
        self.upload_status.setFont(theme.font(8.5))
        muted(self.upload_status, "text_subtle")
        self.upload_status.setWordWrap(True)
        # Nút bám đáy card, thẳng hàng với nút Tải về (khoảng trống dồn ở đây).
        card.add_stretch(1)
        cta = QHBoxLayout()
        cta.setSpacing(12)
        self.upload_hint = QLabel("Kéo file vào ô phía trên hoặc bấm Chọn")
        self.upload_hint.setFont(theme.font(9))
        muted(self.upload_hint, "text_subtle")
        cta.addWidget(self.upload_hint, 1, Qt.AlignmentFlag.AlignVCenter)
        cta.addWidget(self.upload_button, 0)
        card.add_layout(cta)
        card.add(self.upload_banner)
        card.add(self.upload_progress)
        card.add(self.upload_status)
        return card

    # ================================================ trang 2: Máy chủ ===
    def _build_web_card(self) -> Card:
        """Card chọn cổng web: Tắt / LAN / Tailscale — không cần file .bat ngoài."""
        card = Card()
        card.add(CardHeader(
            "Cổng web",
            "Chọn nơi điện thoại/laptop mở file và chat: LAN khi cùng Wi-Fi, "
            "Tailscale khi dùng 4G/5G.",
            icon="globe",
        ))
        card.add(AeroSeparator())

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        trough = AeroSurface(radius=20, bg_key="surface_sunken")
        trough.setFixedHeight(40)
        trough.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        trough_layout = QHBoxLayout(trough)
        trough_layout.setContentsMargins(4, 3, 4, 3)
        trough_layout.setSpacing(2)
        self.web_buttons: dict[str, ThemedButton] = {}
        labels = (
            ("off", "Tắt", "Không mở cổng web"),
            ("lan", "LAN", "Chỉ thiết bị trong cùng mạng nội bộ"),
            ("tailscale", "Tailscale", "Thiết bị trong tailnet, kể cả 4G/5G"),
        )
        for key, label, tip in labels:
            button = ThemedButton(label, "ghost", tip, 32)
            button.setFont(theme.medium(9.5))
            button.set_radius(16)
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, k=key: self._set_web_mode(k))
            self.web_buttons[key] = button
            trough_layout.addWidget(button)
        mode_row.addWidget(trough, 0, Qt.AlignmentFlag.AlignVCenter)
        mode_row.addStretch(1)
        restart = make_button("Khởi động lại", "subtle", minimum_height=36)
        restart.setFont(theme.medium(9.5))
        restart.setToolTip("Dò lại IP và mở lại cổng web (khi mạng/Tailscale vừa đổi)")
        restart.clicked.connect(self._restart_web)
        mode_row.addWidget(restart, 0, Qt.AlignmentFlag.AlignVCenter)
        card.add_layout(mode_row)

        self.web_url_edit = AeroLineEdit()
        self.web_url_edit.setReadOnly(True)
        self.web_url_edit.set_read_only_look(True)
        self.web_url_edit.setPlaceholderText("Chưa bật cổng web")
        self.web_url_edit.setMinimumHeight(38)
        self.web_url_edit.setFont(theme.font(10.5, mono=True))
        copy = make_button("Sao chép", "subtle", minimum_height=38)
        copy.setFont(theme.medium(9.5))
        copy.clicked.connect(self._copy_web_url)
        url_row = QWidget()
        url_layout = QHBoxLayout(url_row)
        url_layout.setContentsMargins(0, 0, 0, 0)
        url_layout.setSpacing(8)
        url_layout.addWidget(self.web_url_edit, 1)
        url_layout.addWidget(copy, 0)
        card.add(Field(
            "Địa chỉ mở trên thiết bị khác",
            url_row,
            "LAN: chỉ trong cùng Wi-Fi. Tailscale: thiết bị phải đăng nhập cùng tailnet.",
        ))

        status_row = QHBoxLayout()
        status_row.setSpacing(9)
        self.web_dot = AeroIcon("globe", 10, box=20)
        status_row.addWidget(self.web_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.web_status = ElidedLabel("Cổng web đang tắt")
        self.web_status.setFont(theme.font(9, mono=True))
        muted(self.web_status, "text_muted")
        status_row.addWidget(self.web_status, 1)
        card.add_layout(status_row)
        self._sync_web_buttons()
        return card

    @Slot(str)
    def _set_web_mode(self, mode: str) -> None:
        mode = mode if mode in ("off", "lan", "tailscale") else "off"
        self._web_mode = mode
        self._sync_web_buttons()
        self._start_web(mode)

    def _start_web(self, mode: str) -> None:
        if mode == "off":
            self.web_gateway.stop()
            return
        self.web_gateway.start(
            mode,
            root=self._root_path(),
            tftp_port=self.port_spin.value(),
            lan_ip=discover_lan_ipv4(),
        )

    def _restart_web(self) -> None:
        mode = self._web_mode if self._web_mode in ("lan", "tailscale") else "lan"
        self._web_mode = mode
        self._sync_web_buttons()
        self._start_web(mode)

    def _restart_web_if_running(self) -> None:
        if self._web_mode in ("lan", "tailscale"):
            self._start_web(self._web_mode)

    @Slot(str, str)
    def _on_web_state(self, state: str, message: str) -> None:
        self.web_status.setText(message)
        self.status_bar.message.setText(message)
        if state == "running":
            self.web_url_edit.setText(self.web_gateway.url())
            self.web_dot.set_kind("globe", gel="green")
            return
        self.web_url_edit.clear()
        self.web_dot.set_kind("globe", gel="danger" if state in ("error", "occupied")
                              else "glass")
        if state in ("error", "occupied"):
            self._web_mode = "off"
            self._sync_web_buttons()
            self.toast.show_message(message, "err")
        elif state == "off":
            self._web_mode = "off"
            self._sync_web_buttons()

    @Slot(str)
    def _on_web_url(self, url: str) -> None:
        self._web_url = url
        if not url:
            self.web_url_edit.clear()

    def _sync_web_buttons(self) -> None:
        for key, button in self.web_buttons.items():
            active = key == self._web_mode
            button.setChecked(active)
            button.setVariant("seg_active" if active else "ghost")
            button.setFont(theme.bold(9.5) if active else theme.medium(9.5))

    def _copy_web_url(self) -> None:
        url = self.web_url_edit.text().strip()
        if not url:
            self.status_bar.message.setText(
                "Cổng web chưa chạy — chọn LAN hoặc Tailscale trước"
            )
            return
        QApplication.clipboard().setText(url)
        self.status_bar.message.setText(f"Đã sao chép {url}")

    def _autostart_web(self) -> None:
        mode = self._initial_web_mode
        if mode == "auto":
            mode = self._setting_text("web/mode", "lan")
        if mode not in ("lan", "tailscale"):
            return
        self._set_web_mode(mode)

    def _build_server_page(self) -> QWidget:
        content = QWidget()
        grid = self._page_layout(content)
        grid.addWidget(self._build_web_card())
        grid.addWidget(self._build_server_card())

        files = Card()
        self.files_header = CardHeader(
            "Thư mục gốc", "Nội dung đang được phục vụ. Bấm đúp để điền vào ô tải về.",
            icon="folder",
        )
        files.add(self.files_header)
        files.add(AeroSeparator())

        actions = QHBoxLayout()
        actions.setSpacing(9)
        self.files_hint = QLabel("")
        self.files_hint.setFont(theme.font(8.5))
        muted(self.files_hint, "text_subtle")
        actions.addWidget(self.files_hint, 1)
        refresh = make_button("Làm mới", "subtle", minimum_height=32)
        refresh.setFont(theme.medium(9.5))
        refresh.setToolTip("Đọc lại danh sách file trong thư mục gốc")
        refresh.clicked.connect(lambda: self._refresh_files(quiet=False))
        open_folder = make_button("Mở thư mục", "ghost", minimum_height=32)
        open_folder.setFont(theme.medium(9.5))
        open_folder.clicked.connect(self._open_root_folder)
        actions.addWidget(refresh)
        actions.addWidget(open_folder)
        files.add_layout(actions)

        self.files_table = DataTable(
            ["Tên file", "Kích thước", "Sửa lần cuối"],
            minimum_height=240,
            numeric_columns=(1,),
        )
        self.files_table.table.itemDoubleClicked.connect(self._on_file_activated)
        self.files_table.empty.actioned.connect(self._pick_root)
        files.add(self.files_table)
        grid.addWidget(files, 1)
        return self._page(content)

    def _build_server_card(self) -> Card:
        card = Card()
        self.server_header = CardHeader(
            "Cấu hình máy chủ",
            "Áp dụng khi bấm Khởi động. TID riêng cho mỗi phiên theo RFC 1350 §4.2.",
            icon="sliders",
        )
        card.add(self.server_header)
        card.add(AeroSeparator())

        self.host_edit = AeroLineEdit("0.0.0.0")
        self.host6_edit = AeroLineEdit("::")
        self.family_combo = ChevronComboBox()
        self.family_combo.addItems(["auto", "ipv4", "ipv6", "dual"])
        self.family_combo.setToolTip(
            "auto: suy ra từ địa chỉ; dual: mở cả IPv4 và IPv6 trên cùng cổng"
        )
        self.port_spin = NumberInput(1, 65535, 6969, width=90)
        self.root_edit = AeroLineEdit("files")
        self.root_edit.editingFinished.connect(lambda: self._refresh_files(quiet=True))
        self.root_edit.editingFinished.connect(self._restart_web_if_running)
        self.root_edit.textChanged.connect(self._sync_root_tooltip)
        self.root_edit.setToolTip("files")
        self.root_edit.setCursorPosition(len("files"))
        browse = make_button("Chọn...", "subtle", minimum_height=36)
        browse.setFont(theme.medium(9.5))
        browse.clicked.connect(self._pick_root)

        root_row = QWidget()
        root_layout = QHBoxLayout(root_row)
        root_layout.setSpacing(8)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(self.root_edit, 1)
        root_layout.addWidget(browse, 0)

        # Hàng lắng nghe: host chiếm 3/4, cổng 1/4 (đỡ chênh độ dài).
        listen_row = QHBoxLayout()
        listen_row.setSpacing(12)
        listen_row.addWidget(Field("Địa chỉ IPv4 lắng nghe", self.host_edit), 3)
        listen_row.addWidget(Field("Cổng UDP", self.port_spin, "69 cần quyền admin"), 1)
        card.add_layout(listen_row)

        family_row = QHBoxLayout()
        family_row.setSpacing(12)
        family_row.addWidget(Field("Họ địa chỉ", self.family_combo), 1)
        family_row.addWidget(Field("Địa chỉ IPv6", self.host6_edit, "dùng khi ipv6/dual"), 2)
        card.add_layout(family_row)

        card.add(Field("Thư mục gốc", root_row))

        # Các giới hạn server được căn đều theo một hàng.
        self.blksize_spin = NumberInput(8, 65464, 1468)
        self.max_clients_spin = NumberInput(1, 4096, 32)
        self.max_size_spin = NumberInput(
            0, 2_147_483_647, 0, suffix=" byte", special_text="không giới hạn"
        )
        self.max_total_size_spin = NumberInput(
            1, 2_147_483_647, DEFAULT_MAX_TOTAL_BYTES, suffix=" byte"
        )
        limits = QGridLayout()
        limits.setHorizontalSpacing(12)
        for column in range(4):
            limits.setColumnStretch(column, 1)
        limits.addWidget(Field("Blksize mặc định", self.blksize_spin, "8..65464"), 0, 0)
        limits.addWidget(Field("Client tối đa", self.max_clients_spin), 0, 1)
        limits.addWidget(
            Field("Giới hạn upload", self.max_size_spin, "0 = không giới hạn"), 0, 2
        )
        limits.addWidget(
            Field("Quota tổng", self.max_total_size_spin, "mặc định 500 MiB"), 0, 3
        )
        card.add_layout(limits)
        card.add(AeroSeparator())

        options_label = self._section_label("Tùy chọn")
        card.add(options_label)

        self.no_overwrite = AeroCheckBox("Không ghi đè")
        self.no_overwrite.setChecked(True)
        self.no_options = AeroCheckBox("Tắt option RFC 2347")
        self.allow_subdirs = AeroCheckBox("Cho phép thư mục con")
        self.low_rate = AeroCheckBox("Giới hạn 100 request/s")
        self.low_rate.setChecked(True)
        self.evict_oldest = AeroCheckBox("Xoá file cũ nhất khi đầy quota (nguy hiểm)")
        # Mặc định TẮT: tự xoá dữ liệu của người dùng phải là lựa chọn chủ động.
        self.evict_oldest.setChecked(False)
        toggles = QGridLayout()
        toggles.setHorizontalSpacing(24)
        toggles.setVerticalSpacing(8)
        toggles.setColumnStretch(0, 1)
        toggles.setColumnStretch(1, 1)
        toggles.addWidget(self.no_overwrite, 0, 0)
        toggles.addWidget(self.no_options, 0, 1)
        toggles.addWidget(self.allow_subdirs, 1, 0)
        toggles.addWidget(self.low_rate, 1, 1)
        toggles.addWidget(self.evict_oldest, 2, 0, 1, 2)
        card.add_layout(toggles)
        return card

    # ================================================== trang 3: Nhật ký ===
    def _build_log_page(self) -> QWidget:
        page = QWidget()
        page.setAutoFillBackground(False)
        page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(*PAGE_MARGINS)
        layout.setSpacing(16)

        toolbar_card = Card()
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("Nhật ký thời gian thực")
        title.setFont(theme.bold(theme.SIZE_CARD_TITLE))
        muted(title, "text")
        title_box.addWidget(title)
        self.log_count = QLabel("")
        self.log_count.setFont(theme.font(8.5))
        muted(self.log_count, "text_subtle")
        title_box.addWidget(self.log_count)
        toolbar.addLayout(title_box)
        toolbar.addStretch(1)

        self.log_filter = ChevronComboBox()
        self.log_filter.addItems(["Tất cả", "Thông tin", "Cảnh báo + lỗi"])
        self.log_filter.setFixedWidth(168)
        self.log_filter.setAccessibleName("Lọc mức nhật ký")
        self.log_filter.setAccessibleDescription(
            "Chọn Tất cả, Thông tin, hoặc Cảnh báo + lỗi"
        )
        self.log_filter.currentIndexChanged.connect(self._rebuild_log)
        toolbar.addWidget(self.log_filter, 0, Qt.AlignmentFlag.AlignVCenter)

        self.log_autoscroll = AeroCheckBox("Tự cuộn")
        self.log_autoscroll.setChecked(True)
        toolbar.addWidget(self.log_autoscroll, 0, Qt.AlignmentFlag.AlignVCenter)

        wireshark_button = make_button(
            "Mở Wireshark",
            "ghost",
            "Bắt UDP loopback, lọc riêng lưu lượng máy này để không lẫn multicast trên LAN.",
            minimum_height=32,
        )
        wireshark_button.setFont(theme.medium(9.5))
        wireshark_button.clicked.connect(self._open_wireshark)
        toolbar.addWidget(wireshark_button)

        bottom_button = make_button("Về cuối", "ghost", minimum_height=32)
        bottom_button.setFont(theme.medium(9.5))
        bottom_button.clicked.connect(self._scroll_log_to_end)
        toolbar.addWidget(bottom_button)

        save_button = make_button("Lưu ra file", "subtle", minimum_height=32)
        save_button.setFont(theme.medium(9.5))
        save_button.clicked.connect(self._save_log)
        clear_button = make_button("Xóa", "ghost", minimum_height=32)
        clear_button.setFont(theme.medium(9.5))
        clear_button.clicked.connect(self._clear_log)
        toolbar.addWidget(save_button)
        toolbar.addWidget(clear_button)
        toolbar_card.add_layout(toolbar)
        layout.addWidget(toolbar_card)

        self.log_tabs = QTabWidget()
        self.packet_table = QTableWidget(0, 4)
        self.packet_table.setHorizontalHeaderLabels(
            ["Thời gian", "Luồng", "Gói", "Chi tiết"]
        )
        self.packet_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.packet_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.packet_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.packet_table.setShowGrid(False)
        self.packet_table.verticalHeader().hide()
        self.packet_table.verticalHeader().setDefaultSectionSize(28)
        self.packet_table.setFont(theme.font(8.5, mono=True))
        header = self.packet_table.horizontalHeader()
        # KHÔNG dùng ResizeToContents cho bảng nhật ký gói: Qt đo lại toàn bộ
        # hàng mỗi lần có hàng mới (O(n)), và một transfer TFTP sinh hàng nghìn
        # gói — GUI sẽ đứng hình. Đặt bề rộng cố định (đo theo font) là đủ.
        metrics = QFontMetricsF(theme.font(8.5, mono=True))
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.packet_table.setColumnWidth(
            0, int(metrics.horizontalAdvance("00:00:00.000")) + 26
        )
        self.packet_table.setColumnWidth(
            1, int(metrics.horizontalAdvance("Server → Client")) + 30
        )
        self.packet_table.setColumnWidth(
            2, int(metrics.horizontalAdvance("OACK")) + 28
        )
        # Trạng thái trống có thiết kế thay cho một khung trắng rỗng: luồng gói
        # chỉ có dữ liệu khi bắt đầu truyền.
        self.packet_empty = EmptyState("log")
        self.packet_empty.configure(
            "Chưa có gói nào",
            "Luồng gói TFTP (RRQ/WRQ, DATA, ACK…) hiện ra ngay khi bắt đầu "
            "một phiên truyền.",
        )
        self.packet_page = QWidget()
        self.packet_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.packet_stack = QStackedLayout(self.packet_page)
        self.packet_stack.setContentsMargins(0, 0, 0, 0)
        self.packet_stack.addWidget(self.packet_empty)
        self.packet_stack.addWidget(self.packet_table)
        self.packet_stack.setCurrentWidget(self.packet_empty)
        self.log_tabs.addTab(self.packet_page, "Luồng gói TFTP")

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self._style_terminal()
        self.log_tabs.addTab(self.log_view, "Nhật ký ứng dụng")
        log_panel = Card(elevated=True)
        log_panel.add(self.log_tabs)
        layout.addWidget(log_panel, 1)

        note = QLabel(
            "Luồng gói hiển thị trao đổi do client trong GUI thực hiện. Để xem gói UDP "
            "trên mạng, mở Wireshark và bắt trên Npcap Loopback Adapter trước khi truyền."
        )
        note.setFont(theme.font(8.5))
        muted(note, "text_subtle")
        note.setWordWrap(True)
        layout.addWidget(note)
        return page

    def _style_terminal(self) -> None:
        theme.apply_text_edit_style(self.log_view, mono_size=9.0)

    # --------------------------------------------------------------- logging ---
    @Slot(float, str, str)
    def _on_packet(self, timestamp: float, flow: str, description: str) -> None:
        """Nhận gói vào buffer; GUI đổ vào bảng theo lô ở `_flush_packets`.

        Một transfer TFTP 5 MB sinh ~10.000 gói: chèn từng hàng + scroll từng
        gói làm event loop đứng hình hàng chục giây, kéo theo cả server TFTP
        (chạy cùng process) chậm/timeout. Gom lô 120 ms giữ bảng vẫn "realtime"
        mà chi phí gần như không đổi.
        """
        self._pending_packets.append((timestamp, flow, description))
        while len(self._pending_packets) > PACKET_BUFFER_MAX:
            self._pending_packets.popleft()
        if not self._packet_timer.isActive():
            self._packet_timer.start()

    @Slot()
    def _flush_packets(self) -> None:
        """Đổ buffer gói vào bảng một lần: cắt tràn theo lô, scroll một lần."""
        if not self._pending_packets:
            return
        pending = list(self._pending_packets)
        self._pending_packets.clear()
        if len(pending) > MAX_LOG_LINES:
            pending = pending[-MAX_LOG_LINES:]

        table = self.packet_table
        if self.packet_stack.currentWidget() is not table:
            self.packet_stack.setCurrentWidget(table)
        table.setUpdatesEnabled(False)
        try:
            overflow = table.rowCount() + len(pending) - MAX_LOG_LINES
            if overflow > 0:
                if overflow >= table.rowCount():
                    table.setRowCount(0)
                else:
                    # removeRow(0) rẻ hơn tưởng tượng (QTableWidget dịch con trỏ
                    # item): ~300 hàng ≈ 3 ms, đủ nhanh cho lô 120 ms.
                    for _ in range(overflow):
                        table.removeRow(0)
            for timestamp, flow, description in pending:
                packet_name, _, details = description.partition(" ")
                clock = time.strftime("%H:%M:%S", time.localtime(timestamp))
                time_text = f"{clock}.{int(timestamp % 1 * 1000):03d}"
                row = table.rowCount()
                table.insertRow(row)
                for column, value in enumerate((time_text, flow, packet_name, details)):
                    item = QTableWidgetItem(value)
                    if column < 3:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(row, column, item)
        finally:
            table.setUpdatesEnabled(True)
        self.log_tabs.setTabText(0, f"Luồng gói TFTP · {table.rowCount()}")
        if self.log_autoscroll.isChecked():
            table.scrollToBottom()

    @Slot()
    def _open_wireshark(self) -> None:
        executable = (
            shutil.which("wireshark") or shutil.which("Wireshark") or shutil.which("tshark")
        )
        if executable is None and sys.platform == "win32":
            for program_files in (
                os.environ.get("ProgramFiles", r"C:\Program Files"),
                os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            ):
                candidate = os.path.join(program_files, "Wireshark", "Wireshark.exe")
                if os.path.isfile(candidate):
                    executable = candidate
                    break
        if executable is None:
            message = "Không tìm thấy Wireshark. Hãy cài Wireshark hoặc thêm Wireshark vào PATH."
            self.status_bar.message.setText(message)
            self.toast.show_message(message, "err")
            return
        capture_args: list[str] = []
        port = self._bound_port()
        if sys.platform == "win32":
            # Npcap đặt dumpcap.exe cạnh Wireshark.exe; trên Linux/macOS tên
            # thiết bị loopback khác nên không đoán bừa, để người dùng chọn.
            dumpcap = os.path.join(os.path.dirname(executable), "dumpcap.exe")
            if os.path.isfile(dumpcap):
                try:
                    devices = subprocess.run(
                        [dumpcap, "-D"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=False,
                    )
                except (OSError, subprocess.SubprocessError):
                    devices = None
                if devices is not None and devices.returncode == 0:
                    for line in devices.stdout.splitlines():
                        if "loopback" in line.lower():
                            match = re.match(r"\s*(\d+)\.", line)
                            if match:
                                capture_args = [
                                    "-k",
                                    "-i",
                                    match.group(1),
                                    "-f",
                                    "udp and host 127.0.0.1",
                                ]
                                break
        wireshark_args = [
            "-Y",
            "udp && ip.addr == 127.0.0.1",
            "-d",
            f"udp.port=={port},tftp",
            *capture_args,
        ]
        try:
            subprocess.Popen([executable, *wireshark_args], close_fds=True)
        except OSError as exc:
            message = f"Không mở được Wireshark: {exc}"
            self.status_bar.message.setText(message)
            self.toast.show_message(message, "err")
            return
        message = "Wireshark đã bắt đầu capture UDP trên loopback."
        if not capture_args:
            message = (
                "Wireshark đã mở — chọn Npcap Loopback Adapter, bấm Start và dùng bộ lọc "
                "'udp && ip.addr == 127.0.0.1'."
            )
        self.status_bar.message.setText(message)
        self.toast.show_message("Đã mở Wireshark", "ok")

    @Slot(str, str)
    def _on_log(self, level: str, text: str) -> None:
        self._log_lines.append((level, text))
        self._append_log_line(level, text)
        overflow = len(self._log_lines) - MAX_LOG_LINES
        if overflow > 0:
            # Cắt phần đầu bằng cách xoá block, không dựng lại cả document:
            # bản cũ gọi `_refresh_log_view()` mỗi dòng sau khi đầy 1000 dòng,
            # tức O(n) cho từng dòng log và rất giật khi bật packet debug.
            del self._log_lines[:overflow]
            self._drop_log_blocks(overflow)
        self.log_count.setText(f"{len(self._log_lines)} dòng")
        self.activity.push(level, text)
        if self.log_autoscroll.isChecked():
            self._scroll_log_to_end()
        if self.log_filter.currentIndex() != 0:
            # Chỉ đổi visibility của block vừa thêm: rebuild toàn bộ mỗi dòng
            # là O(n) và làm nhật ký 1000 dòng giật khi đang bật bộ lọc.
            block = self.log_view.document().lastBlock()
            if block.isValid():
                block.setVisible(self._keep_level(self.log_filter.currentIndex(), level))
        if level in ("ERROR", "CRITICAL"):
            # ElidedLabel tự cắt bằng "…" theo bề rộng thật; cắt tay 90 ký tự
            # cuối chỉ giữ phần đuôi nên mất chính phần mô tả lỗi.
            self.status_bar.message.setText(text)

    @staticmethod
    def _log_color(level: str, tokens: dict[str, str]) -> str:
        return {
            "DEBUG": tokens["log_debug"],
            "INFO": tokens["log_info"],
            "WARNING": tokens["log_warning"],
            "ERROR": tokens["log_error"],
            "CRITICAL": tokens["log_error"],
        }.get(level, tokens["log_info"])

    def _append_log_line(self, level: str, text: str) -> None:
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        color = self._log_color(level, theme.current_tokens())
        self.log_view.append(f'<span style="color:{color}">{safe}</span>')
        block = self.log_view.document().lastBlock()
        if block.isValid():
            block.setUserData(_LogBlockData(level))

    def _drop_log_blocks(self, count: int) -> None:
        """Xoá `count` block đầu của log view (O(count), không dựng lại)."""
        document = self.log_view.document()
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        for _ in range(count):
            cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()

    def _refresh_log_view(self) -> None:
        """Vẽ lại toàn bộ log từ `_log_lines`: đổi màu theo theme + cắt tràn."""
        self.log_view.clear()
        for level, text in self._log_lines:
            self._append_log_line(level, text)
        self.log_count.setText(f"{len(self._log_lines)} dòng")
        self._rebuild_log()

    @staticmethod
    def _keep_level(mode: int, level: str) -> bool:
        """Bộ lọc mức: 0 = tất cả, 1 = thông tin, 2 = cảnh báo + lỗi."""
        if mode == 0:
            return True
        if mode == 1:
            return level in ("DEBUG", "INFO")
        return level in ("WARNING", "ERROR", "CRITICAL")

    @Slot()
    def _rebuild_log(self) -> None:
        """Lọc nhật ký theo mức độ chọn ở thanh công cụ."""
        mode = self.log_filter.currentIndex()
        block = self.log_view.document().begin()
        while block.isValid():
            data = block.userData()
            if not isinstance(data, _LogBlockData):
                # Block rỗng/không rõ mức (ví dụ dòng trống đầu tài liệu) chỉ
                # hiện khi chọn "Tất cả"; nếu không sẽ thành dòng ma khi lọc.
                block.setVisible(mode == 0)
            else:
                block.setVisible(self._keep_level(mode, data.level))
            block = block.next()

    @Slot()
    def _scroll_log_to_end(self) -> None:
        bar = self.log_view.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    @Slot()
    def _clear_log(self) -> None:
        self._log_lines.clear()
        self._pending_packets.clear()
        self._packet_timer.stop()
        self.log_view.clear()
        self.log_count.setText("")
        self.activity.clear()
        self.packet_table.setRowCount(0)
        self.packet_stack.setCurrentWidget(self.packet_empty)
        self.log_tabs.setTabText(0, "Luồng gói TFTP")

    @Slot()
    def _save_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu nhật ký", "tftp-gui.log", "Log file (*.log);;Text (*.txt)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.log_view.toPlainText())
        except OSError as exc:
            self.status_bar.message.setText(f"Không lưu được nhật ký: {exc}")
            return
        self.status_bar.message.setText(f"Đã lưu nhật ký: {path}")

    # ------------------------------------------------------------ navigation ---
    @Slot(int)
    def go_to(self, index: int) -> None:
        if index != self.stack.currentIndex():
            self.stack.drift_to(index)

    @Slot(int)
    def _on_page_changed(self, index: int) -> None:
        self.top_bar.select_nav(index)

    # ---------------------------------------------------------------- theme ---
    @Slot()
    def _toggle_theme(self) -> None:
        self._set_theme("light" if self.theme_name == "dark" else "dark")

    def _set_theme(self, name: str) -> None:
        """Áp theme (dùng cho cả nút đổi theme lẫn khôi phục QSettings)."""
        self.theme_name = "dark" if name == "dark" else "light"
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app, self.theme_name)
        scene.clear_cache()
        self.top_bar.set_theme_icon(self.theme_name)
        self._style_terminal()
        self._refresh_log_view()
        restyle_tree(self)
        self._restyle_token_labels()
        self._set_backgrounds()
        self._refresh_server_files()
        self.refresh_window_effects()
        self.update()
        self._settings_timer.start()

    def _restyle_token_labels(self) -> None:
        """Cập nhật lại màu QSS của các QLabel gắn token khi đổi theme.

        `muted()` ghi token vào property ``tokenColor``; nếu không vẽ lại thì
        chữ giữ màu của theme cũ (ví dụ xám nhạt trên nền tối).
        """
        tokens = theme.current_tokens()
        for label in self.findChildren(QLabel):
            key = label.property("tokenColor")
            if isinstance(key, str) and key in tokens:
                label.setStyleSheet(f"color: {tokens[key]};")

    def _set_backgrounds(self) -> None:
        """Giữ trang trong suốt (cảnh nền hiện qua) + ghim palette cho input."""
        for scroll in self.stack.findChildren(QScrollArea):
            scroll.setAutoFillBackground(False)
            scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            viewport = scroll.viewport()
            viewport.setAutoFillBackground(False)
            viewport.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            palette = viewport.palette()
            palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
            palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
            viewport.setPalette(palette)
            theme.apply_scroll_style(scroll)
        for index in range(self.stack.count()):
            page = self.stack.widget(index)
            if page is None:
                continue
            target = page.widget() if isinstance(page, QScrollArea) else page
            if target is None:
                continue
            target.setAutoFillBackground(False)
            target.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        for tabs in self.findChildren(QTabWidget):
            theme.apply_tabs_style(tabs)
        # Ô chữ / combo: control tự vẽ khung (aero_paint) được bỏ qua để không
        # bị QSS vẽ đè mất lớp kính bóng.
        for control in self.findChildren(QLineEdit):
            if getattr(control, "aero_paint", False):
                continue
            theme.apply_input_palette(control)
            theme.apply_input_style(control)
        for combo in self.findChildren(QComboBox):
            theme.apply_input_palette(combo)
            theme.apply_popup_style(combo)
            if not getattr(combo, "aero_paint", False):
                theme.apply_input_style(combo)
        for table in self.findChildren(QTableWidget):
            theme.apply_table_style(table)
            theme.apply_input_palette(table)
            theme.apply_input_palette(table.viewport())
            theme.apply_input_palette(table.horizontalHeader())
            theme.apply_input_palette(table.verticalHeader())
        for check in self.findChildren(QCheckBox):
            if isinstance(check, AeroCheckBox):
                continue
            theme.apply_check_style(check)
        self.update()

    # ---------------------------------------------------------------- server ---
    @Slot()
    def _pick_root(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục gốc", self.root_edit.text())
        if path:
            self.root_edit.setText(path)
            self.root_edit.setCursorPosition(len(path))
            self._refresh_files(quiet=False)
            self._restart_web_if_running()

    @Slot(str)
    def _sync_root_tooltip(self, text: str) -> None:
        self.root_edit.setToolTip(text)

    @Slot()
    def _open_root_folder(self) -> None:
        root = os.path.abspath(self.root_edit.text() or "files")
        if not os.path.isdir(root):
            self.status_bar.message.setText(f"Không tồn tại thư mục: {root}")
            return
        # QDesktopServices chạy trên mọi nền tảng; `os.startfile` chỉ có trên
        # Windows nên bản trước sẽ ném AttributeError trên Linux/macOS.
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(root)):
            self.status_bar.message.setText(f"Không mở được thư mục: {root}")

    def _bound_port(self) -> int:
        """Port listener thật nếu đã bind, ngược lại là port đang cấu hình."""
        thread = self.server_thread
        if thread is not None and thread.server.bound_port:
            return thread.server.bound_port
        if self.server is not None and self.server.bound_port:
            return self.server.bound_port
        return self.port_spin.value()

    @Slot()
    def _start_server(self) -> None:
        if self.server is not None:
            return
        root = os.path.abspath(self.root_edit.text().strip() or "files")
        if not os.path.isdir(root):
            self.status_bar.message.setText(f"Thư mục gốc không tồn tại: {root}")
            return

        try:
            server = TftpServer(
                self.host_edit.text().strip() or "0.0.0.0",
                self.port_spin.value(),
                root=root,
                blksize=self.blksize_spin.value(),
                allow_overwrite=not self.no_overwrite.isChecked(),
                enable_options=not self.no_options.isChecked(),
                max_clients=self.max_clients_spin.value(),
                max_file_size=self.max_size_spin.value() or None,
                max_total_bytes=self.max_total_size_spin.value(),
                evict_oldest=self.evict_oldest.isChecked(),
                allow_subdirs=self.allow_subdirs.isChecked(),
                max_requests_per_second=100 if self.low_rate.isChecked() else 1_000_000,
                family=cast(FamilyMode, self.family_combo.currentText()),
                host6=self.host6_edit.text().strip() or None,
            )
        except (OSError, ValueError) as exc:
            self.status_bar.message.setText(f"Không tạo được server: {exc}")
            self.top_bar.set_status("err", "Lỗi cấu hình")
            return

        self.server = server
        self._stopping = False
        self.server_thread = ServerThread(server, self)
        self.server_thread.ready.connect(self._on_server_ready)
        self.server_thread.failed.connect(self._on_server_failed)
        self.server_thread.finished.connect(self._on_server_stopped)
        self.server_thread.start()
        self._set_running(True)
        self.uptime.start()
        self.top_bar.set_status("warn", "Đang khởi động")
        port = self.port_spin.value()
        self.status_bar.message.setText(f"Đang lắng nghe trên {server.host}:{port}")
        self._refresh_files(quiet=True)
        self._use_running_server()

    @Slot(int)
    def _on_server_ready(self, port: int) -> None:
        self.top_bar.set_status("ok", f"Server đang chạy · :{port}")
        endpoints = []
        if self.server is not None and self.server.bound_addresses:
            endpoints = [f"udp://{item}" for item in self.server.bound_addresses]
        if not endpoints:
            endpoints = [f"udp://{self.host_edit.text()}:{port}"]
        self.status_bar.message.setText(f"Sẵn sàng phục vụ tại {', '.join(endpoints)}")

    @Slot(str)
    def _on_server_failed(self, message: str) -> None:
        self.top_bar.set_status("err", "Server lỗi")
        self.status_bar.message.setText(f"Server không chạy được: {message}")
        # Bind thất bại: phải xoá state, nếu không GUI tưởng server vẫn chạy,
        # nút "Khởi động" bị ẩn và mọi lần bấm sau đều return ngay.
        thread, self.server_thread = self.server_thread, None
        self.server = None
        self._stopping = False
        if thread is not None:
            thread.quit()
            thread.wait(3000)
        self.uptime.stop()
        self.hero_clock.setText("00:00")
        self._set_running(False)

    @Slot()
    def _stop_server(self) -> None:
        """Yêu cầu dừng server — không chặn UI.

        `serve_forever()` tự gọi `shutdown()` trong `finally` khi cờ stop được
        bật, nên chỉ cần đánh thức listener rồi chờ tín hiệu `finished`.
        """
        if self.server is None:
            self.status_bar.message.setText("Server đang tắt")
            return
        if self._stopping:
            return
        self._stopping = True
        self.status_bar.message.setText("Đang dừng server...")
        self.top_bar.set_status("warn", "Đang dừng")
        self._refresh_hero()
        self.server.request_stop()

    @Slot()
    def _on_server_stopped(self) -> None:
        """Chạy khi `ServerThread` kết thúc (thread đã tự shutdown xong)."""
        if self.server is None and not self._stopping:
            # Bind thất bại: `_on_server_failed` đã dọn state và báo lỗi, không
            # được ghi đè thông báo đó bằng "Server đã dừng".
            return
        thread, self.server_thread = self.server_thread, None
        self.server = None
        self._stopping = False
        if thread is not None:
            thread.quit()
            thread.wait(2000)
        self.uptime.stop()
        self.hero_clock.setText("00:00")
        self._set_running(False)
        self.top_bar.set_status("idle", "Server đang tắt")
        self.status_bar.message.setText("Server đã dừng")

    def _stop_server_blocking(self) -> None:
        """Dừng server và chờ thread kết thúc — chỉ dùng khi đóng cửa sổ."""
        if self.server is None:
            return
        self._stopping = True
        self.server.request_stop()
        thread = self.server_thread
        if thread is not None:
            thread.quit()
            thread.wait(5000)
        self.server = None
        self.server_thread = None
        self._stopping = False

    def _refresh_hero(self) -> None:
        """Vẽ lại hero theo trạng thái server: một nút chính + một nút phụ."""
        running = self.server is not None
        self.hero_start.setVisible(not running)
        self.hero_stop.setVisible(running)
        root_name = os.path.basename(self._root_path().rstrip("\\/")) or self._root_path()
        self.hero_root.setText(root_name)
        self.hero_root.setToolTip(self._root_path())
        if running:
            port = self._bound_port()
            endpoints = []
            if self.server is not None and self.server.bound_addresses:
                endpoints = [f"udp://{item}" for item in self.server.bound_addresses]
            if not endpoints:
                host = self.host_edit.text().strip() or "0.0.0.0"
                endpoints = [f"udp://{host}:{port}"]
            self.hero_title.setText(
                "Server đang dừng" if self._stopping else "Server đang phục vụ"
            )
            self.hero_detail.setText(
                f"Phục vụ {self._root_path()} trên {', '.join(endpoints)}"
            )
            self.hero_endpoint.setText(endpoints[0])
            self.hero_icon.set_kind("shield", gel="green")
        else:
            self.hero_title.setText("Server đang tắt")
            self.hero_detail.setText(
                "Bấm “Khởi động server” để phục vụ file trong thư mục gốc."
            )
            self.hero_endpoint.setText("chưa lắng nghe")
            self.hero_icon.set_kind("shield", gel="sky")

    def _set_running(self, running: bool) -> None:
        self._refresh_hero()
        for widget in (
            self.host_edit,
            self.host6_edit,
            self.family_combo,
            self.port_spin,
            self.root_edit,
            self.blksize_spin,
            self.max_clients_spin,
            self.max_size_spin,
            self.max_total_size_spin,
            self.no_overwrite,
            self.no_options,
            self.allow_subdirs,
            self.low_rate,
            self.evict_oldest,
        ):
            widget.setEnabled(not running)
        self.server_header.set_badge("ĐANG CHẠY" if running else "ĐÃ TẮT")
        self.stat_sessions.set_number(0, animate=False)

    # ----------------------------------------------------------------- files ---
    def _root_path(self) -> str:
        return os.path.abspath(self.root_edit.text().strip() or "files")

    def _scan_files(self) -> list[tuple[str, int, float]]:
        """File trong thư mục gốc mà server thật sự phục vụ được.

        Dùng đúng bộ lọc của `TftpServer.resolve_path` (qua `is_servable_name`)
        để bảng không hiện file có dấu tiếng Việt, file ẩn hay tên không hợp lệ
        — những thứ bấm vào sẽ chỉ nhận lỗi.
        """
        root = self._root_path()
        if not os.path.isdir(root):
            return []
        entries = []
        for name in os.listdir(root):
            if not is_servable_name(name):
                continue
            full = os.path.join(root, name)
            if not os.path.isfile(full):
                continue
            try:
                stat = os.stat(full)
            except OSError:
                continue
            entries.append((name, stat.st_size, stat.st_mtime))
        entries.sort(key=lambda item: item[0].lower())
        return entries

    def _skipped_files(self) -> int:
        """Số tên trong thư mục gốc mà server không phục vụ được (để báo UI)."""
        root = self._root_path()
        if not os.path.isdir(root):
            return 0
        try:
            names = os.listdir(root)
        except OSError:
            return 0
        return sum(
            1
            for name in names
            if os.path.isfile(os.path.join(root, name)) and not is_servable_name(name)
        )

    @Slot()
    def _refresh_files(self, quiet: bool = False) -> None:
        entries = self._scan_files()
        table = self.files_table
        if not os.path.isdir(self._root_path()):
            self.files_hint.setText(f"Không tìm thấy thư mục: {self._root_path()}")
            table.show_empty(
                "Không tìm thấy thư mục", self._root_path(), "Chọn thư mục…"
            )
            self._refresh_server_files()
            return

        table.clear_rows()
        for name, size, mtime in entries:
            table.add_row(
                [name, human_size(size), time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))],
                right_align=(1,),
            )

        total = sum(item[1] for item in entries)
        skipped = self._skipped_files()
        hint = f"{len(entries)} file · {human_size(total)}"
        if skipped:
            hint += f" · bỏ qua {skipped} tên không phục vụ được"
        self.files_hint.setText(hint)
        self.files_header.set_badge(f"{len(entries)} mục")
        self.stat_files.set_number(len(entries))
        self.stat_size.set_text(human_size(total))
        self.stat_blksize.set_number(self.blksize_spin.value())
        root_name = os.path.basename(self._root_path().rstrip("\\/")) or self._root_path()
        self.hero_root.setText(root_name)
        self.hero_root.setToolTip(self._root_path())
        if not quiet:
            self.status_bar.message.setText(f"Đã đọc {len(entries)} file trong thư mục gốc")
        self._refresh_server_files()

    @Slot()
    def _refresh_server_files(self) -> None:
        """Dựng lại bảng file trên server ở trang Truyền file."""
        table = self.server_files
        table.clear_rows()
        entries = self._scan_files()
        if not entries:
            if not os.path.isdir(self._root_path()):
                table.show_empty("Không tìm thấy thư mục", self._root_path())
            else:
                table.show_empty("Chưa có file", "Thư mục gốc đang trống.")
            return
        for name, size, _ in entries:
            table.add_row([name, human_size(size)], right_align=(1,))

    @Slot(int, int)
    def _on_server_file_clicked(self, row: int, _col: int) -> None:
        item = self.server_files.table.item(row, 0)
        if item is not None:
            self._quick_pick(item.text())

    @Slot(str)
    def _quick_pick(self, name: str) -> None:
        self.download_name.setText(name)
        if not self.download_save.text().strip():
            self.download_save.setText(os.path.basename(name))
        self.status_bar.message.setText(f"Đã chọn '{name}' — bấm Tải về để bắt đầu")

    @Slot()
    def _use_running_server(self) -> None:
        family = self.family_combo.currentText()
        if family in ("ipv6", "dual"):
            host = self.host6_edit.text().strip() or "::"
            if host == "::":
                host = "::1"
            host = f"[{host}]"
        else:
            host = self.host_edit.text().strip() or "0.0.0.0"
            if host in ("0.0.0.0", ""):
                host = "127.0.0.1"
        self.target_edit.setText(f"{host}:{self._bound_port()}")

    @Slot(QTableWidgetItem)
    def _on_file_activated(self, item: QTableWidgetItem) -> None:
        cell = self.files_table.table.item(item.row(), 0)
        if cell is None:
            return
        self._quick_pick(cell.text())
        self.go_to(PAGE_TRANSFER)

    @Slot(str)
    def _on_upload_dropped(self, path: str) -> None:
        self.upload_pick.setText(path)
        self.upload_remote.setText(os.path.basename(path))

    # ------------------------------------------------------------- transfers ---
    def _start_transfer(
        self, direction: str, client: TftpClient, source: str, target: str
    ) -> None:
        """Tương thích API cũ: mọi lượt truyền giờ đi qua hàng đợi."""
        self._enqueue_transfer(direction, client, source, target)

    def _enqueue_transfer(
        self, direction: str, client: TftpClient, source: str, target: str
    ) -> None:
        """Xếp việc vào hàng đợi FIFO; chạy ngay nếu chưa có phiên nào."""
        existing = getattr(client, "cancel_event", None)
        event = existing if isinstance(existing, threading.Event) else threading.Event()
        client.cancel_event = event
        self._transfer_queue.append(
            TransferJob(direction, client, source, target, event)
        )
        if self.transfer_thread is None:
            self._start_next_transfer()
            return
        self._refresh_transfer_controls()
        label = "tải" if direction == "download" else "gửi"
        self.status_bar.message.setText(
            f"Đã xếp hàng {label} '{os.path.basename(source)}' · "
            f"{len(self._transfer_queue)} việc chờ"
        )

    @Slot()
    def _start_next_transfer(self) -> None:
        """Khởi động việc kế tiếp nếu GUI đang rảnh và hàng đợi còn việc."""
        if self.transfer_thread is not None or not self._transfer_queue:
            self._refresh_transfer_controls()
            return
        job = self._transfer_queue.popleft()
        self._active_job = job
        download = job.direction == "download"

        thread = QThread(self)
        worker = TransferWorker(job.client, job.direction, job.source, job.target)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        # Xoá đối tượng Qt ngay khi thread kết thúc; nếu để lại, mỗi phiên
        # truyền sẽ giữ một QThread + worker sống tới khi đóng app.
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self.transfer_thread = thread
        self.transfer_worker = worker
        worker.progress.connect(
            self._on_download_progress if download else self._on_upload_progress
        )
        worker.finished_ok.connect(self._on_download_ok if download else self._on_upload_ok)
        worker.failed.connect(self._on_download_err if download else self._on_upload_err)
        worker.cancelled.connect(
            self._on_download_cancelled if download else self._on_upload_cancelled
        )
        worker.finished_ok.connect(self._transfer_done)
        worker.failed.connect(self._transfer_done)
        worker.cancelled.connect(self._transfer_finished_cancelled)

        bar = self.download_progress if download else self.upload_progress
        bar.reset()
        bar.set_busy(True)
        header = self.download_header if download else self.upload_header
        header.set_badge("ĐANG TẢI" if download else "ĐANG GỬI")
        (self.download_banner if download else self.upload_banner).clear()
        if download:
            self.download_status.setText(f"Đang tải '{job.source}' từ server...")
        else:
            self.upload_status.setText(
                f"Đang gửi '{os.path.basename(job.source)}' lên server..."
            )

        thread.start()
        self._refresh_transfer_controls()

    def _refresh_transfer_controls(self) -> None:
        """Cập nhật nhãn hàng đợi + trạng thái nút hủy/xóa hàng đợi."""
        active = self._active_job
        pending = len(self._transfer_queue)
        if active is None:
            text = "Không có phiên truyền nào"
        else:
            verb = "tải" if active.direction == "download" else "gửi"
            text = f"Đang {verb} '{os.path.basename(active.source)}'"
        text += f" · {pending} việc chờ" if pending else " · hàng đợi trống"
        self.queue_status.setText(text)
        self.cancel_button.setEnabled(active is not None)
        self.queue_clear_button.setEnabled(pending > 0)

    def _request_cancel(self) -> bool:
        """Set cancel_event của phiên đang chạy; trả False nếu không có."""
        job = self._active_job
        if job is None or self.transfer_thread is None:
            return False
        job.cancel_event.set()
        worker = self.transfer_worker
        if worker is not None and worker.cancel_event is not None:
            worker.cancel_event.set()
        return True

    @Slot()
    def _cancel_transfer(self) -> None:
        if not self._request_cancel():
            self.status_bar.message.setText("Không có phiên truyền nào để hủy")
            return
        self.cancel_button.setEnabled(False)
        self.queue_status.setText("Đang hủy phiên truyền...")
        self.status_bar.message.setText("Đang hủy phiên truyền theo yêu cầu...")

    @Slot()
    def _clear_transfer_queue(self) -> None:
        count = len(self._transfer_queue)
        if not count:
            self.status_bar.message.setText("Hàng đợi đang trống")
            return
        self._transfer_queue.clear()
        self._refresh_transfer_controls()
        self.status_bar.message.setText(f"Đã xóa {count} việc khỏi hàng đợi")

    @Slot()
    def _transfer_finished_cancelled(self) -> None:
        self._transfer_done("")

    @Slot(str)
    def _transfer_done(self, _result: str) -> None:
        if self._closing:
            return
        thread, self.transfer_thread = self.transfer_thread, None
        self.transfer_worker = None
        self._active_job = None
        if thread is not None:
            thread.quit()
            if not thread.wait(TRANSFER_JOIN_MS):
                # Hàng đợi không được treo GUI nếu worker bỏ qua cancel_event
                # (ví dụ client bên thứ ba); đây là lần cuối cùng ép dừng.
                thread.terminate()
                thread.wait(1000)
        self._start_next_transfer()

    def _target_host_port(self) -> tuple[str, int] | None:
        text = self.target_edit.text().strip() or "127.0.0.1:6969"
        try:
            return _parse_server(text)
        except ValueError as exc:
            self.status_bar.message.setText(f"Địa chỉ server không hợp lệ: {exc}")
            return None

    @Slot()
    def _start_download(self) -> None:
        name = self.download_name.text().strip()
        if not name:
            self.status_bar.message.setText("Cần nhập tên file cần tải")
            return
        target = self._target_host_port()
        if target is None:
            return
        save = self.download_save.text().strip() or os.path.basename(name) or "download.out"

        client = TftpClient(
            target[0],
            target[1],
            timeout=float(self.download_timeout.value()),
            retries=self.download_retries.value(),
            blksize=self.download_blksize.value(),
            mode=self.download_mode.currentText(),
        )
        self._enqueue_transfer("download", client, name, save)

    @Slot(int, object)
    def _on_download_progress(self, done: int, total: int | None) -> None:
        bar = self.download_progress
        bar.set_progress(done, total)
        if total:
            percent = min(100, int(done * 100 / total))
            self.download_status.setText(
                f"{percent}% · {human_size(done)} / {human_size(total)}"
            )
        else:
            self.download_status.setText(f"Đã tải {human_size(done)}")

    @Slot(str)
    def _on_download_ok(self, path: str) -> None:
        bar = self.download_progress
        bar.set_busy(False)
        bar.set_progress(1, 1)
        bar.set_state("ok")
        self.download_header.set_badge("XONG")
        self.download_status.setText(f"Đã lưu: {path}")
        self.status_bar.message.setText(f"Tải về thành công: {path}")
        self.toast.show_message(f"Tải về thành công: {path}", "ok")
        self._refresh_files(quiet=True)

    @Slot(str)
    def _on_download_err(self, message: str) -> None:
        self.download_progress.set_busy(False)
        self.download_progress.set_state("err")
        self.download_header.set_badge("LỖI")
        self.download_banner.set_message(message)
        self.download_status.setText(message)
        self.status_bar.message.setText(f"Tải về thất bại: {message}")
        self.toast.show_message(f"Tải về thất bại: {message}", "err")

    @Slot()
    def _on_download_cancelled(self) -> None:
        """Hủy là trạng thái trung tính: không banner lỗi, không traceback."""
        job = self._active_job
        name = job.source if job is not None else "file"
        self.download_progress.set_busy(False)
        self.download_progress.reset()
        self.download_header.set_badge("ĐÃ HỦY")
        self.download_banner.clear()
        self.download_status.setText(f"Đã hủy tải '{name}'")
        self.status_bar.message.setText(f"Đã hủy tải '{name}' theo yêu cầu")
        self.toast.show_message(f"Đã hủy tải '{name}'", "info")

    @Slot()
    def _start_upload(self) -> None:
        source = self.upload_pick.text().strip()
        if not source or not os.path.isfile(source):
            self.upload_pick.set_error("Chọn một file có thật trên đĩa")
            return
        self.upload_pick.set_error("")
        target = self._target_host_port()
        if target is None:
            return
        remote = self.upload_remote.text().strip() or os.path.basename(source)

        client = TftpClient(
            target[0],
            target[1],
            timeout=float(self.upload_timeout.value()),
            retries=self.upload_retries.value(),
            blksize=self.upload_blksize.value(),
            mode=self.upload_mode.currentText(),
        )
        self._enqueue_transfer("upload", client, source, remote)

    @Slot(int, object)
    def _on_upload_progress(self, done: int, total: int | None) -> None:
        bar = self.upload_progress
        bar.set_progress(done, total)
        if total:
            percent = min(100, int(done * 100 / total))
            self.upload_status.setText(
                f"{percent}% · {human_size(done)} / {human_size(total)}"
            )
        else:
            self.upload_status.setText(f"Đã gửi {human_size(done)}")

    @Slot(str)
    def _on_upload_ok(self, name: str) -> None:
        bar = self.upload_progress
        bar.set_busy(False)
        bar.set_progress(1, 1)
        bar.set_state("ok")
        self.upload_header.set_badge("XONG")
        self.upload_status.setText(f"Server đã lưu '{name}'")
        self.status_bar.message.setText(f"Gửi lên thành công: {name}")
        self.toast.show_message(f"Gửi lên thành công: {name}", "ok")
        self._refresh_files(quiet=True)

    @Slot(str)
    def _on_upload_err(self, message: str) -> None:
        self.upload_progress.set_busy(False)
        self.upload_progress.set_state("err")
        self.upload_header.set_badge("LỖI")
        self.upload_banner.set_message(message)
        self.upload_status.setText(message)
        self.status_bar.message.setText(f"Gửi lên thất bại: {message}")
        self.toast.show_message(f"Gửi lên thất bại: {message}", "err")

    @Slot()
    def _on_upload_cancelled(self) -> None:
        job = self._active_job
        name = os.path.basename(job.source) if job is not None else "file"
        self.upload_progress.set_busy(False)
        self.upload_progress.reset()
        self.upload_header.set_badge("ĐÃ HỦY")
        self.upload_banner.clear()
        self.upload_status.setText(f"Đã hủy gửi '{name}'")
        self.status_bar.message.setText(f"Đã hủy gửi '{name}' theo yêu cầu")
        self.toast.show_message(f"Đã hủy gửi '{name}'", "info")

    # ------------------------------------------------------------------ misc ---
    @Slot()
    def _on_tick(self) -> None:
        if self.server is None:
            return
        self.hero_clock.setText(motion.human_clock(self.uptime.seconds))
        self.stat_sessions.set_number(self.server.active_sessions, animate=False)

    # ----------------------------------------------------------------- intro ---
    def play_intro(self) -> None:
        """Chạy hiệu ứng mở app: cửa sổ mờ dần."""
        self.setWindowOpacity(0.0)
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(260)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(motion.out_cubic())
        fade.start()
        self._intro_fade = fade

    # ----------------------------------------------------------------- close ---
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - tên do Qt đặt
        # Ghi cấu hình lần cuối; sau đó hủy phiên đang chạy, bỏ hàng đợi và
        # join thread có giới hạn thời gian — không để cửa sổ treo.
        self._save_settings()
        self._closing = True
        if self._transfer_queue:
            self._transfer_queue.clear()
        self._request_cancel()
        self._refresh_transfer_controls()
        self._shutdown()
        super().closeEvent(event)

    def _shutdown(self) -> None:
        # Đóng cổng web trước: gateway là tiến trình con, phải dừng trước khi
        # bảng điều khiển Qt bị destroy (nếu không QProcess có thể bị huỷ giữa
        # chừng và để lại tiến trình giữ cổng 8080).
        self.web_gateway.shutdown()
        thread = self.transfer_thread
        if thread is not None:
            self._request_cancel()
            thread.quit()
            if not thread.wait(TRANSFER_CLOSE_JOIN_MS):
                # Worker không phản hồi cancel (client bên thứ ba): đây là
                # lần cuối cùng được phép ép dừng trước khi Qt destroy thread.
                thread.terminate()
                thread.wait(1000)
            self.transfer_thread = None
            self.transfer_worker = None
            self._active_job = None
        self._stop_server_blocking()
        self.log_bridge.detach()
