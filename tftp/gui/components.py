"""Component ghép cho GUI TFTP Console — dựng trên bộ nguyên thuỷ `widgets`.

Phân vai:

* ``theme``    — token màu, typography, bộ vẽ kính/gel.
* ``widgets``  — control Aero tái sử dụng (nút, ô nhập, thanh tiến trình…).
* ``components`` (file này) — mảnh giao diện đặc thù ứng dụng: tiêu đề card, ô
  số liệu, feed hoạt động, bảng file, toast, banner lỗi…

Mọi thứ ở đây vẫn tự vẽ bằng `QPainter`, giữ nguyên API cũ để `main_window` và
test không phải đổi cách gọi.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFontMetricsF,
    QKeyEvent,
    QPainter,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import motion, theme
from .widgets import (
    RADIUS_PANEL,
    AeroBadge,
    AeroCheckBox,
    AeroComboBox,
    AeroDropZone,
    AeroGlassCard,
    AeroGlossyButton,
    AeroIcon,
    AeroIconButton,
    AeroLineEdit,
    AeroProgressBar,
    AeroSeparator,
    AeroSlider,
    AeroStatusPill,
    AeroSurface,
    AeroWindowButton,
    BrandOrb,
    NumberField,
    glyph_path,
)

# Tên cũ -> lớp mới (giữ import của main_window và test không đổi).
Surface = AeroSurface
Card = AeroGlassCard
ThemedButton = AeroGlossyButton
StatusPill = AeroStatusPill
ShimmerProgressBar = AeroProgressBar
DropZone = AeroDropZone
IconGlyph = AeroIcon
NumberInput = NumberField
ChevronComboBox = AeroComboBox
FileEdit = AeroLineEdit


# ----------------------------------------------------------------- elided ---
class ElidedLabel(QLabel):
    """QLabel một dòng, tự cắt bằng "…" khi không đủ chỗ.

    `QLabel` không word-wrap có `minimumSizeHint` bằng **toàn bộ** độ dài chuỗi,
    nên một dòng log hay đường dẫn dài sẽ đẩy cả trang rộng hơn cửa sổ. Ở đây
    label không đòi chiều rộng (`Ignored`), chuỗi hiển thị được elide theo bề
    rộng thật, còn chuỗi đầy đủ vẫn xem được qua tooltip.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._apply_elided()

    def setText(self, text: str) -> None:  # noqa: N802 - tên do Qt đặt
        self._full_text = text
        self.setToolTip(text)
        self._apply_elided()

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elided()

    def _apply_elided(self) -> None:
        width = max(0, self.width())
        if width <= 0:
            super().setText(self._full_text)
            return
        metrics = QFontMetricsF(self.font())
        super().setText(
            metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, width)
        )


# -------------------------------------------------------------- card header ---
class CardHeader(QWidget):
    """Tiêu đề card kiểu thanh cửa sổ Aero: icon bóng + tiêu đề + badge."""

    def __init__(self, title: str, hint: str = "", badge: str = "",
                 icon: str = "") -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(13)

        self._icon: AeroIcon | None = None
        if icon:
            self._icon = AeroIcon(icon, 18, box=38)
            layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        text_box.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel(title)
        self.title.setFont(theme.bold(theme.SIZE_CARD_TITLE))
        text_box.addWidget(self.title)
        self.hint = QLabel(hint)
        self.hint.setFont(theme.font(theme.SIZE_SMALL))
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        text_box.addWidget(self.hint)
        text_box.addStretch(1)
        layout.addLayout(text_box, 1)

        self.badge = AeroBadge(badge)
        layout.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        self.restyle()

    def set_badge(self, text: str) -> None:
        self.badge.setText(text)
        self.badge.setVisible(bool(text))
        if text:
            self.badge.restyle()

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        self.title.setStyleSheet(f"color: {tokens['text']}; background: transparent;")
        self.hint.setStyleSheet(
            f"color: {tokens['text_muted']}; background: transparent;"
        )
        if self.badge.isVisible():
            self.badge.restyle()
        if self._icon is not None:
            self._icon.update()


