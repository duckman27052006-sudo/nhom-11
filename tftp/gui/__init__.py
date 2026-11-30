"""GUI TFTP (PySide6) — giao diện Frutiger Aero.

Module:
    ``theme``         token màu + bộ vẽ kính/gel + typography
    ``scene``         phông nền trời/nắng/aurora/đồi cỏ (cache QPixmap, hậu kỳ Pillow)
    ``widgets``       control Aero tự vẽ (nút, ô nhập, thanh tiến trình, slider…)
    ``components``    mảnh ghép đặc thù app (card header, bảng file, toast…)
    ``window_frame``  cửa sổ không viền + blur-behind DWM
    ``main_window``   thanh tiêu đề, 4 trang, thanh trạng thái
    ``gallery``       phòng trưng bày widget để kiểm thử trực quan
"""

from __future__ import annotations

__all__ = [
    "components",
    "gallery",
    "logging_bridge",
    "main_window",
    "motion",
    "scene",
    "theme",
    "web_gateway",
    "widgets",
    "window_frame",
]
