"""Phông nền **Frutiger Aero** cho GUI — bầu trời, nắng loé, aurora, đồi cỏ.

Web dựng cảnh bằng CSS (``.scene``/``.sun``/``.aurora``/``.hills`` trong
``portal.css``); desktop vẽ lại bằng `QPainter` vì không có DOM/CSS. Cảnh được
dựng **một lần** vào `QPixmap` (cache theo kích thước/theme/DPR), cửa sổ chỉ
blit lại khi vẽ — đổi theme hay kéo cửa sổ mới phải dựng lại.

Thủ pháp tạo chiều sâu
----------------------
Lớp "khí quyển" (nắng, quầng lens flare, aurora, mây, bong bóng) được vẽ vào
một `QPixmap` riêng rồi **làm mờ bằng Pillow** (`ImageFilter.GaussianBlur`) và
dán đè lên trời — tạo hiệu ứng depth-of-field đúng chất Vista/7 mà `QPainter`
thuần không làm được. Không có Pillow thì vẫn chạy: các lớp dùng gradient mềm
sẵn nên chỉ mất chút nhuyễn.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
)

from . import theme

try:  # Pillow là tuỳ chọn: chỉ dùng để hậu kỳ cảnh nền.
    from PIL import Image, ImageEnhance, ImageFilter
except ImportError:  # pragma: no cover - môi trường không cài Pillow
    Image = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]

_CACHE: dict[tuple, QPixmap] = {}
_ATMOSPHERE_CACHE: dict[tuple, QPixmap] = {}
_CACHE_LIMIT = 8
_ATMOSPHERE_LIMIT = 6
# Lớp khí quyển được vẽ ở nửa độ phân giải rồi phóng lên: nội dung vốn mờ nên
# mắt không thấy khác biệt, còn thời gian dựng cảnh giảm khoảng 4 lần.
_ATMOSPHERE_SCALE = 0.5


# --------------------------------------------------------------- atmosphere ---
def _paint_sun(painter: QPainter, w: float, h: float, dark: bool) -> None:
    """Mặt trời (ngày) / mặt trăng (đêm) + lens flare nhiều lớp."""
    t = theme.current_tokens()
    core = theme.qcolor(t["sun"])
    cx, cy = w * 0.84, h * 0.02
    radius = max(w, h) * (0.34 if dark else 0.52)

    halo = QRadialGradient(QPointF(cx, cy), radius)
    peak = QColor(core)
    peak.setAlpha(70 if dark else 165)
    halo.setColorAt(0.0, peak)
    mid = QColor(core)
    mid.setAlpha(46 if dark else 92)
    halo.setColorAt(0.22, mid)
    edge = QColor(core)
    edge.setAlpha(0)
    halo.setColorAt(0.7, edge)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(cx, cy), radius, radius)

    if dark:
        # Trăng: đĩa sáng mờ, không có lens flare.
        disc = QRadialGradient(QPointF(cx, cy), w * 0.035)
        disc.setColorAt(0.0, theme.with_alpha("#FFFFFF", 210))
        disc.setColorAt(0.72, theme.with_alpha("#DCEEFF", 150))
        disc.setColorAt(1.0, theme.with_alpha("#DCEEFF", 0))
        painter.setBrush(disc)
        painter.drawEllipse(QPointF(cx, cy), w * 0.035, w * 0.035)
        return

    # Lens flare: một trục chéo qua tâm sáng, các ghost tròn alpha giảm dần.
    axis = QPointF(-0.72, 0.68)
    for distance, size, alpha, hue in (
        (
            (0.16, 0.030, 46, "#FFFFFF"),
            (0.30, 0.014, 58, "#B7F4FF"),
            (0.42, 0.045, 30, "#8EE6FF"),
            (0.58, 0.020, 44, "#D6FBFF"),
            (0.72, 0.062, 18, "#9CE7C6"),
        )
    ):
        gx = cx + axis.x() * w * distance
        gy = cy + axis.y() * h * distance
        size_px = w * size
        grad = QRadialGradient(QPointF(gx, gy), size_px)
        color = theme.qcolor(hue)
        color.setAlpha(alpha)
        grad.setColorAt(0.0, color)
        border = QColor(color)
        border.setAlpha(alpha * 2)
        grad.setColorAt(0.86, border)
        transparent = QColor(color)
        transparent.setAlpha(0)
        grad.setColorAt(1.0, transparent)
        painter.setBrush(grad)
        painter.drawEllipse(QPointF(gx, gy), size_px, size_px)

    # Vệt sáng ngang (anamorphic streak) rất mảnh, đặc trưng thấu kính Aero.
    streak = QLinearGradient(QPointF(cx - w * 0.36, cy), QPointF(cx + w * 0.2, cy))
    streak.setColorAt(0.0, theme.with_alpha("#FFFFFF", 0))
    streak.setColorAt(0.55, theme.with_alpha("#FFFFFF", 42))
    streak.setColorAt(1.0, theme.with_alpha("#FFFFFF", 0))
    painter.setBrush(streak)
    painter.drawRect(QRectF(cx - w * 0.36, cy - h * 0.004, w * 0.56, h * 0.008))


def _soft_blob(
    painter: QPainter,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    color: str | QColor,
    strength: float = 1.0,
) -> None:
    """Elip mờ: gradient tròn bị scale thành elip (giả lập filter blur của CSS)."""
    base = theme.qcolor(color)
    base.setAlphaF(min(1.0, base.alphaF() * strength))
    clear = QColor(base)
    clear.setAlpha(0)
    painter.save()
    painter.translate(cx, cy)
    painter.scale(max(rx, 1.0), max(ry, 1.0))
    grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
    grad.setColorAt(0.0, base)
    mid = QColor(base)
    mid.setAlpha(int(base.alpha() * 0.5))
    grad.setColorAt(0.5, mid)
    grad.setColorAt(1.0, clear)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
    painter.restore()


def _paint_aurora(painter: QPainter, w: float, h: float) -> None:
    """Dải cực quang mềm phía trên: xanh lá → cyan → xanh dương."""
    t = theme.current_tokens()
    _soft_blob(painter, w * 0.14, h * 0.04, w * 0.46, h * 0.30, t["aurora_a"])
    _soft_blob(painter, w * 0.72, h * 0.10, w * 0.42, h * 0.26, t["aurora_b"])
    _soft_blob(painter, w * 0.5, h * 0.46, w * 0.36, h * 0.28, t["aurora_c"], 0.72)

    # Dải sóng mảnh như màn sáng (chỉ ở theme sáng).
    if theme.is_light():
        for index, (y_pos, amplitude, alpha) in enumerate(
            ((0.16, 0.026, 26), (0.24, 0.018, 20), (0.33, 0.012, 14))
        ):
            path = QPainterPath()
            path.moveTo(-w * 0.05, h * y_pos)
            path.cubicTo(
                w * 0.3, h * (y_pos - amplitude),
                w * 0.55, h * (y_pos + amplitude * 1.4),
                w * 1.05, h * (y_pos - amplitude * 0.4),
            )
            pen = theme.pen(theme.with_alpha("#FFFFFF", alpha), 1.4 + index)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)


def _paint_bubbles(painter: QPainter, w: float, h: float) -> None:
    """Bong bóng nước: quầng sáng rìa + đốm highlight — motif Aero kinh điển."""
    bubble = theme.current_tokens()["bubble"]
    specs = (
        (0.08, 0.30, 0.045, 1.00),
        (0.20, 0.62, 0.020, 0.70),
        (0.33, 0.18, 0.013, 0.55),
        (0.46, 0.72, 0.030, 0.62),
        (0.58, 0.44, 0.010, 0.45),
        (0.67, 0.20, 0.022, 0.72),
        (0.78, 0.58, 0.016, 0.55),
        (0.90, 0.34, 0.034, 0.80),
        (0.95, 0.68, 0.012, 0.50),
        (0.52, 0.10, 0.008, 0.40),
    )
    base = theme.qcolor(bubble)
    for cx, cy, radius, strength in specs:
        rx = w * radius
        center = QPointF(w * cx, h * cy)
        outer = theme.with_alpha(base, int(base.alpha() * 0.30 * strength))
        inner = theme.with_alpha("#FFFFFF", int(18 * strength))
        grad = QRadialGradient(center, rx)
        grad.setColorAt(0.0, inner)
        grad.setColorAt(0.72, theme.with_alpha("#FFFFFF", 0))
        grad.setColorAt(0.9, outer)
        grad.setColorAt(1.0, theme.with_alpha("#FFFFFF", 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawEllipse(center, rx, rx)
        # Đốm highlight lệch trên trái như ánh sáng mặt trời.
        highlight = QRectF(
            center.x() - rx * 0.5, center.y() - rx * 0.62, rx * 0.55, rx * 0.34
        )
        painter.setBrush(theme.solid_brush(theme.with_alpha("#FFFFFF", int(120 * strength))))
        painter.drawEllipse(highlight)


def _paint_clouds(painter: QPainter, w: float, h: float) -> None:
    """Vài dải mây mỏng gần chân trời (rất nhạt, chỉ để phá mảng gradient)."""
    if not theme.is_light():
        return
    for cx, cy, rx, ry, alpha in (
        (0.22, 0.46, 0.24, 0.045, 40),
        (0.62, 0.5, 0.30, 0.035, 32),
    ):
        _soft_blob(painter, w * cx, h * cy, w * rx, h * ry,
                   theme.with_alpha("#FFFFFF", alpha), 1.0)


def _atmosphere(w: float, h: float, dpr: float) -> QPixmap:
    """Lớp khí quyển đã vẽ + làm mờ, cache theo kích thước (làm tròn) và theme."""
    width = max(2, int(w * _ATMOSPHERE_SCALE))
    height = max(2, int(h * _ATMOSPHERE_SCALE))
    key = (width, height, round(dpr, 2), theme.generation())
    cached = _ATMOSPHERE_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_ATMOSPHERE_CACHE) >= _ATMOSPHERE_LIMIT:
        _ATMOSPHERE_CACHE.clear()

    scale = _ATMOSPHERE_SCALE * dpr
    pixmap = QPixmap(max(2, int(w * scale)), max(2, int(h * scale)))
    pixmap.fill(Qt.GlobalColor.transparent)
    # QPixmap có devicePixelRatio tự nhân hệ trục khi vẽ, nên vẽ theo toạ độ
    # logic (không scale tay — scale thêm sẽ thành ×dpr² và cắt mất cảnh).
    pixmap.setDevicePixelRatio(scale)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    dark = not theme.is_light()
    _paint_aurora(painter, w, h)
    _paint_clouds(painter, w, h)
    _paint_bubbles(painter, w, h)
    _paint_sun(painter, w, h, dark)
    painter.end()

    blurred = _blur(pixmap, max(1.6, w * 0.0075) * dpr * _ATMOSPHERE_SCALE)
    blurred.setDevicePixelRatio(scale)
    _ATMOSPHERE_CACHE[key] = blurred
    return blurred


def _blur(pixmap: QPixmap, radius: float) -> QPixmap:
    """Gaussian blur bằng Pillow; trả nguyên bản nếu không có Pillow."""
    if Image is None or radius <= 0:
        return pixmap
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = image.width(), image.height()
    if width <= 1 or height <= 1:
        return pixmap
    # bytesPerLine == width * 4 với RGBA8888 nên đọc thẳng bộ đệm là an toàn.
    buffer = bytes(image.bits())
    expected = width * height * 4
    if len(buffer) < expected:
        return pixmap
    pil = Image.frombytes("RGBA", (width, height), buffer[:expected])
    pil = pil.filter(ImageFilter.GaussianBlur(radius))
    enhanced = ImageEnhance.Color(pil).enhance(1.07)
    data = enhanced.tobytes()
    source = QImage(data, width, height, QImage.Format.Format_RGBA8888).copy()
    blurred = QPixmap.fromImage(source)
    blurred.setDevicePixelRatio(pixmap.devicePixelRatio())
    return blurred


# -------------------------------------------------------------------- hills ---
def _hill_path(w: float, h: float, *, front: bool) -> QPainterPath:
    path = QPainterPath()
    if front:
        path.moveTo(0.0, h * 0.95)
        path.cubicTo(w * 0.18, h * 0.9, w * 0.36, h * 0.932, w * 0.53, h * 0.905)
        path.cubicTo(w * 0.72, h * 0.878, w * 0.84, h * 0.946, w, h * 0.898)
    else:
        path.moveTo(0.0, h * 0.9)
        path.cubicTo(w * 0.2, h * 0.845, w * 0.32, h * 0.895, w * 0.48, h * 0.862)
        path.cubicTo(w * 0.64, h * 0.83, w * 0.74, h * 0.892, w, h * 0.845)
    path.lineTo(w, h)
    path.lineTo(0.0, h)
    path.closeSubpath()
    return path


def _paint_hills(painter: QPainter, w: float, h: float) -> None:
    """Hai lớp đồi cỏ ở đáy khung, viền sáng như nắng chiếu."""
    t = theme.current_tokens()

    back = _hill_path(w, h, front=False)
    back_grad = QLinearGradient(QPointF(0.0, h * 0.8), QPointF(0.0, h))
    back_grad.setColorAt(0.0, theme.qcolor(t["hill_light"]))
    back_grad.setColorAt(0.05, theme.qcolor(t["hill_back"]))
    back_grad.setColorAt(0.6, theme.qcolor(t["hill_back"]))
    back_grad.setColorAt(1.0, theme.with_alpha(t["hill_back"], 225))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(back_grad)
    painter.drawPath(back)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(theme.pen(theme.with_alpha(t["hill_light"], 165), 1.8))
    painter.drawPath(back)

    front = _hill_path(w, h, front=True)
    front_grad = QLinearGradient(QPointF(0.0, h * 0.86), QPointF(0.0, h))
    front_grad.setColorAt(0.0, theme.qcolor(t["hill_light"]))
    front_grad.setColorAt(0.05, theme.qcolor(t["hill_front"]))
    front_grad.setColorAt(0.55, theme.qcolor(t["hill_front"]))
    front_grad.setColorAt(1.0, theme.with_alpha(t["hill_back"], 240))
    painter.setBrush(front_grad)
    painter.drawPath(front)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(theme.pen(theme.with_alpha(t["hill_light"], 200), 1.7))
    painter.drawPath(front)

    # Cỏ sáng: vài vệt nắng mảnh trên triền đồi gần để khối đồi không phẳng.
    painter.setPen(theme.pen(theme.with_alpha("#FFFFFF", 24), 1.2))
    for offset in (0.05, 0.16, 0.3, 0.44):
        y = h * (0.968 + offset * 0.04)
        painter.drawLine(QPointF(w * offset, y), QPointF(w * (offset + 0.16), y - h * 0.004))


# -------------------------------------------------------------------- scene ---
def _paint(painter: QPainter, rect: QRectF, dpr: float) -> None:
    t = theme.current_tokens()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    w, h = rect.width(), rect.height()

    sky = QLinearGradient(QPointF(0.0, 0.0), QPointF(0.0, h))
    sky.setColorAt(0.0, theme.qcolor(t["sky_a"]))
    sky.setColorAt(0.16, theme.qcolor(t["sky_b"]))
    sky.setColorAt(0.38, theme.qcolor(t["sky_c"]))
    sky.setColorAt(0.64, theme.qcolor(t["sky_d"]))
    sky.setColorAt(1.0, theme.qcolor(t["sky_e"]))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(sky)
    painter.drawRect(rect)

    # Lớp khí quyển: bán kính blur theo bề rộng để 4K vẫn mềm như 1080p.
    atmosphere = _atmosphere(w, h, dpr)
    painter.drawPixmap(0, 0, atmosphere)

    _paint_hills(painter, w, h)

    # Ánh sáng tràn từ góc trên phải (screen blend nhẹ) + vignette đáy.
    bloom = QRadialGradient(QPointF(w * 0.88, -h * 0.08), w * 0.55)
    bloom.setColorAt(0.0, theme.with_alpha("#FFFFFF", 60 if theme.is_light() else 26))
    bloom.setColorAt(0.45, theme.with_alpha("#FFFFFF", 0))
    painter.setBrush(bloom)
    painter.drawRect(rect)

    vignette = QLinearGradient(QPointF(0.0, h * 0.72), QPointF(0.0, h))
    vignette.setColorAt(0.0, theme.with_alpha(t["shadow"], 0))
    vignette.setColorAt(1.0, theme.with_alpha(t["shadow"], 46 if theme.is_light() else 90))
    painter.setBrush(vignette)
    painter.drawRect(QRectF(0.0, h * 0.72, w, h * 0.28))


def _build(width: int, height: int, dark: bool, dpr: float) -> QPixmap:
    del dark  # token đã phản ánh theme; tham số chỉ để khoá cache
    pixmap = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    # Không scale tay: QPainter đã nhân devicePixelRatio của pixmap.
    painter = QPainter(pixmap)
    _paint(painter, QRectF(0.0, 0.0, float(width), float(height)), dpr)
    painter.end()
    return pixmap


def paint_scene(
    painter: QPainter,
    rect: QRectF,
    dpr: float = 1.0,
    *,
    opacity: float = 1.0,
    precise: bool = True,
) -> None:
    """Vẽ cảnh nền đã cache vào ``rect`` (thường là toàn cửa sổ).

    ``opacity`` < 1 cho phép lớp kính của cửa sổ (acrylic/blur-behind) hiện
    xuyên qua — đây là phần "kính mờ nền xuyên thấu" của Frutiger Aero.

    ``precise=False`` (đang kéo giãn cửa sổ) cho phép phóng cảnh cache cũ gần
    nhất: cảnh vốn mềm nên gần như không thấy khác, còn mỗi frame resize không
    phải dựng lại (32–70 ms) — hết giật. Khi thả chuột, cửa sổ gọi lại với
    ``precise=True`` để dựng đúng kích thước.
    """
    width = max(1, int(rect.width()))
    height = max(1, int(rect.height()))
    dark = not theme.is_light()
    key = (width, height, dark, round(dpr, 2), theme.generation())
    pixmap = _CACHE.get(key)
    if pixmap is None and not precise:
        pixmap = _nearest(dark, dpr, width, height)
    if pixmap is None:
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.clear()
        pixmap = _build(width, height, dark, dpr)
        _CACHE[key] = pixmap

    painter.save()
    if opacity < 1.0:
        painter.setOpacity(opacity)
    logical = pixmap.deviceIndependentSize()
    if logical.width() > 0 and logical.height() > 0 and (
        abs(logical.width() - width) > 0.5 or abs(logical.height() - height) > 0.5
    ):
        # Vẽ bản cache gần nhất phóng to vừa khung (chỉ ở chế độ đang resize).
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.scale(width / logical.width(), height / logical.height())
    painter.drawPixmap(0, 0, pixmap)
    painter.restore()


def _nearest(dark: bool, dpr: float, width: int, height: int) -> QPixmap | None:
    """Cảnh cache gần nhất cùng theme/DPR, dùng tạm trong lúc kéo giãn."""
    target_dpr = round(dpr, 2)
    best: tuple[float, QPixmap] | None = None
    for key, pixmap in _CACHE.items():
        cached_w, cached_h, cached_dark, cached_dpr, _gen = key
        if cached_dark != dark or cached_dpr != target_dpr:
            continue
        ratio_w = width / max(1, cached_w)
        ratio_h = height / max(1, cached_h)
        if not (0.7 <= ratio_w <= 1.42 and 0.7 <= ratio_h <= 1.42):
            continue
        distance = abs(ratio_w - 1.0) + abs(ratio_h - 1.0)
        if best is None or distance < best[0]:
            best = (distance, pixmap)
    return best[1] if best is not None else None


def clear_cache() -> None:
    """Xoá cache (dùng sau khi đổi theme để cảnh được dựng lại)."""
    _CACHE.clear()
    _ATMOSPHERE_CACHE.clear()


__all__ = ["clear_cache", "paint_scene"]
