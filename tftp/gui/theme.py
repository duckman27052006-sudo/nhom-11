"""Hệ thống thiết kế **Frutiger Aero** cho GUI TFTP Console.

Ngôn ngữ thị giác: kỷ nguyên Windows Vista/7 Aero Glass và iOS đời đầu — kính
mờ trong suốt, bề mặt gel bóng như giọt nước, ánh sáng tự nhiên, tông xanh da
trời/ngọc/lá, chiều sâu 3D nhẹ và chữ mực xanh đậm có quầng sáng.

Cấu trúc
--------
``theme.py`` (file này) lo **token** và **bộ vẽ nguyên thuỷ**:

  * token màu cho 2 theme (``LIGHT`` / ``DARK``) + dải gel cho nút (``GEL``);
  * thang typography và font cache;
  * :class:`QPalette` cho control do hệ điều hành vẽ;
  * helper vẽ 4 lớp chuẩn Aero: nền gradient → gloss nửa trên → viền kép →
    quầng sáng, dùng chung cho mọi widget trong ``widgets.py``;
  * QSS **cục bộ** cho vài control Qt không thể tự vẽ (bảng, tab, scrollbar…).

Hiệu năng
---------
`QPen`, `QBrush`, `QFont`, gradient đều được cache theo khoá (màu, độ dày,
kích thước) và xoá cache khi đổi theme. Nhờ vậy ``paintEvent`` chỉ còn lệnh vẽ,
không cấp phát đối tượng mới mỗi frame — điều kiện để hover animation 60 fps.

Quy ước màu: token thường là ``#RRGGBB``; token kính dùng ``#AARRGGBB`` (alpha
đầu — đúng định dạng `QColor` nhận) để QPainter pha lên phông nền phía sau.
"""

from __future__ import annotations

from bisect import bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QRadialGradient,
)

# --------------------------------------------------------------------- font ---
# Segoe UI là font chuẩn của Windows Vista/7 — đúng tinh thần Frutiger Aero.
SANS = [
    "Segoe UI",
    "Segoe UI Variable Text",
    "Frutiger",
    "Helvetica Neue",
    "Inter",
    "Roboto",
    "Arial",
]
MONO = ["Cascadia Mono", "Cascadia Code", "Consolas", "JetBrains Mono", "Courier New"]

_sans_family = SANS[-1]
_mono_family = MONO[-1]


def _first_available(families: list[str]) -> str:
    available = set(QFontDatabase.families())
    for family in families:
        if family in available:
            return family
    return families[-1]


def apply_fonts(app) -> tuple[str, str]:
    """Chọn font thật có trên máy và đặt làm font mặc định của app."""
    global _sans_family, _mono_family, _GENERATION
    _sans_family = _first_available(SANS)
    _mono_family = _first_available(MONO)
    font = QFont(_sans_family)
    font.setPointSizeF(10.5)
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(font)
    _invalidate_caches()
    _GENERATION += 1
    return _sans_family, _mono_family


# ------------------------------------------------------------------- caches ---
_GENERATION = 0
_CACHE_LIMIT = 1024
_FONT_CACHE: dict[tuple, QFont] = {}
_PEN_CACHE: dict[tuple, QPen] = {}
_BRUSH_CACHE: dict[tuple, QBrush] = {}
_GRAD_CACHE: dict[tuple, object] = {}
_GRAD_BRUSH_CACHE: dict[int, QBrush] = {}
_COLOR_CACHE: dict[str, QColor] = {}


def _invalidate_caches() -> None:
    _FONT_CACHE.clear()
    _PEN_CACHE.clear()
    _BRUSH_CACHE.clear()
    _GRAD_CACHE.clear()
    _GRAD_BRUSH_CACHE.clear()


def _guard(cache: dict) -> None:
    """Chặn cache phình vô hạn khi cửa sổ đổi kích thước liên tục."""
    if len(cache) > _CACHE_LIMIT:
        cache.clear()


def generation() -> int:
    """Tăng mỗi lần đổi theme/font — widget dùng để biết khi nào vẽ lại cache."""
    return _GENERATION


def _color_key(value: str | QColor) -> str:
    return value.name(QColor.NameFormat.HexArgb) if isinstance(value, QColor) else value


def qcolor(value: str | QColor) -> QColor:
    """Nhận ``#RRGGBB`` / ``#AARRGGBB`` / `QColor` và trả bản sao `QColor`.

    Trả **bản sao** để nơi gọi đổi alpha (``color.setAlpha(...)``) không làm
    hỏng giá trị đang nằm trong cache.
    """
    if isinstance(value, QColor):
        return QColor(value)
    key = value
    cached = _COLOR_CACHE.get(key)
    if cached is None:
        parsed = QColor(key)
        if not parsed.isValid():
            parsed = QColor("#000000")
        if len(_COLOR_CACHE) > 512:
            _COLOR_CACHE.clear()
        _COLOR_CACHE[key] = parsed
        cached = parsed
    return QColor(cached)


def with_alpha(value: str | QColor, alpha: int) -> QColor:
    color = qcolor(value)
    color.setAlpha(max(0, min(255, int(alpha))))
    return color


# --------------------------------------------------------------- typography ---
def font(
    size: float = 10.0,
    *,
    weight: QFont.Weight = QFont.Weight.Normal,
    mono: bool = False,
    letter_spacing: float = 0.0,
) -> QFont:
    """QFont theo thang typography (cache theo tham số)."""
    key = (round(size * 4), int(weight), mono, round(letter_spacing, 1))
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    f = QFont(_mono_family if mono else _sans_family)
    f.setPointSizeF(size)
    f.setWeight(weight)
    if letter_spacing:
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100 + letter_spacing)
    _guard(_FONT_CACHE)
    _FONT_CACHE[key] = f
    return f