# ---------------------------------------------------------------- stat tile ---
class StatTile(AeroSurface):
    """Ô số liệu: icon bóng + nhãn + số lớn + gợi ý. Số chạy tăng dần khi đổi."""

    def __init__(self, label: str, hint: str = "", icon: str = "") -> None:
        super().__init__(radius=RADIUS_PANEL)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 14)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(9)
        self._icon: AeroIcon | None = None
        if icon:
            self._icon = AeroIcon(icon, 15, box=30)
            top.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.label = QLabel(label.upper())
        self.label.setFont(theme.caps_font(theme.SIZE_EYEBROW))
        top.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)

        self.value = QLabel("—")
        self.value.setFont(theme.bold(theme.SIZE_NUMBER, mono=True))
        layout.addWidget(self.value)

        self.hint = QLabel(hint)
        self.hint.setFont(theme.font(9))
        self.hint.setVisible(bool(hint))
        layout.addWidget(self.hint)

        self._counter = motion.Counter(self._render, self)
        self._format: object = "{:d}"
        self._text = "—"
        self.restyle()

    def _render(self, number: float) -> None:
        if callable(self._format):
            self._text = str(self._format(number))
        else:
            self._text = str(self._format).format(int(number))
        self.value.setText(self._text)

    def set_number(self, number: float, fmt: object = "{:d}", animate: bool = True) -> None:
        self._format = fmt
        if animate:
            self._counter.to(number)
        else:
            self._counter.set_immediate(number)

    def set_text(self, text: str, hint: str = "") -> None:
        """Đặt trực tiếp (giá trị không phải số, ví dụ "1.9 MB")."""
        self._counter.stop()
        self._text = text
        self.value.setText(text)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))

    def restyle(self) -> None:
        super().restyle()
        tokens = theme.current_tokens()
        self.label.setStyleSheet(
            f"color: {tokens['text_muted']}; background: transparent;"
        )
        self.value.setStyleSheet(
            f"color: {tokens['text']}; background: transparent;"
        )
        self.hint.setStyleSheet(
            f"color: {tokens['text_subtle']}; background: transparent;"
        )
        if self._icon is not None:
            self._icon.update()


