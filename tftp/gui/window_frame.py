"""Khung cửa sổ **không viền** + hiệu ứng kính mờ của Windows (DWM).

Vai trò tương đương `PySide6-Frameless-Window` nhưng viết trực tiếp bằng
``ctypes`` để không phải thêm dependency:

* bỏ thanh tiêu đề hệ điều hành (``FramelessWindowHint``) và tự vẽ khung kính
  bo góc + bóng đổ mềm;
* bật **blur-behind** của DWM giới hạn trong vùng bo góc
  (``DwmEnableBlurBehindWindow`` với ``DWM_BB_BLURREGION``) — nhờ region nên
  phần bóng đổ ngoài khung không bị làm mờ;
* đồng bộ dark-mode / viền / góc bo với DWM khi đổi theme;
* ``WM_NCHITTEST`` cho phép kéo giãn cửa sổ từ mép (kể cả khi widget con nằm
  sát mép), ``startSystemMove`` cho thanh tiêu đề tự vẽ (giữ Aero Snap);
* trên nền tảng khác (hoặc ``QT_QPA_PLATFORM=offscreen``) mọi hiệu ứng native
  tự tắt, app vẫn chạy bình thường.
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from . import scene, theme

IS_WINDOWS = sys.platform == "win32"
_OFFSCREEN = os.environ.get("QT_QPA_PLATFORM", "").lower() in {"offscreen", "minimal"}

# --- DWM / Win32 ---
DWM_BB_ENABLE = 0x00000001
DWM_BB_BLURREGION = 0x00000002
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_DONOTROUND = 1
DWMWA_COLOR_NONE = 0xFFFFFFFE

WM_NCHITTEST = 0x0084
HTLEFT, HTRIGHT, HTTOP, HTBOTTOM = 10, 11, 12, 15
HTTOPLEFT, HTTOPRIGHT, HTBOTTOMLEFT, HTBOTTOMRIGHT = 13, 14, 16, 17

_NO_EDGES = Qt.Edge(0)
_CURSOR_FOR_EDGES = {
    Qt.Edge.LeftEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.RightEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.RightEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeBDiagCursor,
    Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeBDiagCursor,
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
}
_HIT_CODE_FOR_EDGES = {
    Qt.Edge.LeftEdge | Qt.Edge.TopEdge: HTTOPLEFT,
    Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: HTBOTTOMLEFT,
    Qt.Edge.RightEdge | Qt.Edge.TopEdge: HTTOPRIGHT,
    Qt.Edge.RightEdge | Qt.Edge.BottomEdge: HTBOTTOMRIGHT,
    Qt.Edge.LeftEdge: HTLEFT,
    Qt.Edge.RightEdge: HTRIGHT,
    Qt.Edge.TopEdge: HTTOP,
    Qt.Edge.BottomEdge: HTBOTTOM,
}


class _DwmBlurBehind(ctypes.Structure):
    _fields_ = (
        ("dwFlags", wintypes.DWORD),
        ("fEnable", wintypes.BOOL),
        ("hRgnBlur", wintypes.HANDLE),
        ("fTransitionOnMaximized", wintypes.BOOL),
    )


def _dwm_api():
    if not IS_WINDOWS:
        return None
    try:
        return ctypes.windll.dwmapi
    except (AttributeError, OSError):  # pragma: no cover - máy không có DWM
        return None


def _gdi_api():
    if not IS_WINDOWS:
        return None
    try:
        return ctypes.windll.gdi32
    except (AttributeError, OSError):  # pragma: no cover
        return None


def _set_dwm_int(hwnd: int, attribute: int, value: int) -> bool:
    dwm = _dwm_api()
    if dwm is None:
        return False
    data = ctypes.c_int(int(value))
    try:
        result = dwm.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(attribute),
            ctypes.byref(data),
            ctypes.sizeof(data),
        )
    except (AttributeError, OSError):  # pragma: no cover
        return False
    return result == 0


def enable_blur(hwnd: int, width: int, height: int, radius: float) -> tuple[bool, int]:
    """Bật blur-behind trong vùng bo góc; trả ``(thành công, handle region)``.

    Region phải sống bằng hoặc lâu hơn hiệu ứng nên nơi gọi giữ handle lại và
    `DeleteObject` khi cửa sổ đổi kích thước/đóng.
    """
    if not IS_WINDOWS or width <= 0 or height <= 0:
        return (False, 0)
    dwm, gdi = _dwm_api(), _gdi_api()
    if dwm is None or gdi is None:
        return (False, 0)
    try:
        region = gdi.CreateRoundRectRgn(
            0, 0, int(width) + 1, int(height) + 1,
            max(1, int(radius * 2)), max(1, int(radius * 2)),
        )
        blur = _DwmBlurBehind(DWM_BB_ENABLE | DWM_BB_BLURREGION, True, region, False)
        result = dwm.DwmEnableBlurBehindWindow(wintypes.HWND(hwnd), ctypes.byref(blur))
    except (AttributeError, OSError, ValueError):  # pragma: no cover
        return (False, 0)
    if result != 0:
        _delete_region(region)
        return (False, 0)
    return (True, int(region))


def disable_blur(hwnd: int) -> None:
    dwm = _dwm_api()
    if dwm is None:
        return
    try:
        blur = _DwmBlurBehind(DWM_BB_ENABLE, False, None, False)
        dwm.DwmEnableBlurBehindWindow(wintypes.HWND(hwnd), ctypes.byref(blur))
    except (AttributeError, OSError):  # pragma: no cover
        pass


def _delete_region(region: int) -> None:
    gdi = _gdi_api()
    if gdi is None or not region:
        return
    try:
        gdi.DeleteObject(wintypes.HANDLE(region))
    except (AttributeError, OSError):  # pragma: no cover
        pass


# --------------------------------------------------------------------- window ---
class AeroFramelessWindow(QWidget):
    """Cửa sổ chính: không viền, khung kính bo góc, blur-behind tuỳ chọn."""

    FRAME_MARGIN = 12
    FRAME_RADIUS = 16.0
    SCENE_OPACITY = 0.93

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._region = 0
        self._blur_ready = False
        self._effects_armed = False
        # Trong lúc kéo giãn, cảnh nền dùng bản cache gần nhất (nhanh); khi
        # ngừng kéo mới dựng lại đúng kích thước.
        self._scene_precise = True
        self._resize_timer: QTimer | None = None
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        if not _OFFSCREEN:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setMouseTracking(True)

    # --------------------------------------------------------------- hình học ---
    def frame_margin(self) -> int:
        """Lề ngoài dùng để vẽ bóng đổ (0 khi phóng to/toàn màn hình)."""
        if _OFFSCREEN:
            return 0
        if self.isMaximized() or self.isFullScreen():
            return 0
        return self.FRAME_MARGIN

    def frame_radius(self) -> float:
        return 0.0 if self.frame_margin() == 0 else self.FRAME_RADIUS

    def frame_rect(self) -> QRectF:
        margin = float(self.frame_margin())
        return QRectF(self.rect()).adjusted(margin, margin, -margin, -margin)

    # ------------------------------------------------------------------ vẽ nền ---
    def paint_frame(self, painter: QPainter) -> None:
        """Vẽ bóng + cảnh nền bo góc + viền kính ngoài cùng của cửa sổ."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = self.frame_rect()
        if rect.width() <= 4 or rect.height() <= 4:
            return
        radius = self.frame_radius()

        if radius > 0:
            theme.draw_shadow(painter, rect, radius, strength=1.7, spread=13, offset_y=4.0)

        path = QPainterPath()
        if radius > 0:
            path.addRoundedRect(rect, radius, radius)
        else:
            path.addRect(rect)
        opacity = self.SCENE_OPACITY if radius > 0 else 1.0

        painter.save()
        painter.setClipPath(path)
        painter.translate(rect.topLeft())
        scene.paint_scene(
            painter,
            QRectF(0.0, 0.0, rect.width(), rect.height()),
            self.devicePixelRatioF(),
            opacity=opacity,
            precise=self._scene_precise,
        )
        painter.restore()

        # Viền kính ngoài: 1 px trắng + 1 px tối mảnh, đúng kiểu cửa sổ Aero.
        if radius > 0:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 170), 1.0))
            painter.drawPath(path)
            outer = QPainterPath()
            outer.addRoundedRect(rect.adjusted(-0.5, -0.5, 0.5, 0.5),
                                 radius + 0.5, radius + 0.5)
            painter.setPen(theme.pen(theme.with_alpha("#02243A", 90), 1.0))
            painter.drawPath(outer)

    def paintEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        painter = QPainter(self)
        self.paint_frame(painter)
        painter.end()

    # ----------------------------------------------------------- hiệu ứng DWM ---
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._effects_armed:
            self._effects_armed = True
            # hwnd chỉ tồn tại sau khi show; hẹn sang vòng lặp sự kiện cho chắc.
            QTimer.singleShot(0, self.refresh_window_effects)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.WindowStateChange,
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        ):
            QTimer.singleShot(0, self.refresh_window_effects)
            self.update()

    def refresh_window_effects(self) -> None:
        """Đồng bộ blur region + dark mode + góc bo của cửa sổ với DWM."""
        handle = self.windowHandle()
        if handle is None:
            return
        hwnd = int(handle.winId())
        if not hwnd:
            return
        dark = not theme.is_light()
        _set_dwm_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0)
        _set_dwm_int(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND)
        _set_dwm_int(hwnd, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE)

        if self._region:
            _delete_region(self._region)
            self._region = 0
        self._blur_ready = False
        if self.frame_margin() == 0:
            disable_blur(hwnd)
            return
        margin = self.frame_margin()
        ok, region = enable_blur(
            hwnd,
            max(1, self.width() - margin * 2),
            max(1, self.height() - margin * 2),
            self.frame_radius(),
        )
        self._region = region
        self._blur_ready = ok

    @property
    def blur_active(self) -> bool:
        return self._blur_ready

    def _schedule_effects(self) -> None:
        """Gộp nhiều lần resize thành một lần dựng lại blur region (tránh giật)."""
        timer = getattr(self, "_effects_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(180)
            timer.timeout.connect(self.refresh_window_effects)
            self._effects_timer = timer
        timer.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._schedule_effects()
        self._scene_precise = False
        if self._resize_timer is None:
            self._resize_timer = QTimer(self)
            self._resize_timer.setSingleShot(True)
            self._resize_timer.setInterval(220)
            self._resize_timer.timeout.connect(self._finish_resize)
        self._resize_timer.start()
        super().resizeEvent(event)

    def _finish_resize(self) -> None:
        """Hết kéo giãn: dựng lại cảnh nền đúng kích thước rồi vẽ lại một lần."""
        self._scene_precise = True
        self.update()

    # ------------------------------------------------------------ điều khiển ---
    def start_drag(self) -> bool:
        """Bắt đầu kéo cửa sổ bằng tay nắm tự vẽ (hỗ trợ Aero Snap)."""
        handle = self.windowHandle()
        if handle is None or _OFFSCREEN:
            return False
        try:
            return bool(handle.startSystemMove())
        except (AttributeError, RuntimeError):  # pragma: no cover
            return False

    def minimize_window(self) -> None:
        self.showMinimized()

    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.update()

    def close_window(self) -> None:
        self.close()

    # ---------------------------------------------------------------- resize ---
    def _resize_edges(self, local: QPoint) -> Qt.Edge:
        """Các cạnh cần kéo giãn theo vị trí chuột (0 nếu không ở mép)."""
        margin = self.frame_margin()
        if margin == 0:
            return _NO_EDGES
        grab = 6
        x, y = local.x(), local.y()
        width, height = self.width(), self.height()
        edges = _NO_EDGES
        if x <= margin + grab:
            edges |= Qt.Edge.LeftEdge
        if x >= width - margin - grab:
            edges |= Qt.Edge.RightEdge
        if y <= margin + grab:
            edges |= Qt.Edge.TopEdge
        if y >= height - margin - grab:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not _OFFSCREEN and self.frame_margin() > 0:
            edges = self._resize_edges(event.position().toPoint())
            self.setCursor(_CURSOR_FOR_EDGES.get(edges, Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not _OFFSCREEN:
            edges = self._resize_edges(event.position().toPoint())
            if edges != _NO_EDGES:
                handle = self.windowHandle()
                if handle is not None:
                    try:
                        handle.startSystemResize(edges)
                        event.accept()
                        return
                    except (AttributeError, RuntimeError):  # pragma: no cover
                        pass
        super().mousePressEvent(event)

    # -------------------------------------------------------------- native ---
    def nativeEvent(self, event_type, message):  # noqa: N802 - tên do Qt đặt
        """Hit-test mép cửa sổ để kéo giãn được cả khi widget con phủ kín mép.

        Lưu ý DPI: ``lParam`` của ``WM_NCHITTEST`` là toạ độ **điểm ảnh vật lý**
        của màn hình, còn hình học widget của Qt là toạ độ logic. Trên màn hình
        125 %/150 %, dùng thẳng ``mapFromGlobal(lParam)`` sẽ lệch ~20–25 % khiến
        vùng mép "ăn" vào tận giữa cửa sổ: mọi cú bấm ở dải bên phải bị Windows
        hiểu là kéo giãn viền (HTRIGHT) nên nút thu nhỏ/phóng to/đóng và các ô
        bên phải không bao giờ nhận được click. Vì vậy phải đổi sang toạ độ
        client vật lý (``ScreenToClient``) rồi chia cho devicePixelRatio.
        """
        if IS_WINDOWS and not _OFFSCREEN and event_type == b"windows_generic_MSG":
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_NCHITTEST and self.frame_margin() > 0:
                    x = ctypes.c_short(msg.lParam & 0xFFFF).value
                    y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                    point = wintypes.POINT(x, y)
                    user32 = ctypes.windll.user32
                    hwnd = wintypes.HWND(int(self.winId()))
                    if user32.ScreenToClient(hwnd, ctypes.byref(point)):
                        dpr = self.devicePixelRatioF() or 1.0
                        local = QPoint(
                            int(round(point.x / dpr)), int(round(point.y / dpr))
                        )
                        code = _HIT_CODE_FOR_EDGES.get(self._resize_edges(local))
                        if code is not None:
                            return True, code
            except Exception:  # noqa: BLE001 - nativeEvent không được ném lỗi
                # Qt gọi nativeEvent cho mọi thông điệp Windows; một ngoại lệ ở
                # đây có thể làm app chết. Bỏ qua và trả lại xử lý mặc định.
                return super().nativeEvent(event_type, message)
        return super().nativeEvent(event_type, message)

    # ---------------------------------------------------------------- đóng ---
    def closeEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        handle = self.windowHandle()
        if handle is not None:
            disable_blur(int(handle.winId()))
        if self._region:
            _delete_region(self._region)
            self._region = 0
        super().closeEvent(event)


__all__ = ["AeroFramelessWindow", "disable_blur", "enable_blur"]