def medium(size: float = 10.0, *, mono: bool = False) -> QFont:
    return font(size, weight=QFont.Weight.Medium, mono=mono)


def bold(size: float = 10.0, *, mono: bool = False) -> QFont:
    return font(size, weight=QFont.Weight.Bold, mono=mono)


def semibold(size: float = 10.0, *, mono: bool = False) -> QFont:
    return font(size, weight=QFont.Weight.DemiBold, mono=mono)


def label_font(size: float = 9.0, mono: bool = False) -> QFont:
    """Nhãn phụ: hơi đậm để đứng vững trên nền kính."""
    return font(size, weight=QFont.Weight.DemiBold, mono=mono)


def caps_font(size: float = 8.0) -> QFont:
    """Nhãn viết hoa kiểu Aero (eyebrow/badge): đậm + giãn chữ."""
    return font(size, weight=QFont.Weight.Bold, letter_spacing=14.0)


# Thang typography dùng lại trong main_window/widgets.
SIZE_HERO = 23.0
SIZE_TITLE = 15.0
SIZE_CARD_TITLE = 12.5
SIZE_BODY = 10.5
SIZE_SMALL = 9.5
SIZE_CAPTION = 8.5
SIZE_EYEBROW = 7.5
SIZE_NUMBER = 21.0


# -------------------------------------------------------------------- tokens ---
LIGHT: dict[str, str] = {
    # Bề mặt / đường kẻ
    "bg": "#63C1E8",
    "surface": "#F8FDFF",
    "surface_alt": "#E7F7FF",
    "surface_sunken": "#CDEDFB",
    "border": "#B6E2F4",
    "border_strong": "#79C8E9",
    # Chữ
    "text": "#07293D",
    "text_muted": "#2A5A72",
    "text_subtle": "#4A7C90",
    "text_on_glass": "#0A3348",
    # Accent
    "primary": "#0A6EA8",
    "primary_hover": "#1E97D6",
    "primary_pressed": "#05507B",
    "primary_soft": "#D4F1FF",
    "primary_border": "#8AD8F6",
    "on_primary": "#FFFFFF",
    "focus": "#2BD8F5",
    "lowlight": "#2FA8DE",
    "accent_text": "#0A6EA8",
    # Trạng thái
    "success": "#1C9A4F",
    "success_soft": "#DEF8E6",
    "success_border": "#9CE2B6",
    "warning": "#A06A00",
    "warning_soft": "#FFF2D2",
    "warning_border": "#EDCB8B",
    "danger": "#BE2B21",
    "danger_soft": "#FFE3DF",
    "danger_border": "#F3B0A8",
    # Khác
    "shadow": "#053B58",
    "terminal": "#F7FDFF",
    "terminal_border": "#B4E5F8",
    "log_info": "#0B3B51",
    "log_debug": "#5E8394",
    "log_warning": "#8F5C00",
    "log_error": "#B4291F",
    # Kính (ARGB)
    "glass_hi": "#F5FFFFFF",
    "glass_top": "#DEFFFFFF",
    "glass_mid": "#A8FFFFFF",
    "glass_low": "#82CFEFFF",
    "glass_bottom": "#BEFFFFFF",
    "glass_edge": "#EFFFFFFF",
    "glass_shine": "#FFFFFFFF",
    "glass_inner": "#38FFFFFF",
    "glass_tint": "#14006FB8",
    "glass_shade": "#1C03294A",
    "glass_shadow": "#5C04304D",
    # Phông nền (scene)
    "sky_a": "#075A9C",
    "sky_b": "#0F7BC2",
    "sky_c": "#2FA4E2",
    "sky_d": "#6FC6EF",
    "sky_e": "#C9EEFB",
    "sun": "#FFFFFF",
    "aurora_a": "#2E4FD8FF",
    "aurora_b": "#3A00E5FF",
    "aurora_c": "#224FACFE",
    "hill_front": "#4CA55F",
    "hill_back": "#2C7545",
    "hill_light": "#D8F7B2",
    "bubble": "#66FFFFFF",
}

DARK: dict[str, str] = {
    "bg": "#041522",
    "surface": "#0B2838",
    "surface_alt": "#10344A",
    "surface_sunken": "#071F2D",
    "border": "#1D4C66",
    "border_strong": "#2F6C8A",
    "text": "#EAF9FF",
    "text_muted": "#A6C8D9",
    "text_subtle": "#87AFC2",
    "text_on_glass": "#EAF9FF",
    "primary": "#1F93C6",
    "primary_hover": "#33B2E4",
    "primary_pressed": "#166F98",
    "primary_soft": "#0D3245",
    "primary_border": "#2E6F92",
    "on_primary": "#04222F",
    "focus": "#45E6FF",
    "lowlight": "#0C6C94",
    "accent_text": "#6FD9F9",
    "success": "#4BD983",
    "success_soft": "#0B2E1F",
    "success_border": "#1F6040",
    "warning": "#FFC868",
    "warning_soft": "#2B2209",
    "warning_border": "#5E4A12",
    "danger": "#FF8577",
    "danger_soft": "#301312",
    "danger_border": "#5E2723",
    "shadow": "#000000",
    "terminal": "#04161F",
    "terminal_border": "#1C455C",
    "log_info": "#D8F0FA",
    "log_debug": "#7398AA",
    "log_warning": "#FFC868",
    "log_error": "#FF9184",
    "glass_hi": "#22FFFFFF",
    "glass_top": "#3DFFFFFF",
    "glass_mid": "#1EFFFFFF",
    "glass_low": "#1E64C8FF",
    "glass_bottom": "#2AFFFFFF",
    "glass_edge": "#7AA8E4FF",
    "glass_shine": "#96FFFFFF",
    "glass_inner": "#24FFFFFF",
    "glass_tint": "#2464C8FF",
    "glass_shade": "#3D000000",
    "glass_shadow": "#80000000",
    "sky_a": "#010A12",
    "sky_b": "#03141F",
    "sky_c": "#052437",
    "sky_d": "#083B57",
    "sky_e": "#0D5372",
    "sun": "#CFEFFF",
    "aurora_a": "#3A88D317",
    "aurora_b": "#4000F2FE",
    "aurora_c": "#2A6F9BFF",
    "hill_front": "#0D3A29",
    "hill_back": "#08291F",
    "hill_light": "#2E8150",
    "bubble": "#33FFFFFF",
}