# --------------------------------------------------------------- action tile ---
class ActionTile(AeroSurface):
    """Ô bấm được để nhảy sang trang khác (lối tắt nhanh ở Tổng quan)."""

    clicked = Signal()

    def __init__(self, title: str, hint: str, icon: str = "") -> None:
        super().__init__(radius=RADIUS_PANEL, hover=True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{title}. {hint}")
        self.setAccessibleDescription(hint)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(13)

        self._mark = None
        if icon:
            self._mark = AeroIcon(icon, 18, box=38)
            layout.addWidget(self._mark)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        text_box.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel(title)
        self.title.setFont(theme.bold(10.5))
        text_box.addWidget(self.title)
        self.hint = QLabel(hint)
        self.hint.setFont(theme.font(9))
        self.hint.setWordWrap(True)
        text_box.addWidget(self.hint)
        text_box.addStretch(1)
        layout.addLayout(text_box, 1)

        self.arrow = AeroIcon("chevron-right", 14, color=theme.current_tokens()["text_subtle"])
        layout.addWidget(self.arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        self.restyle()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self.hasFocus():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.draw_focus_ring(painter, self.frame_rect(), RADIUS_PANEL)
        painter.end()

    def restyle(self) -> None:
        super().restyle()
        tokens = theme.current_tokens()
        self.title.setStyleSheet(f"color: {tokens['text']}; background: transparent;")
        self.hint.setStyleSheet(
            f"color: {tokens['text_subtle']}; background: transparent;"
        )
        if self._mark is not None:
            self._mark.update()
        self.arrow.update()


class BrandMark(BrandOrb):
    """Tương thích bản cũ: logo tròn bóng (tham số text bị bỏ qua)."""

    def __init__(self, text: str = "", size: int = 40, radius: int = 20) -> None:
        del text, radius
        super().__init__(size)


# ---------------------------------------------------------------- activity ---
class ActivityFeed(QFrame):
    """Dải log rút gọn: vài dòng gần nhất, màu theo mức, có chấm mức bên trái."""

    def __init__(self, lines: int = 6) -> None:
        super().__init__()
        self.setMinimumHeight(172)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self._surface = AeroSurface(
            self, bg_key="surface_sunken", border_key="border", radius=RADIUS_PANEL
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._surface)

        layout = QVBoxLayout(self._surface)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(1)
        self._labels: list[QLabel] = []
        self._dots: list[QLabel] = []
        for _ in range(lines):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            dot = QLabel("●")
            dot.setFont(theme.font(7.0))
            dot.setFixedWidth(10)
            dot.setVisible(False)
            label = ElidedLabel("")
            label.setFont(theme.font(8.5, mono=True))
            label.setVisible(False)
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(label, 1)
            layout.addLayout(row)
            self._labels.append(label)
            self._dots.append(dot)
        layout.addStretch(1)
        self._hint = QLabel(
            "Chưa có hoạt động nào — khởi động server hoặc truyền file "
            "để xem log tại đây."
        )
        self._hint.setFont(theme.font(9))
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)
        self._lines: list[tuple[str, str]] = []
        self.restyle()

    def _colors(self) -> dict[str, str]:
        tokens = theme.current_tokens()
        return {
            "DEBUG": tokens["log_debug"],
            "INFO": tokens["text_muted"],
            "WARNING": tokens["log_warning"],
            "ERROR": tokens["log_error"],
            "CRITICAL": tokens["log_error"],
        }

    def push(self, level: str, text: str) -> None:
        self._lines.append((level, text))
        self._lines = self._lines[-len(self._labels):]
        colors = self._colors()
        for label, dot, (lvl, line) in zip(self._labels, self._dots, self._lines, strict=False):
            label.setText(line)
            label.setStyleSheet(
                f"color: {colors.get(lvl, theme.current_tokens()['text_muted'])};"
                " background: transparent;"
            )
            label.setVisible(True)
            dot.setStyleSheet(
                f"color: {colors.get(lvl, theme.current_tokens()['text_muted'])};"
                " background: transparent;"
            )
            dot.setVisible(True)
        self._hint.setVisible(not self._lines)

    def clear(self) -> None:
        """Xoá feed (dùng khi người dùng xoá nhật ký) để khớp với log view."""
        self._lines.clear()
        for label in self._labels:
            label.setText("")
            label.setVisible(False)
        for dot in self._dots:
            dot.setText("")
            dot.setVisible(False)
        self._hint.setVisible(True)

    def restyle(self) -> None:
        self._surface.restyle()
        tokens = theme.current_tokens()
        colors = self._colors()
        for label, dot, (lvl, _line) in zip(
            self._labels, self._dots, self._lines, strict=False
        ):
            color = colors.get(lvl, tokens["text_muted"])
            label.setStyleSheet(f"color: {color}; background: transparent;")
            dot.setStyleSheet(f"color: {color}; background: transparent;")
        self._hint.setStyleSheet(
            f"color: {tokens['text_subtle']}; background: transparent;"
        )


# ------------------------------------------------------------------- field ---
class Field(QWidget):
    """Nhãn + control + dòng gợi ý / lỗi, dùng chung nhịp spacing 4/8.

    Stretch cuối VBox hút mọi khoảng thừa khi Field bị kéo cao hơn nội dung
    (chung hàng với Field khác có hint): không có nó, nhãn (Preferred) sẽ tự
    giãn ra và đẩy control xuống → các ô lệch nhau vài chục px.
    """

    def __init__(self, label: str, control: QWidget, hint: str = "") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._caption = QLabel(label.upper())
        self._caption.setFont(theme.caps_font(theme.SIZE_EYEBROW))
        layout.addWidget(self._caption)
        layout.addWidget(control)
        self.control = control

        self.hint = QLabel(hint)
        self.hint.setFont(theme.font(8.5))
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        layout.addWidget(self.hint)
        layout.addStretch(1)
        self.restyle()

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        self._caption.setStyleSheet(
            f"color: {tokens['text_muted']}; background: transparent;"
        )
        self.hint.setStyleSheet(
            f"color: {tokens['text_subtle']}; background: transparent;"
        )


# -------------------------------------------------------------- file picker ---
class FilePicker(QWidget):
    """Ô nhập đường dẫn (kính) + nút Chọn, dùng cho cả mở và lưu."""

    def __init__(self, caption: str, save_mode: bool = False, start_dir: str = "") -> None:
        super().__init__()
        self._save_mode = save_mode
        self._caption = caption
        self._start_dir = start_dir

        self.edit = AeroLineEdit()
        self.edit.setPlaceholderText(caption)
        self.edit.setMinimumHeight(36)
        self.edit.textChanged.connect(self._sync_tooltip)
        self.button = AeroGlossyButton("Chọn...", "subtle", minimum_height=36)
        self.button.clicked.connect(self._browse)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.edit, 1)
        row.addWidget(self.button, 0)

        self._caption_label = QLabel(caption.upper())
        self._caption_label.setFont(theme.caps_font(theme.SIZE_EYEBROW))

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._caption_label)
        layout.addLayout(row)
        layout.addWidget(self.hint)
        self.restyle()

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        self._caption_label.setStyleSheet(
            f"color: {tokens['text_muted']}; background: transparent;"
        )
        if not self.hint.text():
            self.hint.setStyleSheet(f"color: {tokens['text_subtle']};")

    def _browse(self) -> None:
        start = self.edit.text().strip() or self._start_dir
        if self._save_mode:
            path, _ = QFileDialog.getSaveFileName(self, self._caption, start)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self._caption, start)
        if path:
            self.edit.setText(path)
            self.set_error("")

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, value: str) -> None:  # noqa: N802 - tương thích Qt API
        self.edit.setText(value)
        self.edit.setCursorPosition(len(value))

    def _sync_tooltip(self, text: str) -> None:
        self.edit.setToolTip(text)

    def set_error(self, message: str) -> None:
        tokens = theme.current_tokens()
        self.hint.setFont(theme.font(8.5))
        self.hint.setStyleSheet(
            f"color: {tokens['danger'] if message else tokens['text_subtle']};"
            " background: transparent;"
        )
        self.edit.set_invalid(bool(message))
        self.hint.setText(message)
        self.hint.setVisible(bool(message))


