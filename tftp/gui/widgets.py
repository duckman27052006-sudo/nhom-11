"""Bộ widget **Frutiger Aero** tự vẽ bằng `QPainter`.

Mỗi control ở đây kế thừa lớp chuẩn của Qt (để giữ nguyên hành vi, signal và
accessibility) rồi override ``paintEvent`` theo cấu trúc 4 lớp:

    1. nền gradient dọc (sáng trên → đậm dưới),
    2. gloss nửa trên (:class:`QPainterPath` bo góc, ~48 % chiều cao),
    3. viền kép (1 px sáng bên trong + 1 px tối bên ngoài),
    4. quầng sáng / bóng đổ mềm (tăng dần khi hover bằng `QVariantAnimation`).

Nhờ vậy nút bấm, ô nhập, thanh tiến trình… đều có cảm giác "nhựa trong" của
Windows Vista/7 mà vẫn là widget Qt thật: Tab được, Space kích hoạt được, có
`accessibleName`, chạy đúng ở High-DPI vì mọi hình học dùng `QRectF`.

Quy ước hiệu năng (xem thêm ``theme``): pen/brush/font/gradient đều cache; mọi
animation là `QVariantAnimation` 150–1700 ms với easing OutCubic/OutBack.
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFontMetricsF,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import motion, theme

RADIUS_CARD = 18.0
RADIUS_PANEL = 16.0
RADIUS_CONTROL = 11.0

BUTTON_KINDS = {
    "primary": "aqua",
    "success": "green",
    "danger": "danger",
    "warning": "gold",
    "subtle": "glass",
    "seg_active": "glass",
    "nav_active": "glass",
    "ghost": "glass",
    "tertiary": "glass",
}


# ------------------------------------------------------------------- icons ---
def glyph_path(kind: str, center: QPointF, u: float) -> QPainterPath:
    """Đường vẽ glyph một nét; dùng chung cho icon badge, nút và brand orb."""
    # Bí danh cho tên icon dùng ở UI (download/save = mũi tên xuống…).
    kind = {"download": "down", "save": "down", "send": "upload",
            "open": "folder"}.get(kind, kind)
    path = QPainterPath()
    cx, cy = center.x(), center.y()
    if kind == "drop":
        path.moveTo(cx, cy - u)
        path.cubicTo(cx + u * 0.72, cy - u * 0.24, cx + u * 0.78, cy + u * 0.5,
                     cx, cy + u * 0.95)
        path.cubicTo(cx - u * 0.78, cy + u * 0.5, cx - u * 0.72, cy - u * 0.24,
                     cx, cy - u)
        path.closeSubpath()
    elif kind == "down":
        path.moveTo(cx, cy - u * 0.95)
        path.lineTo(cx, cy + u * 0.62)
        path.moveTo(cx - u * 0.52, cy + u * 0.12)
        path.lineTo(cx, cy + u * 0.66)
        path.lineTo(cx + u * 0.52, cy + u * 0.12)
        path.moveTo(cx - u * 0.72, cy + u * 0.95)
        path.lineTo(cx + u * 0.72, cy + u * 0.95)
    elif kind == "up":
        path.moveTo(cx, cy + u * 0.95)
        path.lineTo(cx, cy - u * 0.62)
        path.moveTo(cx - u * 0.52, cy - u * 0.12)
        path.lineTo(cx, cy - u * 0.66)
        path.lineTo(cx + u * 0.52, cy - u * 0.12)
        path.moveTo(cx - u * 0.72, cy - u * 0.95)
        path.lineTo(cx + u * 0.72, cy - u * 0.95)
    elif kind == "upload":
        path.moveTo(cx, cy + u * 0.1)
        path.lineTo(cx, cy - u * 0.9)
        path.moveTo(cx - u * 0.5, cy - u * 0.4)
        path.lineTo(cx, cy - u * 0.94)
        path.lineTo(cx + u * 0.5, cy - u * 0.4)
        path.moveTo(cx - u * 0.85, cy + u * 0.42)
        path.lineTo(cx - u * 0.85, cy + u * 0.92)
        path.lineTo(cx + u * 0.85, cy + u * 0.92)
        path.lineTo(cx + u * 0.85, cy + u * 0.42)
    elif kind == "chevron-right":
        path.moveTo(cx - u * 0.42, cy - u * 0.72)
        path.lineTo(cx + u * 0.42, cy)
        path.lineTo(cx - u * 0.42, cy + u * 0.72)
    elif kind == "chevron-down":
        path.moveTo(cx - u * 0.72, cy - u * 0.36)
        path.lineTo(cx, cy + u * 0.36)
        path.lineTo(cx + u * 0.72, cy - u * 0.36)
    elif kind == "log":
        for row in (-0.55, 0.0, 0.55):
            y = cy + u * row
            path.moveTo(cx - u * 0.9, y)
            path.lineTo(cx + u * 0.9, y)
    elif kind == "refresh":
        path.arcMoveTo(cx - u * 0.82, cy - u * 0.82, u * 1.64, u * 1.64, 40)
        path.arcTo(cx - u * 0.82, cy - u * 0.82, u * 1.64, u * 1.64, 40, 285)
        path.moveTo(cx + u * 0.72, cy - u * 0.76)
        path.lineTo(cx + u * 0.86, cy - u * 0.16)
        path.lineTo(cx + u * 0.26, cy - u * 0.28)
    elif kind == "folder":
        path.moveTo(cx - u * 0.95, cy - u * 0.42)
        path.lineTo(cx - u * 0.95, cy + u * 0.72)
        path.lineTo(cx + u * 0.95, cy + u * 0.72)
        path.lineTo(cx + u * 0.95, cy - u * 0.16)
        path.lineTo(cx + u * 0.12, cy - u * 0.16)
        path.lineTo(cx - u * 0.14, cy - u * 0.42)
        path.closeSubpath()
    elif kind == "file":
        path.moveTo(cx - u * 0.62, cy - u * 0.95)
        path.lineTo(cx + u * 0.22, cy - u * 0.95)
        path.lineTo(cx + u * 0.64, cy - u * 0.52)
        path.lineTo(cx + u * 0.64, cy + u * 0.95)
        path.lineTo(cx - u * 0.62, cy + u * 0.95)
        path.closeSubpath()
        path.moveTo(cx + u * 0.22, cy - u * 0.95)
        path.lineTo(cx + u * 0.22, cy - u * 0.52)
        path.lineTo(cx + u * 0.64, cy - u * 0.52)
    elif kind == "x":
        path.moveTo(cx - u * 0.6, cy - u * 0.6)
        path.lineTo(cx + u * 0.6, cy + u * 0.6)
        path.moveTo(cx + u * 0.6, cy - u * 0.6)
        path.lineTo(cx - u * 0.6, cy + u * 0.6)
    elif kind == "check":
        path.moveTo(cx - u * 0.62, cy + u * 0.04)
        path.lineTo(cx - u * 0.16, cy + u * 0.52)
        path.lineTo(cx + u * 0.66, cy - u * 0.48)
    elif kind == "globe":
        path.addEllipse(QPointF(cx, cy), u * 0.95, u * 0.95)
        path.moveTo(cx - u * 0.95, cy)
        path.lineTo(cx + u * 0.95, cy)
        path.addEllipse(QPointF(cx, cy), u * 0.42, u * 0.95)
    elif kind == "sliders":
        for y_off, knob in ((-0.52, -0.32), (0.02, 0.34), (0.56, -0.08)):
            y = cy + u * y_off
            path.moveTo(cx - u * 0.92, y)
            path.lineTo(cx + u * 0.92, y)
            path.addEllipse(QPointF(cx + u * knob, y), u * 0.16, u * 0.16)
    elif kind == "gear":
        path.addEllipse(QPointF(cx, cy), u * 0.32, u * 0.32)
        for step in range(8):
            angle = math.radians(step * 45.0)
            path.moveTo(cx + u * 0.54 * math.cos(angle), cy + u * 0.54 * math.sin(angle))
            path.lineTo(cx + u * 0.94 * math.cos(angle), cy + u * 0.94 * math.sin(angle))
    elif kind == "clock":
        path.addEllipse(QPointF(cx, cy), u * 0.9, u * 0.9)
        path.moveTo(cx, cy - u * 0.52)
        path.lineTo(cx, cy)
        path.lineTo(cx + u * 0.46, cy + u * 0.24)
    elif kind == "shield":
        path.moveTo(cx, cy - u * 0.95)
        path.lineTo(cx + u * 0.82, cy - u * 0.6)
        path.lineTo(cx + u * 0.82, cy + u * 0.12)
        path.cubicTo(cx + u * 0.8, cy + u * 0.62, cx + u * 0.36, cy + u * 0.86,
                     cx, cy + u)
        path.cubicTo(cx - u * 0.36, cy + u * 0.86, cx - u * 0.8, cy + u * 0.62,
                     cx - u * 0.82, cy + u * 0.12)
        path.lineTo(cx - u * 0.82, cy - u * 0.6)
        path.closeSubpath()
    elif kind == "bolt":
        path.moveTo(cx + u * 0.18, cy - u * 0.95)
        path.lineTo(cx - u * 0.52, cy + u * 0.12)
        path.lineTo(cx - u * 0.02, cy + u * 0.12)
        path.lineTo(cx - u * 0.2, cy + u * 0.95)
        path.lineTo(cx + u * 0.52, cy - u * 0.12)
        path.lineTo(cx + u * 0.02, cy - u * 0.12)
        path.closeSubpath()
    elif kind == "leaf":
        path.moveTo(cx - u * 0.85, cy + u * 0.8)
        path.cubicTo(cx - u * 0.9, cy - u * 0.2, cx - u * 0.1, cy - u * 0.95,
                     cx + u * 0.9, cy - u * 0.9)
        path.cubicTo(cx + u * 0.85, cy + u * 0.1, cx + u * 0.1, cy + u * 0.9,
                     cx - u * 0.85, cy + u * 0.8)
        path.moveTo(cx - u * 0.7, cy + u * 0.62)
        path.cubicTo(cx - u * 0.2, cy + u * 0.2, cx + u * 0.2, cy - u * 0.2,
                     cx + u * 0.62, cy - u * 0.62)
    elif kind == "sun":
        path.addEllipse(QPointF(cx, cy), u * 0.42, u * 0.42)
        for step in range(8):
            angle = math.radians(step * 45.0)
            path.moveTo(cx + u * 0.66 * math.cos(angle), cy + u * 0.66 * math.sin(angle))
            path.lineTo(cx + u * 0.95 * math.cos(angle), cy + u * 0.95 * math.sin(angle))
    elif kind == "moon":
        # Trăng lưỡi liềm: cung ngoài bên trái + cung trong lõm, mở về bên phải.
        path.moveTo(cx + u * 0.42, cy - u * 0.92)
        path.cubicTo(cx - u * 0.92, cy - u * 0.78, cx - u * 0.92, cy + u * 0.72,
                     cx + u * 0.42, cy + u * 0.9)
        path.cubicTo(cx - u * 0.2, cy + u * 0.52, cx - u * 0.2, cy - u * 0.56,
                     cx + u * 0.42, cy - u * 0.92)
        path.closeSubpath()
    else:  # "dot" và kind lạ
        path.addEllipse(QPointF(cx, cy), u * 0.42, u * 0.42)
    return path


_ICON_KIND = {
    "download": "aqua",
    "down": "aqua",
    "upload": "green",
    "up": "green",
    "folder": "gold",
    "file": "sky",
    "globe": "aqua",
    "sliders": "sky",
    "log": "lime",
    "gear": "sky",
    "shield": "green",
    "clock": "sky",
    "bolt": "gold",
    "leaf": "green",
    "refresh": "aqua",
}


class AeroIcon(QWidget):
    """Icon **skeuomorphic**: badge gel bóng + glyph trắng nổi có đổ bóng.

    Không dùng icon nét mảnh/flat: badge là gradient 5 stop có gloss, glyph có
    bóng tối 1 px phía dưới và highlight trắng phía trên để tạo cảm giác khắc
    nổi trên nhựa trong.
    """

    def __init__(
        self,
        kind: str = "dot",
        size: int = 18,
        parent: QWidget | None = None,
        *,
        box: int = 0,
        gel: str | None = None,
        color: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind
        self._size = size
        self._box = box
        self._gel = gel or _ICON_KIND.get(kind, "aqua")
        self._color = color
        edge = box if box > 0 else size
        self.setFixedSize(edge, edge)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_kind(self, kind: str, *, gel: str | None = None) -> None:
        self._kind = kind
        if gel is not None:
            self._gel = gel
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect())
        if self._box:
            theme.draw_orb(painter, outer.adjusted(0.5, 0.5, -0.5, -0.5), kind=self._gel)
        glyph_rect = outer.adjusted(
            outer.width() * 0.24, outer.height() * 0.24,
            -outer.width() * 0.24, -outer.height() * 0.24,
        )
        center = glyph_rect.center()
        arm = min(glyph_rect.width(), glyph_rect.height()) / 2
        path = glyph_path(self._kind, center, arm)

        color = self._color or "#FFFFFF"
        # Bóng đổ của glyph (khắc nổi) rồi tới nét chính, cuối cùng là highlight.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(theme.pen(theme.with_alpha("#02202F", 110), max(1.6, arm * 0.26)))
        painter.drawPath(path.translated(0.0, 1.0))
        glyph_grad = QLinearGradient(
            QPointF(center.x(), glyph_rect.top()),
            QPointF(center.x(), glyph_rect.bottom()),
        )
        glyph_grad.setColorAt(0.0, theme.qcolor("#FFFFFF"))
        glyph_grad.setColorAt(0.55, theme.qcolor(color))
        glyph_grad.setColorAt(1.0, theme.with_alpha(color, 215))
        pen = QPen(glyph_grad, max(1.5, arm * 0.24))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        if self._kind in {"bolt", "leaf", "shield", "drop"}:
            painter.setBrush(pen.brush())
            painter.drawPath(path)
        painter.end()


class BrandOrb(QWidget):
    """Logo: quả cầu gel xanh dương + giọt nước khắc nổi (`.brand__orb`)."""

    def __init__(self, size: int = 40, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        theme.draw_brand_orb(painter, rect)
        # Giọt nước trắng có bóng: biểu tượng truyền file.
        path = glyph_path("drop", rect.center(), rect.width() * 0.24)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(theme.pen(theme.with_alpha("#02304A", 90), 2.6))
        painter.drawPath(path.translated(0.0, 1.0))
        painter.setPen(theme.pen("#FFFFFF", 2.2))
        painter.drawPath(path)
        painter.end()


# ----------------------------------------------------------------- surfaces ---
class AeroSurface(QFrame):
    """Panel kính nền cho mọi khối giao diện.

    Tham số giữ tương thích với bản cũ (`Surface`) để nơi gọi cũ vẫn dùng được:
    ``bg_key`` (token màu nền phụ), ``radius``, ``shadow``, ``hover``, ``inset``.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        bg_key: str = "surface",
        border_key: str = "border",
        radius: float = RADIUS_PANEL,
        shadow: bool = False,
        hover: bool = False,
        border_sides: tuple[bool, bool, bool, bool] = (True, True, True, True),
        inset: tuple[int, int, int, int] | None = None,
        tint: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._bg_key = bg_key
        self._border_key = border_key
        self._radius = radius
        self._shadow = shadow
        self._hover_enabled = hover
        self._sides = border_sides
        self._inset = inset
        self._tint = tint
        self._lift = 0.0
        self._anim: QVariantAnimation | None = None
        if hover:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    # ----------------------------------------------------------------- vẽ ---
    def frame_rect(self) -> QRectF:
        rect = QRectF(self.rect())
        if self._inset is not None:
            left, top, right, bottom = self._inset
            rect = rect.adjusted(left, top, -right, -bottom)
        return rect.adjusted(1.0, 1.0, -1.0, -1.0)

    def paintEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        tokens = theme.current_tokens()
        rect = self.frame_rect()
        if rect.width() <= 2 or rect.height() <= 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._shadow:
            theme.draw_shadow(painter, rect, self._radius, strength=1.0 + 0.3 * self._lift)
        elif self._lift > 0:
            theme.draw_shadow(painter, rect, self._radius, strength=0.45 * self._lift,
                              spread=6, offset_y=2.0)

        tint: str | QColor | None = self._tint
        if tint is None and self._bg_key != "surface":
            tint = tokens[self._bg_key]
            color = theme.qcolor(tint)
            if color.alpha() == 255:
                color.setAlpha(150)
            tint = color
        theme.draw_panel(painter, rect, self._radius, tint=tint)

        if self._hover_enabled and self._lift > 0:
            theme.soft_glow(
                painter,
                QPointF(rect.center().x(), rect.top() + rect.height() * 0.1),
                rect.width() * 0.55,
                theme.with_alpha("#B6F2FF", int(38 * self._lift)),
            )
            painter.setPen(theme.pen(theme.with_alpha(tokens["glass_shine"],
                                                       int(120 * self._lift)), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5),
                                    self._radius, self._radius)
        painter.end()

    # --------------------------------------------------------------- hover ---
    def enterEvent(self, event) -> None:  # noqa: N802
        if self._hover_enabled:
            self._animate_lift(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_enabled:
            self._animate_lift(0.0)
        super().leaveEvent(event)

    def _animate_lift(self, target: float) -> None:
        if self._anim is None:
            self._anim = QVariantAnimation(self)
            self._anim.setDuration(motion.DUR_BASE)
            self._anim.setEasingCurve(motion.out_cubic())
            self._anim.valueChanged.connect(self._apply_lift)
        self._anim.stop()
        self._anim.setStartValue(self._lift)
        self._anim.setEndValue(target)
        self._anim.start()

    def _apply_lift(self, value: float) -> None:
        self._lift = float(value)
        self.update()

    def restyle(self) -> None:
        self.update()


class AeroGlassCard(AeroSurface):
    """Thẻ kính chứa nội dung, bo 18 px, có bóng mềm khi `elevated`."""

    def __init__(self, parent: QWidget | None = None, *, elevated: bool = False,
                 radius: float = RADIUS_CARD) -> None:
        super().__init__(parent, radius=radius, shadow=elevated)
        self._body = QVBoxLayout(self)
        self._body.setContentsMargins(22, 20, 22, 22)
        self._body.setSpacing(14)

    def add(self, widget: QWidget) -> QWidget:
        self._body.addWidget(widget)
        return widget

    def add_layout(self, layout) -> None:
        self._body.addLayout(layout)

    def add_stretch(self, factor: int = 1) -> None:
        self._body.addStretch(factor)

    def body(self) -> QVBoxLayout:
        return self._body


class AeroSeparator(QWidget):
    """Đường kẻ mảnh kiểu kính: sáng trên, tối dưới — tách header khỏi thân."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(3)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 150), 1.0))
        painter.drawLine(QPointF(2.0, 1.0), QPointF(w - 2.0, 1.0))
        painter.setPen(theme.pen(theme.with_alpha(theme.current_tokens()["shadow"], 60), 1.0))
        painter.drawLine(QPointF(2.0, 2.0), QPointF(w - 2.0, 2.0))
        painter.end()


# ------------------------------------------------------------------ buttons ---
class AeroGlossyButton(QPushButton):
    """Nút gel bóng: hover 150 ms, nhấn lún 1 px + scale 0.98, viền phát sáng.

    Biến thể: ``primary`` / ``success`` / ``danger`` / ``warning`` / ``subtle`` /
    ``seg_active`` / ``ghost`` / ``tertiary``; rỗng = nút kính viền mảnh.
    """

    def __init__(
        self,
        text: str = "",
        variant: str = "",
        tooltip: str = "",
        minimum_height: int = 38,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._variant = variant
        self._radius: float | None = None
        self._icon_kind = ""
        self._hover = 0.0
        self._glow = 0.0
        self._anim: QVariantAnimation | None = None
        if tooltip:
            self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(minimum_height)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # Font thật của widget phải khớp font vẽ tay để sizeHint đúng.
        self.setFont(theme.bold(10))
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    # --------------------------------------------------------------- API ---
    def setVariant(self, variant: str) -> None:  # noqa: N802 - đồng bộ Qt API
        self._variant = variant
        self.update()

    def variant(self) -> str:
        return self._variant

    def set_radius(self, radius: float | None) -> None:
        self._radius = radius
        self.update()

    def set_icon(self, kind: str) -> None:
        self._icon_kind = kind
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - tên do Qt đặt
        metrics = QFontMetricsF(self.font())
        extra = 46 if self._icon_kind else 34
        width = int(metrics.horizontalAdvance(self.text()) + extra)
        return QSize(max(width, 84), max(self.minimumHeight(), int(metrics.height() + 20)))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    # -------------------------------------------------------------- hover ---
    def enterEvent(self, event) -> None:  # noqa: N802
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._animate(0.0)
        super().leaveEvent(event)

    def _animate(self, target: float) -> None:
        if self._anim is None:
            self._anim = QVariantAnimation(self)
            self._anim.setDuration(150)
            self._anim.setEasingCurve(motion.out_cubic())
            self._anim.valueChanged.connect(self._apply_hover)
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def _apply_hover(self, value: float) -> None:
        self._hover = float(value)
        self._glow = self._hover
        self.update()

    # ---------------------------------------------------------------- vẽ ---
    def paintEvent(self, event) -> None:  # noqa: N802 - tên do Qt đặt
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        if pressed:
            # scale 0.98 quanh tâm + lún 1 px: cảm giác nút nhựa bị ấn.
            cx, cy = rect.center().x(), rect.center().y()
            rect = QRectF(cx - rect.width() * 0.49, cy - rect.height() * 0.49,
                          rect.width() * 0.98, rect.height() * 0.98)
            rect.translate(0.0, 0.8)
        if not enabled:
            painter.setOpacity(0.62)

        radius = self._radius if self._radius is not None else min(12.0, rect.height() / 2)
        kind = BUTTON_KINDS.get(self._variant, "glass")
        outlined = self._variant == ""
        ghost = self._variant in ("ghost", "secondary", "tertiary") and not self.isChecked()

        if not enabled:
            # Nút bị khoá: bề mặt kính xám, không phải gel đỏ mờ (đọc như lỗi).
            theme.draw_panel(painter, rect, radius)
            text_color = t["text_subtle"]
            ghost = True
            outlined = False

        if self._glow > 0.01 and not ghost:
            # Outer glow cyan (#00D2FF) tăng dần khi hover — thay cho
            # QGraphicsDropShadowEffect để không làm nhoè chữ bên trong.
            for spread, alpha in ((4.0, 26), (2.4, 34), (1.2, 40)):
                pen = theme.pen(theme.with_alpha("#00D2FF", int(alpha * self._glow)), spread)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(-spread / 2, -spread / 2,
                                                      spread / 2, spread / 2),
                                        radius + spread / 2, radius + spread / 2)

        if ghost:
            if (hovered or self.isChecked()) and enabled:
                tint = theme.with_alpha(t["surface"], 120 if theme.is_light() else 90)
                theme.draw_panel(painter, rect, radius, tint=tint)
            if enabled:
                text_color = (
                    t["accent_text"] if self._variant == "tertiary" else t["text_muted"]
                )
        elif outlined:
            theme.draw_panel(painter, rect, radius)
            if hovered:
                theme.soft_glow(painter, rect.center(), rect.width() * 0.6,
                                theme.with_alpha("#9BEFFF", 30))
            text_color = t["text"]
        else:
            theme.draw_gel(painter, rect, kind, radius=radius, pressed=pressed,
                           hovered=hovered)
            text_color = theme.gel_text(kind)

        if self.isCheckable() and self.isChecked() and self._variant in (
            "seg_active", "nav_active", "ghost"
        ):
            theme.draw_panel(painter, rect, radius)
            painter.setPen(theme.pen(theme.with_alpha(t["primary"], 120), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(2.4, 2.4, -2.4, -2.4),
                                    radius - 2, radius - 2)
            text_color = t["primary"] if theme.is_light() else t["text"]

        if not enabled:
            text_color = t["text_subtle"]

        if self.hasFocus() and not (self.isCheckable() and self.isChecked()):
            theme.draw_focus_ring(painter, rect, radius)

        # Icon (nếu có) + chữ căn giữa. Chữ nổi có bóng tối khi nền gel đậm.
        strong = not ghost and not outlined
        font_ = self.font()
        painter.setFont(font_)
        metrics = QFontMetricsF(font_)
        text = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight,
                                  max(10.0, rect.width() - 24))
        text_width = metrics.horizontalAdvance(text)
        icon_room = 24.0 if self._icon_kind else 0.0
        total = text_width + icon_room
        left = rect.center().x() - total / 2
        text_rect = QRectF(left + icon_room, rect.top(), text_width + 2, rect.height())

        if self._icon_kind:
            center = QPointF(left + 7.0, rect.center().y())
            arm = min(8.0, rect.height() * 0.24)
            icon_path = glyph_path(self._icon_kind, center, arm)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(theme.pen(theme.with_alpha("#02202F", 90), 1.8))
            painter.drawPath(icon_path.translated(0.0, 1.0))
            painter.setPen(theme.pen(text_color, 1.7))
            painter.drawPath(icon_path)

        if strong and text_color.upper() == "#FFFFFF":
            theme.draw_text(painter, text_rect, text, font_, "#FFFFFF",
                            align=Qt.AlignmentFlag.AlignCenter, shadow=True,
                            shadow_color="#00293F", shadow_alpha=110)
        else:
            theme.draw_text(painter, text_rect, text, font_, text_color,
                            align=Qt.AlignmentFlag.AlignCenter)
        painter.end()


class AeroWindowButton(QPushButton):
    """Nút điều khiển cửa sổ kiểu Vista: gel bóng, hover sáng, close đỏ."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._hover = 0.0
        self.setFixedSize(38, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip({"min": "Thu nhỏ", "max": "Phóng to", "close": "Đóng"}.get(kind, ""))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(motion.out_cubic())
        self._anim.valueChanged.connect(self._on_anim)

    def _on_anim(self, value: float) -> None:
        self._hover = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = min(8.0, rect.height() / 2)
        close = self._kind == "close"
        if self._hover > 0.01:
            kind = "danger" if close else "sky"
            painter.save()
            painter.setOpacity(self._hover)
            theme.draw_gel(painter, rect, kind, radius=radius)
            painter.restore()
        else:
            tint = theme.with_alpha(theme.current_tokens()["surface"], 70)
            theme.draw_panel(painter, rect, radius, tint=tint, gloss=False)

        glyph = {"min": "minimize", "max": "maximize", "close": "x"}.get(self._kind, "dot")
        center = rect.center()
        arm = rect.height() * 0.2
        path = QPainterPath()
        if glyph == "minimize":
            path.moveTo(center.x() - arm, center.y() + 3.0)
            path.lineTo(center.x() + arm, center.y() + 3.0)
        elif glyph == "maximize":
            path.addRoundedRect(
                QRectF(center.x() - arm, center.y() - arm + 1.0, arm * 2, arm * 2), 1.2, 1.2
            )
        else:
            path = glyph_path("x", center, arm)
        shadow_alpha = 120 if self._hover < 0.5 else 70
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(theme.pen(theme.with_alpha("#02202F", shadow_alpha), 1.9))
        painter.drawPath(path.translated(0.0, 1.0))
        if self._hover > 0.5:
            color = "#FFFFFF"
        elif close:
            color = theme.current_tokens()["danger"]
        else:
            color = theme.current_tokens()["text"]
        painter.setPen(theme.pen(color, 1.7))
        painter.drawPath(path)
        painter.end()


class AeroIconButton(AeroGlossyButton):
    """Nút vuông chỉ có icon (đổi theme, làm mới…)."""

    def __init__(self, icon: str, tooltip: str = "", size: int = 34,
                 variant: str = "subtle", parent: QWidget | None = None) -> None:
        super().__init__("", variant, tooltip, size, parent)
        self._icon_only = icon
        self.setFixedSize(size, size)
        self.setMinimumHeight(size)
        self.set_radius(size / 2)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.width(), self.height())

    def set_icon(self, kind: str) -> None:
        self._icon_only = kind
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        center = rect.center()
        arm = rect.width() * 0.21
        path = glyph_path(self._icon_only, center, arm)
        strong = self.variant() in ("primary", "success", "danger", "warning")
        color = "#FFFFFF" if strong else theme.current_tokens()["text"]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(theme.pen(theme.with_alpha("#02202F", 95), 1.9))
        painter.drawPath(path.translated(0.0, 1.0))
        painter.setPen(theme.pen(color, 1.7))
        painter.drawPath(path)
        painter.end()


# ------------------------------------------------------------------- pill ---
class AeroStatusPill(QWidget):
    """Pill trạng thái gel: chấm phát sáng nhịp thở khi đang chạy."""

    _STATE_TOKENS = {
        "idle": ("glass", "text_subtle"),
        "ok": ("green", "success"),
        "busy": ("aqua", "primary"),
        "warn": ("gold", "warning"),
        "err": ("danger", "danger"),
    }

    def __init__(self, text: str = "", state: str = "idle", width: int = 170) -> None:
        super().__init__()
        self._state = state
        self._text = text
        self._value = 0.0
        self.setFixedHeight(28)
        self.setMinimumWidth(width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._pulse = motion.Pulse(self._apply, self, duration=1500)

    def _apply(self, value: float) -> None:
        self._value = float(value)
        self.update()

    def set_state(self, state: str, text: str | None = None) -> None:
        self._state = state
        if text is not None:
            self._text = text
            self.setMinimumWidth(max(140, 34 + 8 * len(text)))
        if state in ("ok", "busy", "warn"):
            self._pulse.start()
        else:
            self._pulse.stop()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        kind, dot_token = self._STATE_TOKENS.get(self._state, ("glass", "text_subtle"))
        theme.draw_gel(painter, rect, kind, radius=rect.height() / 2)

        tokens = theme.current_tokens()
        dot_color = {
            "ok": QColor("#2FE07E"),
            "busy": QColor("#5CE7FF"),
            "warn": QColor("#FFC04A"),
            "err": QColor("#FF8B7C"),
        }.get(self._state, theme.with_alpha(tokens[dot_token], 200))
        center = QPointF(17, self.height() / 2)
        theme.soft_glow(painter, center, 12.0,
                        theme.with_alpha(dot_color, 70 + int(60 * self._value)))
        dot = QColor(dot_color)
        dot.setAlphaF(0.7 + 0.3 * self._value)
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 180), 1.0))
        painter.setBrush(dot)
        painter.drawEllipse(center, 4.0, 4.0)

        text_color = theme.gel_text(kind)
        theme.draw_text(
            painter,
            QRectF(30, 0, self.width() - 38, self.height()),
            self._text,
            theme.semibold(9.0),
            text_color,
            align=Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elide=True,
        )
        painter.end()


