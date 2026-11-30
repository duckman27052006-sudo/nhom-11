"""Phòng trưng bày widget Aero — kiểm thử trực quan toàn bộ control.

Chạy::

    python -m tftp.gui.gallery

Cửa sổ này dựng đủ bộ control của ``widgets.py`` trên nền kính + cảnh Aero:
nút gel ở mọi biến thể, ô nhập, combo, số, checkbox, slider, thanh tiến trình
(dải sáng shimmer), pill trạng thái, icon skeuomorphic, bảng file và toast.
Dùng để soát giao diện sau khi chỉnh token mà không phải bật app thật.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from . import scene, theme
from .components import (
    AeroCheckBox,
    AeroGlossyButton,
    AeroIcon,
    AeroIconButton,
    AeroLineEdit,
    Card,
    CardHeader,
    ChevronComboBox,
    DataTable,
    Field,
    NumberInput,
    ShimmerProgressBar,
    StatTile,
    StatusPill,
    Toast,
    make_button,
)
from .widgets import (
    AeroSeparator,
    AeroSlider,
    AeroWindowButton,
    BrandOrb,
)
from .window_frame import AeroFramelessWindow


class GalleryTitleBar(QWidget):
    """Thanh tiêu đề rút gọn cho cửa sổ gallery."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(58)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 9, 14, 11)
        row.setSpacing(12)
        row.addWidget(BrandOrb(32), 0, Qt.AlignmentFlag.AlignVCenter)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel("Frutiger Aero — Widget Gallery")
        self.title.setFont(theme.bold(12.5))
        titles.addWidget(self.title)
        self.subtitle = QLabel("PYSIDE6 · QPAINTER · DWM BLUR")
        self.subtitle.setFont(theme.caps_font(7.0))
        titles.addWidget(self.subtitle)
        row.addLayout(titles)
        row.addStretch(1)
        self.theme_button = AeroIconButton("moon", "Đổi nền sáng / tối", 30, "subtle")
        row.addWidget(self.theme_button, 0, Qt.AlignmentFlag.AlignVCenter)
        controls = QHBoxLayout()
        controls.setSpacing(3)
        controls.setContentsMargins(0, 0, 0, 0)
        self.min_button = AeroWindowButton("min")
        self.max_button = AeroWindowButton("max")
        self.close_button = AeroWindowButton("close")
        for button in (self.min_button, self.max_button, self.close_button):
            controls.addWidget(button)
        row.addLayout(controls)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = theme.current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = float(self.width()), float(self.height())
        window = self.window()
        radius = window.frame_radius() if hasattr(window, "frame_radius") else 16.0
        path = QPainterPath()
        path.addRoundedRect(0.0, 0.0, width, height + radius, radius, radius)
        stops = (
            ((0.0, "#F0FFFFFF"), (0.5, "#DFFFFEFF"), (1.0, "#C8E6FAFF"))
            if theme.is_light()
            else ((0.0, "#5AFFFFFF"), (0.5, "#33FFFFFF"), (1.0, "#1A8CD4FF"))
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.brush(theme.linear_gradient(
            QRectF(0.0, 0.0, 0.0, height), stops, key="gallery-titlebar")))
        painter.drawPath(path)
        painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 180), 1.0))
        painter.drawLine(QPointF(0.0, height - 1.2), QPointF(width, height - 1.2))
        painter.setPen(theme.pen(theme.with_alpha(t["shadow"], 60), 1.0))
        painter.drawLine(QPointF(0.0, height - 0.2), QPointF(width, height - 0.2))
        painter.end()