# -------------------------------------------------------------- empty state ---
class EmptyState(QWidget):
    """Trạng thái trống có thiết kế: icon + tiêu đề + mô tả + nút hành động."""

    actioned = Signal()

    def __init__(self, icon: str = "file", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 22)
        layout.setSpacing(9)
        layout.addStretch(1)
        self.icon = AeroIcon(icon, 22, box=56)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel("")
        self.title.setFont(theme.bold(11.5))
        self.title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.title)
        self.hint = QLabel("")
        self.hint.setFont(theme.font(9))
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.hint)
        self.action = AeroGlossyButton("", "subtle", minimum_height=34)
        self.action.setVisible(False)
        self.action.clicked.connect(self.actioned.emit)
        layout.addWidget(self.action, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        self.restyle()

    def configure(self, title: str, hint: str = "", action: str = "") -> None:
        self.title.setText(title)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self.action.setText(action)
        self.action.setVisible(bool(action))

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        self.title.setStyleSheet(f"color: {tokens['text']}; background: transparent;")
        self.hint.setStyleSheet(
            f"color: {tokens['text_subtle']}; background: transparent;"
        )
        self.icon.update()


class ErrorBanner(QWidget):
    """Dải lỗi inline trong card: icon + thông điệp, ẩn khi không có lỗi."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        self.icon = AeroIcon("x", 12, box=22, gel="danger")
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.label = QLabel("")
        self.label.setFont(theme.font(9.5))
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.setVisible(False)
        self.restyle()

    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.draw_panel(painter, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12.0,
                         tint=theme.with_alpha(tokens["danger_soft"], 205))
        painter.end()

    def set_message(self, text: str) -> None:
        self.label.setText(text)
        self.setVisible(bool(text))
        self.update()

    def clear(self) -> None:
        self.set_message("")

    def restyle(self) -> None:
        tokens = theme.current_tokens()
        self.label.setStyleSheet(
            f"color: {tokens['danger']}; background: transparent;"
        )
        self.icon.update()
        self.update()


# ------------------------------------------------------------------- table ---
class TableHeader(QHeaderView):
    """Header bảng tự vẽ: nền kính mờ + đường kẻ đáy, chữ caps nhỏ."""

    def __init__(
        self, orientation: Qt.Orientation, parent: QWidget | None = None
    ) -> None:
        super().__init__(orientation, parent)
        self._right: set[int] = set()
        self.setHighlightSections(False)
        self.setSectionsClickable(False)
        self.setMinimumHeight(32)

    def set_right_aligned(self, columns: tuple[int, ...]) -> None:
        self._right = set(columns)
        self.update()

    def paintSection(  # noqa: N802 - tên do Qt đặt
        self, painter: QPainter, rect, logicalIndex: int
    ) -> None:
        tokens = theme.current_tokens()
        painter.save()
        painter.fillRect(rect, QColor(255, 255, 255, 60 if theme.is_light() else 22))
        painter.setPen(theme.pen(theme.with_alpha(tokens["glass_edge"], 200), 1.0))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        model = self.model()
        text = (
            str(model.headerData(logicalIndex, self.orientation()))
            if model is not None
            else ""
        )
        align = Qt.AlignmentFlag.AlignVCenter | (
            Qt.AlignmentFlag.AlignRight
            if logicalIndex in self._right
            else Qt.AlignmentFlag.AlignLeft
        )
        theme.draw_text(
            painter,
            QRectF(rect).adjusted(11, 0, -10, 0),
            text.upper(),
            theme.caps_font(theme.SIZE_EYEBROW),
            tokens["text_muted"],
            align=align,
            elide=True,
        )
        painter.restore()


class DataTable(QWidget):
    """Bảng file: header kính mảnh + hàng zebra + empty state tích hợp."""

    def __init__(
        self,
        headers: list[str],
        parent: QWidget | None = None,
        *,
        stretch_column: int = 0,
        minimum_height: int = 220,
        numeric_columns: tuple[int, ...] = (),
    ) -> None:
        super().__init__(parent)
        self._numeric_columns = numeric_columns
        self.table = QTableWidget(0, len(headers), self)
        self.table.setHorizontalHeaderLabels(list(headers))
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setFont(theme.font(9.5))
        self.table.setMinimumHeight(minimum_height)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = TableHeader(Qt.Orientation.Horizontal, self.table)
        header.set_right_aligned(numeric_columns)
        self.table.setHorizontalHeader(header)
        head = self.table.horizontalHeader()
        for index in range(len(headers)):
            mode = (
                QHeaderView.ResizeMode.Stretch
                if index == stretch_column
                else QHeaderView.ResizeMode.ResizeToContents
            )
            head.setSectionResizeMode(index, mode)
        self.table.setColumnWidth(0, 220)
        self._empty = EmptyState("file")
        self._empty.setVisible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.table, 1)
        layout.addWidget(self._empty, 1)
        self.restyle()

    @property
    def empty(self) -> EmptyState:
        return self._empty

    def restyle(self) -> None:
        theme.apply_table_style(self.table)
        theme.apply_input_palette(self.table)
        theme.apply_input_palette(self.table.viewport())
        theme.apply_input_palette(self.table.horizontalHeader())
        theme.apply_input_palette(self.table.verticalHeader())
        self._empty.restyle()
        self.table.update()

    def clear_rows(self) -> None:
        self.table.setRowCount(0)
        self.table.setVisible(True)
        self._empty.setVisible(False)

    def add_row(self, cells: list[str], *, right_align: tuple[int, ...] = ()) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, text in enumerate(cells):
            item = QTableWidgetItem(text)
            if col in right_align:
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
            else:
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
            self.table.setItem(row, col, item)
        self.table.setVisible(True)
        self._empty.setVisible(False)

    def show_empty(self, title: str, hint: str = "", action: str = "") -> None:
        self.table.setVisible(False)
        self._empty.configure(title, hint, action)
        self._empty.setVisible(True)


# ------------------------------------------------------------------- toast ---
class Toast(AeroSurface):
    """Thông báo nổi góc phải dưới: kính + icon trạng thái, tự ẩn sau 3,2 s."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent, bg_key="surface", border_key="border_strong",
            radius=RADIUS_PANEL, shadow=True,
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 9, 15, 9)
        layout.setSpacing(10)
        self.dot = QLabel("●")
        self.dot.setFont(theme.font(9.0))
        layout.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.label = QLabel("")
        self.label.setFont(theme.font(9.5))
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.setMinimumWidth(250)
        self.setMaximumWidth(460)
        self._state = "ok"
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(3200)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        # Toast nằm trên cảnh đồi cỏ: cần kính đậm hơn card để chữ luôn đọc được.
        tokens = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.frame_rect()
        theme.draw_shadow(painter, rect, RADIUS_PANEL, strength=1.1, spread=8)
        theme.draw_panel(
            painter, rect, RADIUS_PANEL,
            tint=theme.with_alpha(tokens["surface"], 225 if theme.is_light() else 205),
        )
        painter.end()

    def _state_colors(self) -> dict[str, str]:
        tokens = theme.current_tokens()
        return {
            "ok": tokens["success"],
            "warn": tokens["warning"],
            "err": tokens["danger"],
            "info": tokens["primary"],
        }

    def show_message(self, text: str, state: str = "ok") -> None:
        self._state = state
        colors = self._state_colors()
        color = colors.get(state, colors["info"])
        self.label.setStyleSheet(
            f"color: {theme.current_tokens()['text']}; background: transparent;"
        )
        self.label.setText(text)
        self.dot.setStyleSheet(f"color: {color}; background: transparent;")
        self.show()
        self.raise_()
        self.reposition()
        self._timer.start()

    def restyle(self) -> None:
        super().restyle()
        if not self.label.text():
            return
        colors = self._state_colors()
        color = colors.get(self._state, colors["info"])
        self.label.setStyleSheet(
            f"color: {theme.current_tokens()['text']}; background: transparent;"
        )
        self.dot.setStyleSheet(f"color: {color}; background: transparent;")

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        # Tính bề rộng theo nội dung trước khi adjustSize: QLabel word-wrap có
        # sizeHint rất hẹp, để tự nhiên toast sẽ bị bó thành cột chữ hẹp.
        metrics = QFontMetricsF(self.label.font())
        wanted = metrics.horizontalAdvance(self.label.text()) + 56
        self.label.setMinimumWidth(int(max(180.0, min(380.0, wanted - 30))))
        self.adjustSize()
        margin = 26
        x = parent.width() - self.width() - margin
        # Nằm trên status bar (34px) + lề dưới của khung kính.
        y = parent.height() - 34 - 16 - self.height() - self._bottom_margin(parent)
        self.move(max(margin, int(x)), max(margin, int(y)))

    @staticmethod
    def _bottom_margin(parent: QWidget) -> int:
        getter = getattr(parent, "frame_margin", None)
        return int(getter()) if callable(getter) else 0