class AeroBadge(QLabel):
    """Nhãn nhỏ dạng pill kính (trạng thái card: ĐANG CHẠY / ĐÃ TẮT…)."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setContentsMargins(10, 3, 10, 3)
        self.setFont(theme.bold(8.0))
        self.setVisible(bool(text))
        self.restyle()

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        if theme.is_light():
            fill = "qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(255,255,255,240)," \
                   " stop:0.5 rgba(255,255,255,205), stop:1 rgba(214,240,255,215))"
            border = "rgba(255,255,255,245)"
        else:
            fill = "qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(150,220,255,60)," \
                   " stop:1 rgba(20,70,100,150))"
            border = "rgba(150,215,255,110)"
        self.setStyleSheet(
            f"QLabel {{ color: {tokens['primary']}; background: {fill};"
            f" border: 1px solid {border}; border-radius: 9px; padding: 1px 2px; }}"
        )


# ------------------------------------------------------------- progress bar ---
class AeroProgressBar(QWidget):
    """Thanh tiến trình gel xanh lá kiểu Windows 7 + dải shimmer chạy liên tục.

    * Có tổng → thanh đầy dần theo tỉ lệ, vẫn có shimmer chạy để thấy "còn sống".
    * Không có tổng (`busy`) → khối sáng chạy qua lại (marquee) như Vista.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(16)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._value = 0.0
        self._total: float | None = None
        self._state = ""
        self._busy = False
        self._phase = 0.0
        self._shine = QPropertyAnimation(self, b"phase", self)
        self._shine.setDuration(1700)
        self._shine.setStartValue(0.0)
        self._shine.setEndValue(1.0)
        self._shine.setLoopCount(-1)
        self._shine.setEasingCurve(motion.in_out())
        self._pulse = motion.Pulse(self._apply_pulse, self, duration=1300)

    # Qt property để QPropertyAnimation chạy mượt 60 fps.
    def _get_phase(self) -> float:
        return self._phase

    def _set_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    phase = Property(float, _get_phase, _set_phase)

    def _apply_pulse(self, value: float) -> None:
        self.update()

    # ---------------------------------------------------------------- API ---
    def set_progress(self, done: int, total: int | None) -> None:
        self._value = float(done)
        self._total = float(total) if total else None
        self.set_busy(self._total is None)
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def reset(self) -> None:
        self._value = 0.0
        self._total = None
        self._state = ""
        self.set_busy(False)
        self.update()

    def set_busy(self, busy: bool) -> None:
        if busy == self._busy:
            return
        self._busy = busy
        if busy:
            self._shine.start()
        else:
            self._shine.stop()
            self._phase = 0.0
        self.update()

    def hideEvent(self, event) -> None:  # noqa: N802
        # Không đốt CPU khi thanh bị ẩn (card ngoài màn hình).
        self._shine.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        if self._busy:
            self._shine.start()
        super().showEvent(event)

    # ---------------------------------------------------------------- vẽ ---
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2

        # Rãnh chìm: kính tối + bóng trong đỉnh để thấy thanh nằm "lõm".
        theme.draw_panel(painter, rect, radius, gloss=False, inner_shadow=False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.with_alpha(theme.current_tokens()["surface_sunken"], 215))
        painter.drawRoundedRect(rect.adjusted(1.2, 1.2, -1.2, -1.2), radius, radius)
        groove = QLinearGradient(QPointF(0.0, rect.top()), QPointF(0.0, rect.bottom()))
        groove.setColorAt(0.0, theme.with_alpha("#00283D", 92))
        groove.setColorAt(0.45, theme.with_alpha("#00283D", 0))
        painter.setBrush(groove)
        painter.drawRoundedRect(rect.adjusted(1.2, 1.2, -1.2, -1.2), radius, radius)

        inner = rect.adjusted(2.0, 2.0, -2.0, -2.0)
        if inner.width() <= 2:
            painter.end()
            return

        if self._busy:
            # Marquee: một khối ~30 % chạy qua lại.
            span = inner.width() * 0.34
            travel = inner.width() - span
            x = travel * (0.5 - 0.5 * math.cos(self._phase * math.tau))
            chunk = QRectF(inner.left() + x, inner.top(), span, inner.height())
        else:
            ratio = 0.0 if not self._total else max(0.0, min(1.0, self._value / self._total))
            if ratio <= 0.001:
                painter.end()
                return
            chunk = QRectF(inner.left(), inner.top(), max(inner.height(), inner.width() * ratio),
                           inner.height())
            if chunk.right() > inner.right():
                chunk.setRight(inner.right())

        kind = {"ok": "green", "err": "danger"}.get(self._state, "green")
        chunk_radius = chunk.height() / 2
        theme.draw_gel(painter, chunk, kind, radius=chunk_radius, gloss=1.0)

        # Vạch chia 10 % kiểu Vista: chỉ vẽ trong phần đã đầy.
        painter.save()
        painter.setClipRect(chunk.intersected(inner))
        step = inner.width() / 10.0
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 46), 1.0))
        x = inner.left() + step
        while x < chunk.right():
            painter.drawLine(QPointF(x, chunk.top() + 2.5), QPointF(x, chunk.bottom() - 2.5))
            x += step
        painter.restore()

        # Shimmer: dải sáng chéo chạy liên tục trên phần đã đầy.
        if self._phase or self._busy:
            band_width = max(28.0, chunk.width() * 0.32)
            band_x = chunk.left() - band_width + (chunk.width() + band_width * 2) * self._phase
            band = QLinearGradient(
                QPointF(band_x, chunk.top()), QPointF(band_x + band_width, chunk.bottom())
            )
            band.setColorAt(0.0, theme.with_alpha("#FFFFFF", 0))
            band.setColorAt(0.5, theme.with_alpha("#FFFFFF", 78))
            band.setColorAt(1.0, theme.with_alpha("#FFFFFF", 0))
            painter.save()
            painter.setClipPath(
                theme.rounded_path(chunk, chunk_radius), Qt.ClipOperation.IntersectClip
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(band)
            painter.drawRect(chunk)
            painter.restore()

        # Đỉnh bóng (highlight) để thanh trông như ống nhựa trong.
        painter.save()
        painter.setClipPath(theme.rounded_path(chunk, chunk_radius),
                            Qt.ClipOperation.IntersectClip)
        highlight = QLinearGradient(QPointF(0.0, chunk.top()), QPointF(0.0, chunk.bottom()))
        highlight.setColorAt(0.0, theme.with_alpha("#FFFFFF", 120))
        highlight.setColorAt(0.45, theme.with_alpha("#FFFFFF", 0))
        painter.setBrush(highlight)
        painter.drawRect(chunk)
        painter.restore()
        painter.end()


# ------------------------------------------------------------------ fields ---
class AeroLineEdit(QLineEdit):
    """Ô nhập nền kính lõm, focus phát sáng viền xanh, tự vẽ khung.

    Qt vẫn lo phần soạn thảo/IME/selection; ở đây chỉ vẽ lớp nền phía sau nên
    không gặp lỗi "mất chữ" của QSpinBox khi QSS đặt viền.
    """

    aero_paint = True

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setFrame(False)
        self.setMinimumHeight(36)
        self.setFont(theme.font(10))
        self.setTextMargins(12, 0, 12, 0)
        self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self._invalid = False
        self._hover = False
        self.setStyleSheet(
            "QLineEdit { background: transparent; border: none; padding: 0px; }"
        )

    # ---------------------------------------------------------------- API ---
    def set_invalid(self, invalid: bool) -> None:
        if invalid != self._invalid:
            self._invalid = invalid
            self.update()

    def set_read_only_look(self, read_only: bool) -> None:
        self.setReadOnly(read_only)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(event)

    # ---------------------------------------------------------------- vẽ ---
    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = min(RADIUS_CONTROL, rect.height() / 2)

        # Ô kính lõm: nền trắng mờ + bóng trong ở đỉnh.
        fill = QLinearGradient(QPointF(0.0, rect.top()), QPointF(0.0, rect.bottom()))
        if self.isReadOnly():
            fill.setColorAt(0.0, theme.with_alpha(t["surface_alt"], 200))
            fill.setColorAt(1.0, theme.with_alpha(t["surface"], 170))
        else:
            fill.setColorAt(0.0, theme.with_alpha("#FFFFFF", 225 if theme.is_light() else 40))
            fill.setColorAt(0.55, theme.with_alpha("#FFFFFF", 180 if theme.is_light() else 26))
            fill.setColorAt(1.0, theme.with_alpha("#FFFFFF", 205 if theme.is_light() else 34))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)

        painter.save()
        painter.setClipPath(theme.rounded_path(rect, radius), Qt.ClipOperation.IntersectClip)
        shade = QLinearGradient(QPointF(0.0, rect.top()), QPointF(0.0, rect.top() + 10))
        shade.setColorAt(0.0, theme.with_alpha("#012A40", 70))
        shade.setColorAt(1.0, theme.with_alpha("#012A40", 0))
        painter.setBrush(shade)
        painter.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 10))
        painter.restore()

        focused = self.hasFocus()
        if focused:
            theme.draw_focus_ring(painter, rect, radius)
        else:
            border: str | QColor = theme.with_alpha(
                t["glass_edge"], 230 if theme.is_light() else 170
            )
            if self._invalid:
                border = t["danger"]
            elif self._hover:
                border = theme.with_alpha(t["focus"], 190)
            painter.setPen(theme.pen(border, 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(theme.pen(theme.with_alpha(t["shadow"], 70), 1.0))
            painter.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), radius, radius)
        painter.end()
        # Chữ/selection/cursor do QLineEdit vẽ, nền đã trong suốt từ QSS.
        super().paintEvent(event)