class GalleryWindow(AeroFramelessWindow):
    """Cửa sổ trưng bày widget."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Frutiger Aero — Widget Gallery")
        self.resize(1180, 900)
        self.setMinimumSize(900, 620)
        self.theme_name = "light"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title_bar = GalleryTitleBar()
        self.title_bar.theme_button.clicked.connect(self.toggle_theme)
        self.title_bar.min_button.clicked.connect(self.minimize_window)
        self.title_bar.max_button.clicked.connect(self.toggle_maximize)
        self.title_bar.close_button.clicked.connect(self.close)
        outer.addWidget(self.title_bar)

        content = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        # Nền trong suốt bằng palette, KHÔNG dùng WA_TranslucentBackground trên
        # trang: kết hợp thuộc tính đó với stylesheet của QScrollArea khiến Qt
        # "khoét" vùng trong suốt và xoá mất cảnh nền phía sau (Qt 6.12).
        for widget in (content, scroll, scroll.viewport()):
            widget.setAutoFillBackground(False)
            palette = widget.palette()
            palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
            palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
            widget.setPalette(palette)
        theme.apply_scroll_style(scroll)
        outer.addWidget(scroll, 1)

        grid = QVBoxLayout(content)
        grid.setContentsMargins(26, 20, 26, 26)
        grid.setSpacing(18)

        grid.addWidget(self._buttons_card())
        grid.addWidget(self._fields_card())

        mid = QHBoxLayout()
        mid.setSpacing(18)
        mid.addWidget(self._progress_card(), 3)
        mid.addWidget(self._status_card(), 2)
        grid.addLayout(mid)

        grid.addWidget(self._icons_card())
        grid.addWidget(self._table_card())
        grid.addStretch(1)

        self.toast = Toast(self)
        self.toast.hide()
        self._sync_frame()
        self._apply_theme_to_widgets()

        self._value = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick_progress)
        self._timer.start()

    # ------------------------------------------------------------- helpers ---
    def _sync_frame(self) -> None:
        margin = self.frame_margin()
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(margin, margin, margin, margin)
        self.title_bar.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        if self.toast.isVisible():
            self.toast.reposition()
        super().resizeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_frame()

    def _apply_theme_to_widgets(self) -> None:
        from .components import restyle_tree

        restyle_tree(self)
        tokens = theme.current_tokens()
        self.title_bar.title.setStyleSheet(
            f"color: {tokens['text']}; background: transparent;"
        )
        self.title_bar.subtitle.setStyleSheet(
            f"color: {tokens['primary']}; background: transparent;"
        )
        for scroll in self.findChildren(QScrollArea):
            theme.apply_scroll_style(scroll)
        for table in self.findChildren(QTableWidget):
            theme.apply_table_style(table)
            theme.apply_input_palette(table)
            theme.apply_input_palette(table.viewport())
            theme.apply_input_palette(table.horizontalHeader())
        self.update()

    # --------------------------------------------------------------- cards ---
    def _buttons_card(self) -> Card:
        card = Card()
        card.add(CardHeader(
            "Nút bấm", "Gel bóng, gloss nửa trên, viền kép và quầng sáng khi hover.",
            icon="bolt",
        ))
        card.add(AeroSeparator())

        rows = (
            (
                ("primary", "Nút chính"),
                ("success", "Khởi động"),
                ("danger", "Dừng lại"),
                ("warning", "Cảnh báo"),
            ),
            (
                ("subtle", "Nút phụ"),
                ("ghost", "Nút mờ"),
                ("tertiary", "Liên kết"),
                ("", "Viền kính"),
            ),
        )
        for row_spec in rows:
            row = QHBoxLayout()
            row.setSpacing(10)
            for variant, label in row_spec:
                button = AeroGlossyButton(label, variant, minimum_height=38)
                row.addWidget(button)
            row.addStretch(1)
            card.add_layout(row)

        extras = QHBoxLayout()
        extras.setSpacing(10)
        icon_button = make_button("Tải về", "primary", minimum_height=40)
        icon_button.set_icon("down")
        disabled = make_button("Bị khoá", "danger", minimum_height=40)
        disabled.setEnabled(False)
        checked = AeroGlossyButton("Đang chọn", "seg_active", minimum_height=34)
        checked.setCheckable(True)
        checked.setChecked(True)
        rounded = make_button("Thẻ pill", "subtle", minimum_height=30)
        rounded.set_radius(15)
        extras.addWidget(icon_button)
        extras.addWidget(disabled)
        extras.addWidget(checked)
        extras.addWidget(rounded)
        extras.addStretch(1)
        for kind in ("sun", "moon", "refresh", "gear", "log"):
            extras.addWidget(AeroIconButton(kind, f"Nút icon {kind}", 34))
        card.add_layout(extras)
        return card

    def _fields_card(self) -> Card:
        card = Card()
        card.add(CardHeader(
            "Ô nhập liệu", "Kính lõm, focus phát sáng cyan; slider núm giọt nước.",
            icon="sliders",
        ))
        card.add(AeroSeparator())

        top = QHBoxLayout()
        top.setSpacing(14)
        self.line_edit = AeroLineEdit("giao diện frutiger aero")
        top.addWidget(Field("Ô nhập", self.line_edit, "Viền sáng khi focus"), 2)
        readonly = AeroLineEdit("http://192.168.10.10:8080")
        readonly.setReadOnly(True)
        readonly.set_read_only_look(True)
        readonly.setFont(theme.font(10, mono=True))
        top.addWidget(Field("Chỉ đọc", readonly), 2)
        invalid = AeroLineEdit("sai-ten-file?.bin")
        invalid.set_invalid(True)
        top.addWidget(Field("Lỗi", invalid, "Tên file không hợp lệ"), 2)
        card.add_layout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        combo = ChevronComboBox()
        combo.addItems(("octet", "netascii", "mail"))
        bottom.addWidget(Field("Chế độ", combo), 2)
        bottom.addWidget(Field("Blksize", NumberInput(8, 65464, 1468)), 2)
        bottom.addWidget(
            Field("Timeout", NumberInput(1, 120, 5, suffix=" s")), 2
        )
        card.add_layout(bottom)

        toggles = QHBoxLayout()
        toggles.setSpacing(22)
        for label, state in (
            ("Không ghi đè", True),
            ("Bật option RFC 2347", True),
            ("Giới hạn 100 req/s", False),
        ):
            box = AeroCheckBox(label)
            box.setChecked(state)
            toggles.addWidget(box)
        toggles.addStretch(1)
        card.add_layout(toggles)

        self.slider = AeroSlider()
        self.slider.setRange(0, 100)
        self.slider.setValue(58)
        self.slider.valueChanged.connect(self._on_slider)
        slider_row = QHBoxLayout()
        slider_row.setSpacing(12)
        self.slider_label = QLabel("58 %")
        self.slider_label.setFont(theme.font(9.5, mono=True))
        slider_row.addWidget(self.slider, 1)
        slider_row.addWidget(self.slider_label, 0)
        card.add(Field("Tốc độ mô phỏng", self._wrap(slider_row)))
        return card

    @staticmethod
    def _wrap(layout) -> QWidget:
        holder = QWidget()
        holder.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        return holder

    def _progress_card(self) -> Card:
        card = Card()
        card.add(CardHeader(
            "Thanh tiến trình",
            "Rãnh kính lõm, khối gel xanh lá kiểu Windows 7 + dải shimmer.",
            icon="refresh",
        ))
        card.add(AeroSeparator())
        self.progress = ShimmerProgressBar()
        card.add(Field("Đang truyền", self.progress))
        self.progress_status = QLabel("0 %")
        self.progress_status.setFont(theme.font(9, mono=True))
        card.add(self.progress_status)

        self.busy = ShimmerProgressBar()
        self.busy.set_busy(True)
        card.add(Field("Không rõ tổng (marquee)", self.busy))

        self.ok_bar = ShimmerProgressBar()
        self.ok_bar.set_progress(1, 1)
        self.ok_bar.set_state("ok")
        card.add(Field("Hoàn tất", self.ok_bar))

        self.err_bar = ShimmerProgressBar()
        self.err_bar.set_progress(1, 2)
        self.err_bar.set_state("err")
        card.add(Field("Lỗi", self.err_bar))
        return card

    def _status_card(self) -> Card:
        card = Card()
        card.add(CardHeader("Trạng thái & thẻ", "Pill gel có chấm nhịp thở.", icon="globe"))
        card.add(AeroSeparator())
        for state, text in (
            ("idle", "Server đang tắt"),
            ("ok", "Server đang chạy · :6969"),
            ("busy", "Đang truyền file"),
            ("warn", "Đang khởi động"),
            ("err", "Server lỗi"),
        ):
            pill = StatusPill(text, state, width=250)
            card.add(pill)
        card.add(AeroSeparator())
        stats = QHBoxLayout()
        stats.setSpacing(12)
        stats.addWidget(StatTile("File trong root", icon="file"), 1)
        stats.addWidget(StatTile("Phiên đang mở", icon="globe"), 1)
        card.add_layout(stats)
        toast_button = make_button("Bắn toast thử", "subtle", minimum_height=34)
        toast_button.clicked.connect(self._show_toast)
        card.add(toast_button)
        return card

    def _icons_card(self) -> Card:
        card = Card()
        card.add(CardHeader(
            "Icon skeuomorphic", "Badge gel bóng + glyph khắc nổi có đổ bóng.",
            icon="leaf",
        ))
        card.add(AeroSeparator())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        kinds = (
            "down", "upload", "folder", "file", "globe",
            "sliders", "log", "gear", "clock", "shield",
            "bolt", "leaf", "refresh", "x", "check",
            "sun", "moon", "drop",
        )
        for index, kind in enumerate(kinds):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            icon = AeroIcon(kind, 20, box=44)
            cell.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
            label = QLabel(kind)
            label.setFont(theme.font(7.5, mono=True))
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            label.setProperty("tokenColor", "text_subtle")
            label.setStyleSheet(
                f"color: {theme.current_tokens()['text_subtle']}; background: transparent;"
            )
            cell.addWidget(label)
            grid.addLayout(cell, index // 9, index % 9)
        card.add_layout(grid)
        return card

    def _table_card(self) -> Card:
        card = Card()
        card.add(CardHeader(
            "Bảng dữ liệu", "Header kính, hàng zebra, chọn hàng gradient aqua.",
            icon="file",
        ))
        card.add(AeroSeparator())
        self.table = DataTable(
            ["Tên file", "Kích thước", "Sửa lần cuối"],
            minimum_height=230,
            numeric_columns=(1,),
        )
        for name, size, when in (
            ("anh-nen-4k.png", "8.4 MB", "2026-11-28 21:04"),
            ("bao-cao-tuan.pdf", "1.2 MB", "2026-11-27 09:31"),
            ("firmware.bin", "512 KB", "2026-11-26 14:55"),
            ("notes.txt", "4 KB", "2026-11-25 18:12"),
        ):
            self.table.add_row([name, size, when], right_align=(1,))
        card.add(self.table)
        return card

    # ----------------------------------------------------------- hành vi ---
    @Slot()
    def _on_slider(self, value: int) -> None:
        self.slider_label.setText(f"{value} %")

    @Slot()
    def _tick_progress(self) -> None:
        self._value = (self._value + 0.9) % 100.0
        total = 100
        self.progress.set_progress(int(self._value), total)
        self.progress_status.setText(f"{int(self._value)} % · 1.4 MB / 2.3 MB")

    @Slot()
    def _show_toast(self) -> None:
        self.toast.show_message("Đã sao chép http://192.168.10.10:8080", "ok")

    @Slot()
    def toggle_theme(self) -> None:
        self.theme_name = "dark" if self.theme_name == "light" else "light"
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app, self.theme_name)
        scene.clear_cache()
        self.title_bar.theme_button.set_icon(
            "moon" if self.theme_name == "light" else "sun"
        )
        self._apply_theme_to_widgets()
        self.refresh_window_effects()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        self.paint_frame(painter)
        painter.end()


def main(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setStyle("Fusion")
    theme.apply_fonts(app)
    theme.apply_theme(app, "light")
    window = GalleryWindow()
    window.show()
    window.refresh_window_effects()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["GalleryWindow", "main"]