def make_button(
    text: str,
    variant: str = "",
    tooltip: str = "",
    *,
    minimum_height: int = 38,
) -> AeroGlossyButton:
    """Nút với biến thể `primary`/`success`/`danger`/`subtle`/`ghost`/`tertiary`."""
    return AeroGlossyButton(text, variant, tooltip, minimum_height)


def restyle_tree(root: QWidget) -> None:
    """Gọi `restyle()` cho mọi component tự vẽ sau khi đổi theme."""
    for kind in (
        AeroSurface,
        StatTile,
        ActionTile,
        ActivityFeed,
        AeroDropZone,
        CardHeader,
        EmptyState,
        ErrorBanner,
        DataTable,
        Field,
        FilePicker,
        NumberField,
        Toast,
        AeroBadge,
    ):
        for widget in root.findChildren(kind):
            restyle = getattr(widget, "restyle", None)
            if restyle is not None:
                restyle()
    root.update()


__all__ = [
    "ActionTile",
    "ActivityFeed",
    "AeroBadge",
    "AeroCheckBox",
    "AeroGlassCard",
    "AeroGlossyButton",
    "AeroIcon",
    "AeroIconButton",
    "AeroLineEdit",
    "AeroSeparator",
    "AeroSlider",
    "AeroWindowButton",
    "BrandMark",
    "BrandOrb",
    "Card",
    "CardHeader",
    "ChevronComboBox",
    "DataTable",
    "DropZone",
    "ElidedLabel",
    "EmptyState",
    "ErrorBanner",
    "Field",
    "FileEdit",
    "FilePicker",
    "IconGlyph",
    "NumberInput",
    "ShimmerProgressBar",
    "StatTile",
    "StatusPill",
    "Surface",
    "TableHeader",
    "ThemedButton",
    "Toast",
    "glyph_path",
    "make_button",
    "restyle_tree",
]