class AeroComboBox(QComboBox):
    """ComboBox kính, tự vẽ nền + mũi tên gel; text do Qt vẽ."""

    aero_paint = True

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.font(10))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._hover = False
        theme.apply_popup_style(self)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = min(RADIUS_CONTROL, rect.height() / 2)
        fill = QLinearGradient(QPointF(0.0, rect.top()), QPointF(0.0, rect.bottom()))
        fill.setColorAt(0.0, theme.with_alpha("#FFFFFF", 225 if theme.is_light() else 40))
        fill.setColorAt(0.55, theme.with_alpha("#FFFFFF", 178 if theme.is_light() else 26))
        fill.setColorAt(1.0, theme.with_alpha("#FFFFFF", 205 if theme.is_light() else 34))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)

        focused = self.hasFocus()
        if focused:
            theme.draw_focus_ring(painter, rect, radius)
        else:
            border = theme.with_alpha(t["glass_edge"], 230 if theme.is_light() else 170)
            if self._hover:
                border = theme.with_alpha(t["focus"], 190)
            painter.setPen(theme.pen(border, 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(theme.pen(theme.with_alpha(t["shadow"], 70), 1.0))
            painter.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), radius, radius)

        # Nút mũi tên: viên gel nhỏ bên phải (nhỏ hơn chiều cao để không nặng).
        side = rect.height() - 12.0
        arrow_rect = QRectF(rect.right() - side - 5.0, rect.center().y() - side / 2,
                            side, side)
        theme.draw_gel(painter, arrow_rect, "sky", radius=side / 2)
        center = arrow_rect.center()
        path = glyph_path("chevron-down", QPointF(center.x(), center.y()), 3.6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(theme.pen(theme.with_alpha("#02202F", 80), 1.8))
        painter.drawPath(path.translated(0.0, 1.0))
        painter.setPen(theme.pen("#FFFFFF", 1.6))
        painter.drawPath(path)
        painter.end()
        super().paintEvent(event)


class NumberField(QWidget):
    """Ô số bo góc tự vẽ, chứa `QSpinBox` không khung.

    Qt ẩn chữ của QSpinBox khi stylesheet đặt viền, nên khung kính do widget này
    vẽ còn spinbox chỉ vẽ chữ (nền trong suốt).
    """

    aero_paint = True

    def __init__(
        self,
        minimum: int = 0,
        maximum: int = 100,
        value: int = 0,
        *,
        suffix: str = "",
        special_text: str = "",
        width: int = 140,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(36)
        self.spin = QSpinBox(self)
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin.setFrame(False)
        self.spin.setMinimumWidth(width)
        self.spin.setMinimumHeight(30)
        self.spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.spin.setFont(theme.font(10, mono=True))
        if suffix:
            self.spin.setSuffix(suffix)
        if special_text:
            self.spin.setSpecialValueText(special_text)
        self.spin.installEventFilter(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 3, 12, 3)
        layout.setSpacing(0)
        layout.addWidget(self.spin)
        self._apply_palette()

    def _apply_palette(self) -> None:
        tokens = theme.current_tokens()
        pal = self.spin.palette()
        pal.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        pal.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        pal.setColor(QPalette.ColorRole.Text, QColor(tokens["text"]))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(tokens["primary"]))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(tokens["on_primary"]))
        self.spin.setPalette(pal)
        # Chỉ đặt nền trong suốt: QSS có `border` khiến QSpinBox co editor bên
        # trong về 1 px (Qt 6.12) và chữ biến mất — khung bo do widget này vẽ.
        self.spin.setStyleSheet("QSpinBox { background: transparent; }")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        theme.draw_panel(painter, rect, RADIUS_CONTROL, gloss=False, inner_shadow=False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.with_alpha("#FFFFFF", 190 if theme.is_light() else 30))
        painter.drawRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -1.0),
                                RADIUS_CONTROL, RADIUS_CONTROL)
        if self.spin.hasFocus():
            theme.draw_focus_ring(painter, rect, RADIUS_CONTROL)
        painter.end()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.spin and event.type() in (
            QEvent.Type.FocusIn,
            QEvent.Type.FocusOut,
        ):
            self.update()
        return super().eventFilter(watched, event)

    def restyle(self) -> None:
        self._apply_palette()
        self.update()

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, value: int) -> None:  # noqa: N802 - tương thích Qt API
        self.spin.setValue(value)

    def setRange(self, minimum: int, maximum: int) -> None:  # noqa: N802
        self.spin.setRange(minimum, maximum)

    def setSuffix(self, suffix: str) -> None:  # noqa: N802 - tương thích Qt API
        self.spin.setSuffix(suffix)

    def setSpecialValueText(self, text: str) -> None:  # noqa: N802
        self.spin.setSpecialValueText(text)