# ------------------------------------------------------------- gel gradients ---
# 5 stop: đỉnh sáng (gloss) → bản thể → "eo" tối (đường thuỷ phân) → chân tối
# → ánh phản chiếu ở đáy. Đây là công thức nút gel Aero cổ điển.
GEL: dict[str, tuple[str, ...]] = {
    "aqua": ("#7FDBFF", "#2FA9E4", "#0A7AB8", "#04557F", "#3BA6DC"),
    "sky": ("#BDF0FF", "#63CBF7", "#1C90CE", "#0A5F8E", "#57BDF0"),
    "green": ("#D6FFE4", "#84EFA8", "#2FBE60", "#0C7C3C", "#4FD481"),
    "lime": ("#F2FFD0", "#CBEF7C", "#8ACB3C", "#4F8A1B", "#A9DD6A"),
    "gold": ("#FFF0BF", "#FFD768", "#F0AC1C", "#B07100", "#FFC849"),
    "danger": ("#FFA79B", "#EE5C4E", "#C92F25", "#8B1712", "#DC4437"),
    "glass": ("#FFFFFFFF", "#E4FBFFFF", "#BFE9FAFF", "#A7CFEEFF", "#E8FFFFFF"),
    "glass_dark": ("#5CFFFFFF", "#3AFFFFFF", "#22FFFFFF", "#1A7FB4D8", "#4AFFFFFF"),
}

GEL_TEXT: dict[str, str] = {
    "aqua": "#FFFFFF",
    "sky": "#04364B",
    "green": "#04381D",
    "lime": "#2B4400",
    "gold": "#4A2D00",
    "danger": "#FFFFFF",
    "glass": "#1B5872",
    "glass_dark": "#D6F1FF",
}

# Stop cho 5 màu ở trên: gloss tới 0.46, "eo" 0.50, chân 0.54.
_GEL_STOPS = (0.0, 0.44, 0.50, 0.54, 1.0)


def theme_tokens(name: str) -> dict[str, str]:
    return LIGHT if name == "light" else DARK


def gel_text(kind: str) -> str:
    """Màu chữ tương phản cho từng họ gel (kính tối có chữ sáng)."""
    if kind == "glass" and not is_light():
        kind = "glass_dark"
    return GEL_TEXT.get(kind, _tokens["text_muted"])


# ------------------------------------------------------------ trạng thái theme ---
_THEME_NAME = "light"
_tokens: dict[str, str] = dict(LIGHT)


def current_tokens() -> dict[str, str]:
    return _tokens


def is_light() -> bool:
    return _THEME_NAME == "light"


def theme_name() -> str:
    return _THEME_NAME


def apply_theme(app, name: str) -> None:
    """Đổi theme toàn app: ghi token, nạp palette, xoá cache vẽ."""
    global _THEME_NAME, _tokens, _GENERATION
    _THEME_NAME = "light" if str(name).startswith("light") else "dark"
    _tokens = dict(theme_tokens(_THEME_NAME))
    _invalidate_caches()
    _GENERATION += 1
    if app is not None:
        app.setPalette(build_palette(_tokens))


def build_palette(t: dict[str, str]) -> QPalette:
    """QPalette cho control do hệ điều hành vẽ (input, bảng, menu…).

    Palette là kênh chuẩn của Qt và không bị giới hạn như stylesheet, nên mọi
    control đều nhận đúng màu ở cả hai theme.
    """
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(t["bg"]))
    p.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    p.setColor(QPalette.ColorRole.Base, QColor(t["surface"]))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(t["surface_alt"]))
    p.setColor(QPalette.ColorRole.Text, QColor(t["text"]))
    p.setColor(QPalette.ColorRole.Button, QColor(t["surface"]))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(t["text"]))
    p.setColor(QPalette.ColorRole.BrightText, QColor(t["danger"]))
    p.setColor(QPalette.ColorRole.Highlight, QColor(t["primary"]))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(t["on_primary"]))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor(t["surface"]))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(t["text"]))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(t["text_subtle"]))
    p.setColor(QPalette.ColorRole.Link, QColor(t["primary"]))
    p.setColor(QPalette.ColorRole.Mid, QColor(t["border_strong"]))
    p.setColor(QPalette.ColorRole.Dark, QColor(t["border"]))
    p.setColor(QPalette.ColorRole.Light, QColor(t["surface_alt"]))
    p.setColor(QPalette.ColorRole.Midlight, QColor(t["border"]))
    p.setColor(QPalette.ColorRole.Shadow, QColor(t["shadow"]))

    disabled = QPalette.ColorGroup.Disabled
    p.setColor(disabled, QPalette.ColorRole.Text, QColor(t["text_subtle"]))
    p.setColor(disabled, QPalette.ColorRole.WindowText, QColor(t["text_subtle"]))
    p.setColor(disabled, QPalette.ColorRole.ButtonText, QColor(t["text_subtle"]))
    p.setColor(disabled, QPalette.ColorRole.HighlightedText, QColor(t["surface"]))
    return p