class AeroCheckBox(QCheckBox):
    """Checkbox Aero: ô vuông gel bóng + dấu check khắc nổi, chữ tự vẽ."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.label_font(9.5))
        self.setMinimumHeight(24)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("QCheckBox { background: transparent; spacing: 0px; }"
                           "QCheckBox::indicator { width: 0px; height: 0px; }")
        self._hover = False

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetricsF(self.font())
        return QSize(int(metrics.horizontalAdvance(self.text()) + 30),
                     max(22, int(metrics.height() + 6)))

    def hitButton(self, pos) -> bool:  # noqa: N802 - tên do Qt đặt
        """Cả nhãn là vùng bấm.

        ``QCheckBox::hitButton`` của Qt chỉ nhận vùng "click rect" do style tính
        (dựa trên indicator + chữ do style vẽ). Widget này tự vẽ và ẩn indicator
        bằng QSS, nên click rect co lại còn rỗng → bấm vào ô hoặc nhãn đều
        không đổi trạng thái. Trả về toàn bộ rect để hành vi đúng như mắt thấy.
        """
        return self.rect().contains(pos)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        enabled = self.isEnabled()
        if not enabled:
            painter.setOpacity(0.5)

        box = QRectF(0.5, (self.height() - 18) / 2.0, 18.0, 18.0)
        if self.isChecked():
            theme.draw_gel(painter, box, "green", radius=5.5)
            path = glyph_path("check", box.center(), 4.6)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(theme.pen(theme.with_alpha("#02202F", 90), 2.6))
            painter.drawPath(path.translated(0.0, 1.0))
            painter.setPen(theme.pen("#FFFFFF", 2.2))
            painter.drawPath(path)
        else:
            theme.draw_panel(painter, box, 5.5, gloss=False, inner_shadow=False)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.with_alpha("#FFFFFF", 205 if theme.is_light() else 34))
            painter.drawRoundedRect(box.adjusted(1.1, 1.1, -1.1, -1.1), 5.0, 5.0)
            painter.setPen(theme.pen(theme.with_alpha(t["glass_edge"], 220), 1.1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, 5.5, 5.5)

        if self._hover:
            painter.setPen(theme.pen(theme.with_alpha(t["focus"], 170), 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-1.0, -1.0, 1.0, 1.0), 6.5, 6.5)

        theme.draw_text(
            painter,
            QRectF(26.0, 0.0, self.width() - 26.0, self.height()),
            self.text(),
            self.font(),
            t["text"],
            align=Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elide=True,
        )
        if self.hasFocus():
            painter.setPen(theme.pen(t["focus"], 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8),
                                    8.0, 8.0)
        painter.end()


class AeroSlider(QSlider):
    """Thanh trượt Aero: rãnh kính lõm + núm giọt nước bóng có quầng sáng."""

    def __init__(self, parent: QWidget | None = None,
                 orientation: Qt.Orientation = Qt.Orientation.Horizontal) -> None:
        super().__init__(orientation, parent)
        self.setMinimumHeight(26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False
        self._dragging = False

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._dragging = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        groove = QRectF(rect.left() + 6.0, rect.center().y() - 3.5,
                        rect.width() - 12.0, 7.0)
        radius = groove.height() / 2
        theme.draw_panel(painter, groove, radius, gloss=False, inner_shadow=False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.with_alpha(t["surface_sunken"], 170))
        painter.drawRoundedRect(groove.adjusted(1.0, 1.0, -1.0, -1.0), radius, radius)

        span = self.maximum() - self.minimum()
        ratio = 0.0 if span <= 0 else (self.value() - self.minimum()) / span
        handle_x = groove.left() + groove.width() * ratio
        if ratio > 0:
            filled = QRectF(groove.left(), groove.top(),
                            max(groove.height(), handle_x - groove.left()), groove.height())
            theme.draw_gel(painter, filled, "aqua", radius=radius, hovered=self._hover)

        handle_radius = 10.0 if (self._hover or self._dragging) else 9.0
        center = QPointF(handle_x, rect.center().y())
        if self._hover or self._dragging:
            theme.soft_glow(painter, center, handle_radius * 2.6,
                            theme.with_alpha(t["focus"], 80))
        ball = QRectF(center.x() - handle_radius, center.y() - handle_radius,
                      handle_radius * 2, handle_radius * 2)
        theme.draw_gel(painter, ball, "aqua", radius=handle_radius)
        # Giọt nước: highlight elip lệch trên trái trên mặt núm.
        gloss = QRectF(ball.left() + handle_radius * 0.34, ball.top() + handle_radius * 0.24,
                       handle_radius * 0.9, handle_radius * 0.55)
        painter.setBrush(theme.with_alpha("#FFFFFF", 210))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(gloss)
        if self.hasFocus():
            theme.draw_focus_ring(painter, ball.adjusted(-3, -3, 3, 3), handle_radius + 3)
        painter.end()


class AeroDropZone(QFrame):
    """Vùng kéo–thả file: kính viền đứt nét, đổi màu khi kéo vào/focus."""

    fileDropped = Signal(str)

    def __init__(self, text: str = "Kéo file vào đây", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setFixedHeight(86)
        self._active = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Vùng kéo thả file để gửi lên server")
        self.setAccessibleDescription(
            "Kéo file vào đây, hoặc nhấn Enter/Space để chọn file từ đĩa"
        )
        self._icon = AeroIcon("upload", 14, box=34)
        self.label = QLabel(text)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setFont(theme.font(9.5))
        self.label.setWordWrap(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        row.addStretch(1)
        row.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style(False)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.4, 1.4, -1.4, -1.4)
        active = self._active or self.hasFocus()
        fill = QLinearGradient(QPointF(0.0, rect.top()), QPointF(0.0, rect.bottom()))
        fill.setColorAt(0.0, theme.with_alpha("#FFFFFF", 130 if active else 80))
        fill.setColorAt(1.0, theme.with_alpha("#FFFFFF", 70 if active else 40))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, RADIUS_PANEL, RADIUS_PANEL)

        pen = theme.pen(t["primary"] if active else theme.with_alpha(t["glass_edge"], 210),
                        1.5 if active else 1.2, dash=(4.0, 3.0))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, RADIUS_PANEL, RADIUS_PANEL)
        if active:
            theme.draw_focus_ring(painter, rect, RADIUS_PANEL)
        painter.end()

    def _style(self, active: bool) -> None:
        self._active = active
        tokens = theme.current_tokens()
        self.label.setStyleSheet(
            f"color: {tokens['text'] if active else tokens['text_muted']};"
            " background: transparent;"
        )
        self.update()

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file", "")
        if path:
            self.label.setText(path)
            self.fileDropped.emit(path)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._style(True)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._style(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._style(False)
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path:
                self.label.setText(path)
                self.fileDropped.emit(path)
                event.acceptProposedAction()
                return

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._choose_file()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose_file()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._style(False)
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._style(False)
        super().focusOutEvent(event)

    def restyle(self) -> None:
        self._style(False)
        self._icon.update()


__all__ = [
    "RADIUS_CARD",
    "RADIUS_CONTROL",
    "RADIUS_PANEL",
    "AeroBadge",
    "AeroCheckBox",
    "AeroComboBox",
    "AeroDropZone",
    "AeroGlassCard",
    "AeroGlossyButton",
    "AeroIcon",
    "AeroIconButton",
    "AeroLineEdit",
    "AeroProgressBar",
    "AeroSeparator",
    "AeroSlider",
    "AeroStatusPill",
    "AeroSurface",
    "AeroWindowButton",
    "BrandOrb",
    "NumberField",
    "glyph_path",
]