def apply_input_palette(widget) -> None:
    """Palette tường minh cho control con: nền trong suốt để kính hiện qua."""
    t = current_tokens()
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
    pal.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
    pal.setColor(QPalette.ColorRole.Text, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, with_alpha(t["surface_alt"], 46))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(t["primary"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(t["on_primary"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(t["text_subtle"]))
    pal.setColor(QPalette.ColorRole.Mid, QColor(t["border_strong"]))
    pal.setColor(QPalette.ColorRole.Dark, QColor(t["border"]))
    pal.setColor(QPalette.ColorRole.Light, QColor(t["surface_alt"]))
    pal.setColor(QPalette.ColorRole.Shadow, QColor(t["border_strong"]))
    widget.setPalette(pal)


# ---------------------------------------------------------------------- QSS ---
def qss_color(value: str | QColor) -> str:
    """Đổi màu sang ``rgba(r, g, b, a)`` — dạng alpha duy nhất QSS luôn hiểu.

    QSS không nhận ``#AARRGGBB`` và cũng không nhận alpha thập phân
    (``rgba(…, 0.35)``), nên mọi màu đưa vào stylesheet đều đi qua đây.
    """
    color = qcolor(value)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"


def _glass_qss_colors() -> tuple[str, str, str]:
    """(nền, viền trong, viền ngoài) của ô kính, dạng rgba cho QSS."""
    if is_light():
        return (
            qss_color(with_alpha("#FFFFFF", 219)),
            qss_color(with_alpha("#FFFFFF", 250)),
            qss_color(with_alpha("#095C84", 56)),
        )
    return (
        qss_color(with_alpha("#08202F", 184)),
        qss_color(with_alpha("#78C4E4", 107)),
        qss_color(with_alpha("#000000", 115)),
    )


def apply_popup_style(widget) -> None:
    """ComboBox tự vẽ: thân trong suốt (nền do paintEvent lo) + popup kính.

    Qt thay toàn bộ stylesheet của widget mỗi lần `setStyleSheet`, nên quy tắc
    "thân trong suốt" phải nằm **cùng** chuỗi với quy tắc popup; nếu chỉ đặt
    popup, Fusion sẽ vẽ lại khung xám đè lên lớp kính.
    """
    t = current_tokens()
    widget.setStyleSheet(
        "QComboBox { background: transparent; border: none; padding-left: 11px; }"
        "QComboBox::drop-down { width: 0px; border: none; }"
        "QComboBox::down-arrow { width: 0px; height: 0px; image: none; }"
        "QComboBox QAbstractItemView {"
        f" background: {t['surface']};"
        f" color: {t['text']};"
        f" border: 1px solid {qss_color(t['border_strong'])};"
        " border-radius: 10px;"
        " padding: 4px;"
        " outline: none;"
        f" selection-background-color: {t['primary_soft']};"
        f" selection-color: {t['text']}; }}"
        "QComboBox QAbstractItemView::item { min-height: 24px; padding: 2px 8px; }"
    )


def apply_input_style(widget) -> None:
    """QSS cho `QLineEdit` không tự vẽ (popup/ô phụ)."""
    t = current_tokens()
    fill, inner, outer = _glass_qss_colors()
    widget.setStyleSheet(
        f"QLineEdit {{ background: {fill}; border: 1px solid {outer};"
        " border-radius: 11px; padding: 5px 10px;"
        f" color: {t['text']};"
        f" selection-background-color: {t['primary']};"
        f" selection-color: {t['on_primary']}; }}"
        f"QLineEdit:focus {{ border: 1px solid {t['focus']}; }}"
        f"QLineEdit:disabled {{ color: {t['text_subtle']};"
        f" background: {qss_color(with_alpha(t['surface'], 140))}; }}"
    )


def apply_table_style(widget) -> None:
    """Bảng: nền kính mờ, hàng chọn gradient aqua, lưới mảnh."""
    t = current_tokens()
    fill, inner, outer = _glass_qss_colors()
    selected_top = qss_color(with_alpha(t["primary_hover"], 235))
    selected_bottom = qss_color(with_alpha(t["primary"], 240))
    row_line = qss_color(with_alpha(t["primary"], 34))
    widget.setStyleSheet(
        "QTableWidget {"
        f" background: transparent; border: 1px solid {outer};"
        " border-radius: 14px;"
        f" color: {t['text']};"
        " gridline-color: transparent; outline: none;"
        f" alternate-background-color: {qss_color(with_alpha('#FFFFFF', 42))};"
        f" selection-background-color: {t['primary']};"
        f" selection-color: {t['on_primary']}; }}"
        f"QTableWidget::item {{ padding: 3px 10px;"
        f" border-bottom: 1px solid {row_line}; }}"
        "QTableWidget::item:selected {"
        " background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
        f" stop:0 {selected_top}, stop:1 {selected_bottom});"
        f" color: {t['on_primary']}; }}"
        "QTableWidget QTableCornerButton::section { background: transparent;"
        " border: none; }"
        "QHeaderView { background: transparent; }"
        f"QHeaderView::section {{ background: {fill}; border: none;"
        f" border-bottom: 1px solid {outer}; padding: 6px 10px;"
        f" color: {t['text_muted']}; }}"
    )


def apply_check_style(widget) -> None:
    """Checkbox của Qt: ẩn indicator (widget tự vẽ) nhưng vẫn giữ khoảng cách."""
    t = current_tokens()
    widget.setStyleSheet(
        f"QCheckBox {{ color: {t['text']}; spacing: 9px; background: transparent; }}"
        "QCheckBox::indicator { width: 0px; height: 0px; margin: 0px; }"
    )


def apply_tabs_style(widget) -> None:
    """QTabWidget kiểu cửa sổ kính: tab gel bóng, pane kính, không viền xám."""
    t = current_tokens()
    fill, inner, outer = _glass_qss_colors()
    if is_light():
        pane = qss_color(with_alpha("#FFFFFF", 165))
        tab_idle = qss_color(with_alpha("#D9F3FF", 120))
        tab_hover = qss_color(with_alpha("#EAFBFF", 190))
        tab_selected = (
            "qlineargradient(x1:0,y1:0,x2:0,y2:1,"
            f" stop:0 {qss_color('#FFFFFF')},"
            f" stop:0.55 {qss_color('#E8FAFF')},"
            f" stop:1 {qss_color('#BFEAFB')})"
        )
        tab_text = t["text_muted"]
        tab_text_on = t["primary"]
        bar_line = qss_color(with_alpha(t["primary"], 60))
        tab_edge = qss_color(with_alpha("#FFFFFF", 210))
    else:
        pane = qss_color(with_alpha("#04141F", 150))
        tab_idle = qss_color(with_alpha("#0E3247", 120))
        tab_hover = qss_color(with_alpha("#17475F", 180))
        tab_selected = (
            "qlineargradient(x1:0,y1:0,x2:0,y2:1,"
            f" stop:0 {qss_color(with_alpha('#8CD6FF', 70))},"
            f" stop:1 {qss_color(with_alpha('#0F3A52', 220))})"
        )
        tab_text = t["text_muted"]
        tab_text_on = t["text"]
        bar_line = qss_color(with_alpha("#8CD6FF", 70))
        tab_edge = qss_color(with_alpha("#8CD6FF", 110))
    widget.setStyleSheet(
        f"QTabWidget::pane {{ border: 1px solid {outer}; border-radius: 14px;"
        f" background: {pane}; top: -1px; margin-top: 2px; }}"
        f"QTabWidget::tab-bar {{ left: 6px; }}"
        f"QTabBar {{ background: transparent; }}"
        f"QTabBar::tab {{ background: {tab_idle}; color: {tab_text};"
        f" border: 1px solid {outer}; border-bottom: 1px solid {bar_line};"
        " padding: 7px 18px; margin-right: 4px; margin-bottom: -1px; min-height: 18px;"
        " border-top-left-radius: 11px; border-top-right-radius: 11px; }"
        f"QTabBar::tab:hover {{ background: {tab_hover}; color: {t['text']}; }}"
        f"QTabBar::tab:selected {{ background: {tab_selected}; color: {tab_text_on};"
        f" border-color: {inner}; border-bottom-color: {tab_edge};"
        " font-weight: 600; }"
        "QTabWidget QWidget { background: transparent; }"
    )


def apply_scroll_style(widget) -> None:
    """Scrollbar mảnh kiểu Aero: rãnh trong, tay nắm gel bóng, không mũi tên."""
    t = current_tokens()
    handle_top = qss_color(with_alpha("#FFFFFF", 210 if is_light() else 90))
    handle_bottom = qss_color(with_alpha(t["primary_hover"], 200 if is_light() else 150))
    handle_hover = qss_color(with_alpha(t["focus"], 210 if is_light() else 170))
    track = qss_color(with_alpha(t["surface"], 70 if is_light() else 40))
    border = qss_color(with_alpha("#FFFFFF", 140))
    widget.setStyleSheet(
        "QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }"
        "QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }"
        "QScrollBar::handle:vertical {"
        " background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
        f" stop:0 {handle_top}, stop:1 {handle_bottom});"
        f" border: 1px solid {border};"
        " border-radius: 4px; min-height: 34px; margin: 1px; }"
        "QScrollBar::handle:horizontal {"
        " background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
        f" stop:0 {handle_top}, stop:1 {handle_bottom});"
        f" border: 1px solid {border};"
        " border-radius: 4px; min-width: 34px; margin: 1px; }"
        f"QScrollBar::handle:hover {{ background: {handle_hover}; }}"
        "QScrollBar::add-page, QScrollBar::sub-page {"
        f" background: {track}; border-radius: 4px; }}"
        "QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px;"
        " background: transparent; border: none; }"
        "QScrollBar::up-arrow, QScrollBar::down-arrow,"
        "QScrollBar::left-arrow, QScrollBar::right-arrow {"
        " width: 0px; height: 0px; image: none; }"
    )


def apply_text_edit_style(widget, *, mono_size: float = 9.0) -> None:
    """Ô log: kính tối, chữ mono, bo góc, không viền xám của Fusion."""
    t = current_tokens()
    widget.setStyleSheet(
        f"QTextEdit {{ background: {t['terminal']}; color: {t['log_info']};"
        f" border: 1px solid {t['terminal_border']}; border-radius: 12px;"
        f" padding: 10px 12px; selection-background-color: {t['primary']};"
        f" selection-color: {t['on_primary']}; }}"
        f"QTextEdit:focus {{ border: 1px solid {t['focus']}; }}"
    )
    widget.setFont(font(mono_size, mono=True))


# ------------------------------------------------------------- paint helpers ---
def _enum_value(value: object) -> int:
    """PySide6 trả enum Python: lấy ``.value`` thay vì ``int()`` (sẽ TypeError)."""
    raw = getattr(value, "value", 0)
    return int(raw) if isinstance(raw, (int, float)) else 0


def pen(
    color: str | QColor,
    width: float = 1.0,
    *,
    cap: Qt.PenCapStyle = Qt.PenCapStyle.RoundCap,
    join: Qt.PenJoinStyle = Qt.PenJoinStyle.RoundJoin,
    style: Qt.PenStyle = Qt.PenStyle.SolidLine,
    dash: tuple[float, ...] | None = None,
) -> QPen:
    """QPen cache — không cấp phát mới trong paintEvent."""
    key = (
        _color_key(color),
        round(width * 4),
        _enum_value(cap),
        _enum_value(join),
        _enum_value(style),
        dash,
    )
    cached = _PEN_CACHE.get(key)
    if cached is not None:
        return cached
    created = QPen(qcolor(color))
    created.setWidthF(width)
    created.setCapStyle(cap)
    created.setJoinStyle(join)
    created.setStyle(style)
    if dash:
        created.setDashPattern(list(dash))
    _guard(_PEN_CACHE)
    _PEN_CACHE[key] = created
    return created


def solid_brush(color: str | QColor) -> QBrush:
    key = ("solid", _color_key(color))
    cached = _BRUSH_CACHE.get(key)
    if cached is not None:
        return cached
    created = QBrush(qcolor(color))
    _guard(_BRUSH_CACHE)
    _BRUSH_CACHE[key] = created
    return created


def brush(gradient) -> QBrush:
    """QBrush cho gradient đã cache — tránh tạo mới mỗi lần vẽ."""
    key = id(gradient)
    cached = _GRAD_BRUSH_CACHE.get(key)
    if cached is not None:
        return cached
    created = QBrush(gradient)
    _guard(_GRAD_BRUSH_CACHE)
    _GRAD_BRUSH_CACHE[key] = created
    return created


def _gradient_key(kind: str, *numbers: float) -> tuple:
    return (kind, _GENERATION, *(round(n * 2) / 2 for n in numbers))


def linear_gradient(
    rect: QRectF | tuple[float, float, float, float],
    stops: tuple[tuple[float, str], ...],
    *,
    horizontal: bool = False,
    key: str = "lin",
) -> QLinearGradient:
    """Gradient dọc (hoặc ngang) cache theo hình học đã làm tròn 0.5 px."""
    if isinstance(rect, QRectF):
        left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    else:
        left, top, right, bottom = rect
    cache_key = _gradient_key(key, left, top, right, bottom) + (horizontal, stops)
    cached = _GRAD_CACHE.get(cache_key)
    if cached is not None:
        return cached  # type: ignore[return-value]
    if horizontal:
        grad = QLinearGradient(QPointF(left, top), QPointF(right, top))
    else:
        grad = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
    for position, color in stops:
        grad.setColorAt(position, qcolor(color))
    _guard(_GRAD_CACHE)
    _GRAD_CACHE[cache_key] = grad
    return grad


def radial_gradient(
    center: QPointF,
    radius: float,
    stops: tuple[tuple[float, str], ...],
    *,
    key: str = "rad",
) -> QRadialGradient:
    cache_key = _gradient_key(key, center.x(), center.y(), radius) + (stops,)
    cached = _GRAD_CACHE.get(cache_key)
    if cached is not None:
        return cached  # type: ignore[return-value]
    grad = QRadialGradient(center, max(radius, 0.001))
    for position, color in stops:
        grad.setColorAt(position, qcolor(color))
    _guard(_GRAD_CACHE)
    _GRAD_CACHE[cache_key] = grad
    return grad


def glass_brush(rect: QRectF) -> QBrush:
    """Gradient kính dùng chung: sáng đỉnh → trong → xanh nhạt 2/3 → sáng đáy."""
    t = _tokens
    grad = linear_gradient(
        rect,
        (
            (0.0, t["glass_top"]),
            (0.36, t["glass_mid"]),
            (0.74, t["glass_low"]),
            (1.0, t["glass_bottom"]),
        ),
        key="glass",
    )
    return brush(grad)


def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def draw_shadow(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    *,
    strength: float = 1.0,
    spread: int = 9,
    offset_y: float = 3.0,
) -> None:
    """Bóng mềm tông xanh biển (không đen tuyền) — nằm dưới panel.

    Nhiều lớp mỏng, alpha giảm dần theo khoảng cách để có cảm giác blur mà
    không cần `QGraphicsDropShadowEffect` (đắt và làm nhoè chữ con bên trong).
    """
    base = qcolor(_tokens["shadow"])
    depth = max(2, int(spread))
    for step in range(depth, 0, -1):
        alpha = int((40 * strength) / (step * 0.72 + 1.0))
        if alpha <= 1:
            continue
        base.setAlpha(alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        grow = step * 0.85
        grown = rect.adjusted(-grow, -grow * 0.55 + offset_y, grow, grow + offset_y)
        painter.drawRoundedRect(grown, radius + grow * 0.8, radius + grow * 0.8)


def draw_panel(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    *,
    tint: str | QColor | None = None,
    stroke: bool = True,
    gloss: bool = True,
    inner_shadow: bool = True,
) -> None:
    """Panel kính 4 lớp chuẩn Frutiger Aero.

    1. Nền gradient (trắng đục trên → trong ở giữa → xanh nhạt → trắng đáy).
    2. Gloss nửa trên: `QPainterPath` bo góc cao ~48% widget, gradient trắng
       đục → trong suốt, tạo cảm giác mặt kính cong.
    3. Viền kép: 1 px sáng bên trong + 1 px tối mảnh bên ngoài.
    4. Bóng trong ở đáy + vệt sáng đỉnh (rim light).
    """
    t = _tokens
    path = rounded_path(rect, radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glass_brush(rect))
    painter.drawPath(path)

    if tint is not None:
        painter.setBrush(tint if isinstance(tint, QColor) else qcolor(tint))
        painter.drawPath(path)

    if gloss:
        # Theme tối: dải gloss ngắn hơn và nhạt hơn, nếu không card lớn sẽ thành
        # một mảng xám đục thay vì kính tối.
        ratio = 0.48 if is_light() else 0.3
        sheen_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * ratio)
        sheen = linear_gradient(
            QRectF(rect.left(), rect.top(), rect.right(), rect.top() + rect.height() * ratio),
            ((0.0, t["glass_hi"]),
             (0.55, with_alpha("#FFFFFF", 14 if is_light() else 8)
              .name(QColor.NameFormat.HexArgb)),
             (1.0, "#00FFFFFF")),
            key="sheen",
        )
        painter.save()
        painter.setClipPath(path)
        painter.setBrush(brush(sheen))
        painter.drawRoundedRect(sheen_rect, radius, radius)
        painter.restore()

    if inner_shadow:
        # Bóng trong đáy: một dải tối mảnh, chỉ vẽ trong path để không tràn viền.
        shade = linear_gradient(
            QRectF(rect.left(), rect.bottom() - rect.height() * 0.16,
                   rect.right(), rect.bottom()),
            ((0.0, "#00FFFFFF"), (1.0, t["glass_shade"])),
            key="inner-shade",
        )
        painter.save()
        painter.setClipPath(path)
        painter.setBrush(brush(shade))
        painter.drawRect(QRectF(rect.left(), rect.bottom() - rect.height() * 0.16,
                                rect.width(), rect.height() * 0.16))
        painter.restore()

    if not gloss:
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # Vệt sáng đỉnh (vim sáng của cạnh kính vát).
    painter.setPen(pen(t["glass_shine"], 1.2))
    painter.drawLine(
        QPointF(rect.left() + radius * 0.8, rect.top() + 1.2),
        QPointF(rect.right() - radius * 0.8, rect.top() + 1.2),
    )

    if stroke:
        # Viền ngoài tối mờ + viền trong sáng 1 px: cặp viền tạo khối 3D.
        painter.setPen(pen(t["glass_shadow"] if not is_light() else "#33042C46", 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.4, 0.4, -0.4, -0.4), radius, radius)
        painter.setPen(pen(t["glass_edge"], 1.1))
        painter.drawRoundedRect(rect.adjusted(1.1, 1.1, -1.1, -1.1), radius - 1, radius - 1)


def draw_gel(
    painter: QPainter,
    rect: QRectF,
    kind: str = "aqua",
    *,
    radius: float | None = None,
    pressed: bool = False,
    hovered: bool = False,
    opacity: float = 1.0,
    gloss: float = 1.0,
) -> None:
    """Nút/gel bóng: 5 stop màu + dải gloss nửa trên + viền trắng + chân tối."""
    if kind == "glass" and not is_light():
        kind = "glass_dark"
    colors = GEL.get(kind, GEL["aqua"])
    painter.save()
    if opacity < 1.0:
        painter.setOpacity(painter.opacity() * opacity)
    if radius is None:
        radius = rect.height() / 2
    if pressed:
        rect = rect.adjusted(0, 1.6, 0, 0.4)
    elif hovered:
        rect = rect.adjusted(-0.3, -0.7, 0.3, -0.2)

    grad = linear_gradient(rect, tuple(zip(_GEL_STOPS, colors, strict=False)), key=f"gel-{kind}")
    path = rounded_path(rect, radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(brush(grad))
    painter.drawPath(path)

    if gloss > 0:
        gloss_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.5)
        sheen = linear_gradient(
            QRectF(rect.left(), rect.top(), rect.right(), rect.top() + rect.height() * 0.5),
            (
                (0.0, with_alpha("#FFFFFF", int(190 * gloss)).name(QColor.NameFormat.HexArgb)),
                (0.62, with_alpha("#FFFFFF", int(48 * gloss)).name(QColor.NameFormat.HexArgb)),
                (1.0, "#00FFFFFF"),
            ),
            key="gel-sheen",
        )
        painter.save()
        painter.setClipPath(path)
        painter.setBrush(brush(sheen))
        painter.drawRoundedRect(gloss_rect, radius * 0.9, radius * 0.9)
        painter.restore()

    # Viền trắng mảnh ôm sát + đường sáng đỉnh.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(pen(with_alpha("#FFFFFF", 205), 1.1))
    painter.drawPath(path)
    painter.setPen(pen(with_alpha("#FFFFFF", 235), 1.0))
    painter.drawLine(
        QPointF(rect.left() + radius * 0.75, rect.top() + 1.3),
        QPointF(rect.right() - radius * 0.75, rect.top() + 1.3),
    )
    # Chân gel: 1 px tối để nút "nặng" xuống như nhựa trong. Bỏ với họ kính:
    # trên nền trắng, đường này thành một vệt xám lơ lửng dưới chữ.
    if not kind.startswith("glass"):
        painter.setPen(pen(with_alpha("#00202F", 90), 1.0))
        painter.drawLine(
            QPointF(rect.left() + radius * 0.8, rect.bottom() - 1.2),
            QPointF(rect.right() - radius * 0.8, rect.bottom() - 1.2),
        )
    painter.restore()


def draw_orb(painter: QPainter, rect: QRectF, *, shield: bool = False,
             kind: str = "aqua") -> None:
    """Ô icon bóng (badge) như `.window__icon` của web — nền gel + gloss + viền."""
    draw_gel(painter, rect, kind, radius=rect.width() * 0.3, gloss=1.0)
    painter.save()
    painter.setPen(pen(with_alpha("#FFFFFF", 120), 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(
        rect.adjusted(1.6, 1.6, -1.6, -1.6), rect.width() * 0.26, rect.width() * 0.26
    )
    painter.restore()


def draw_brand_orb(painter: QPainter, rect: QRectF) -> None:
    """Quả cầu brand: radial xanh dương + gloss elip như `.brand__orb`."""
    center = QPointF(rect.left() + rect.width() * 0.36, rect.top() + rect.height() * 0.28)
    grad = radial_gradient(
        center,
        rect.width() * 0.98,
        (
            (0.0, "#F2FFFF"),
            (0.26, "#B6EDFF"),
            (0.52, "#3FB6EE"),
            (0.78, "#0B79BE"),
            (1.0, "#033C63"),
        ),
        key="brand-orb",
    )
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(brush(grad))
    path = rounded_path(rect, rect.width() * 0.32)
    painter.drawPath(path)

    gloss = QRectF(
        rect.left() + rect.width() * 0.12,
        rect.top() + rect.height() * 0.06,
        rect.width() * 0.62,
        rect.height() * 0.34,
    )
    gloss_grad = linear_gradient(
        gloss, ((0.0, with_alpha("#FFFFFF", 245).name(QColor.NameFormat.HexArgb)),
                (1.0, "#00FFFFFF")),
        key="orb-gloss",
    )
    painter.setBrush(brush(gloss_grad))
    painter.drawEllipse(gloss)

    # Vành sáng quanh orb + bóng dưới tạo chiều sâu.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(pen(with_alpha("#FFFFFF", 220), 1.3))
    painter.drawPath(path)
    painter.setPen(pen(with_alpha("#02283F", 70), 1.2))
    painter.drawLine(
        QPointF(rect.left() + rect.width() * 0.3, rect.bottom() - 1.4),
        QPointF(rect.right() - rect.width() * 0.3, rect.bottom() - 1.4),
    )


def soft_glow(
    painter: QPainter,
    center: QPointF,
    radius: float,
    color: str | QColor,
    *,
    strength: float = 1.0,
) -> None:
    """Quầng sáng radial mềm (lens flare / hover glow / halo)."""
    base = qcolor(color)
    peak = QColor(base)
    peak.setAlpha(min(255, int(base.alpha() * strength)))
    grad = QRadialGradient(center, max(radius, 0.001))
    grad.setColorAt(0.0, peak)
    mid = QColor(peak)
    mid.setAlpha(int(peak.alpha() * 0.35))
    grad.setColorAt(0.45, mid)
    end = QColor(peak)
    end.setAlpha(0)
    grad.setColorAt(1.0, end)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawEllipse(center, radius, radius)


def draw_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    font_: QFont,
    color: str | QColor,
    *,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    shadow: bool = False,
    shadow_color: str | QColor = "#FFFFFF",
    shadow_alpha: int = 170,
    shadow_offset: float = 1.0,
    elide: bool = False,
) -> None:
    """Vẽ chữ, tuỳ chọn quầng sáng lệch 1 px phía dưới (chữ Aero trên kính).

    Chữ trắng mờ vẽ trước, chữ chính vẽ sau — đúng thủ pháp "emboss nhẹ" của
    Vista/7, giúp chữ mực nổi khỏi nền kính màu.
    """
    painter.setFont(font_)
    if elide:
        metrics = QFontMetricsF(font_)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
    if shadow:
        painter.setPen(pen(with_alpha(shadow_color, shadow_alpha), 1))
        painter.drawText(
            rect.translated(0.0, shadow_offset), int(align), text
        )
    painter.setPen(pen(color, 1))
    painter.drawText(rect, int(align), text)


def draw_focus_ring(painter: QPainter, rect: QRectF, radius: float) -> None:
    """Vòng focus cyan phát sáng (dùng cho điều hướng bàn phím)."""
    halo = with_alpha(_tokens["focus"], 90)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(pen(halo, 3.5))
    painter.drawRoundedRect(rect.adjusted(1.2, 1.2, -1.2, -1.2), radius, radius)
    painter.setPen(pen(_tokens["focus"], 1.6))
    painter.drawRoundedRect(rect.adjusted(2.2, 2.2, -2.2, -2.2), radius - 1, radius - 1)


def band_stops(values: list[float]) -> list[tuple[float, float]]:
    """Tiện ích: chia dải 0..1 thành các mốc, trả [(vị trí, tỉ lệ)].

    Dùng cho đèn báo nhiều vạch hoặc nền caro; giữ ở đây để widget khỏi lặp code.
    """
    values = sorted(max(0.0, min(1.0, v)) for v in values)
    result = []
    for value in values:
        index = bisect_right(values, value)
        result.append((value, index / max(1, len(values))))
    return result


__all__ = [
    "DARK",
    "GEL",
    "GEL_TEXT",
    "LIGHT",
    "SIZE_BODY",
    "SIZE_CAPTION",
    "SIZE_CARD_TITLE",
    "SIZE_EYEBROW",
    "SIZE_HERO",
    "SIZE_NUMBER",
    "SIZE_SMALL",
    "SIZE_TITLE",
    "apply_check_style",
    "apply_fonts",
    "apply_input_palette",
    "apply_input_style",
    "apply_popup_style",
    "apply_scroll_style",
    "apply_table_style",
    "apply_tabs_style",
    "apply_text_edit_style",
    "apply_theme",
    "band_stops",
    "bold",
    "brush",
    "build_palette",
    "caps_font",
    "current_tokens",
    "draw_brand_orb",
    "draw_focus_ring",
    "draw_gel",
    "draw_orb",
    "draw_panel",
    "draw_shadow",
    "draw_text",
    "font",
    "generation",
    "glass_brush",
    "is_light",
    "label_font",
    "linear_gradient",
    "medium",
    "pen",
    "qcolor",
    "radial_gradient",
    "rounded_path",
    "semibold",
    "soft_glow",
    "solid_brush",
    "theme_name",
    "theme_tokens",
    "with_alpha",
]
