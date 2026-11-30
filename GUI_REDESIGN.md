# GUI Redesign — TFTP Console (Frutiger Aero)

> Đặc tả lớp trình bày của GUI desktop. **Chỉ đổi `tftp/gui/` + ảnh trong `docs/`**;
> logic TFTP (`tftp_client/server/packet/errors`), worker/thread, signal/slot,
> `web_gateway` và giao diện web giữ nguyên. Không thêm dependency bắt buộc:
> `PySide6` là extras `[gui]` như cũ, `Pillow` chỉ dùng **nếu có** để hậu kỳ cảnh
> nền (thiếu vẫn chạy).

| Theme sáng | Theme tối |
|---|---|
| ![Tổng quan, theme sáng](docs/gui-overview-light.png) | ![Tổng quan, theme tối](docs/gui-overview-dark.png) |

## 1. Ngôn ngữ thị giác: Frutiger Aero

Kỷ nguyên Windows Vista/7 + iOS đời đầu: kính mờ trong suốt, gel bóng như giọt
nước, ánh sáng tự nhiên (nắng loé, lens flare, bong bóng), đồi cỏ xanh, chữ mực
xanh đậm có quầng sáng nhẹ.

**4 lớp chuẩn cho mọi bề mặt** (`theme.draw_panel` / `theme.draw_gel`):

1. **Nền gradient** dọc: sáng ở trên → trong ở giữa → xanh nhạt 2/3 → sáng lại ở đáy.
2. **Gloss nửa trên**: `QPainterPath` bo góc chiếm ~48–50 % chiều cao (theme tối
   ~30 % để card lớn không thành mảng xám), tô gradient trắng đục → trong suốt
   (cảm giác mặt kính cong).
3. **Viền kép**: 1 px tối mờ bên ngoài + 1 px trắng sáng bên trong; thêm vệt sáng
   1 px ở đỉnh và bóng trong ở đáy.
4. **Bóng đổ / quầng sáng**: bóng mềm tông xanh biển (không đen tuyền) cho panel
   nổi; quầng cyan `#00D2FF` tăng dần khi hover nút.

**Bảng màu (token trong `theme.py`)**

| Nhóm | Sáng | Tối |
|---|---|---|
| Chữ | `#07293D` · phụ `#2A5A72` · mờ `#4A7C90` | `#EAF9FF` · `#A6C8D9` · `#87AFC2` |
| Accent | `#0A6EA8` (hover `#1E97D6`) | `#1F93C6` (hover `#33B2E4`) |
| Thành công / cảnh báo / lỗi | `#1C9A4F` · `#A06A00` · `#BE2B21` | `#4BD983` · `#FFC868` · `#FF8577` |
| Nền trời (5 stop) | `#075A9C → #0F7BC2 → #2FA4E2 → #6FC6EF → #C9EEFB` | `#010A12 → #03141F → #052437 → #083B57 → #0D5372` |
| Kính (ARGB) | trắng 87 % → 66 % → xanh 51 % → trắng 75 % | trắng 28 % → 14 % → xanh 13 % → trắng 20 % |
| Đồi cỏ | `#4CA55F` / `#2C7545`, viền nắng `#D8F7B2` | `#0D3A29` / `#08291F`, viền `#2E8150` |

**Gel** (`theme.GEL`, 5 stop): `aqua`, `sky`, `green`, `lime`, `gold`, `danger`,
`glass` (+ `glass_dark` cho theme tối). Mỗi họ có màu chữ tương phản trong
`GEL_TEXT`, truy cập qua `theme.gel_text()`.

**Typography** — Segoe UI (fallback Frutiger/Helvetica Neue/Inter/Arial), mono
Cascadia/Consolas:

| Vai trò | Cỡ | Ghi chú |
|---|---|---|
| Hero | 23 pt bold | tiêu đề trạng thái server, có bóng trắng 1 px |
| Tiêu đề cửa sổ | 13 pt bold + eyebrow 7 pt caps | thanh tiêu đề tự vẽ |
| Tiêu đề card | 12,5 pt bold | + hint 9,5 pt |
| Body / nhãn phụ | 10,5 / 9,5 pt | |
| Eyebrow / badge | 7,5 pt caps, giãn 14 % | |
| Số liệu | 21 pt bold mono | ô số liệu, log 9 pt mono |

**Icon**: **skeuomorphic** — badge gel bóng 38 px + glyph trắng khắc nổi (bóng
tối 1 px phía dưới, gradient trắng→xanh ở nét). Không dùng icon nét mảnh/flat;
toàn bộ do `widgets.glyph_path()` vẽ nên không cần QtAwesome hay file ảnh.

## 2. Cấu trúc file

| File | Vai trò |
|---|---|
| `theme.py` | Token màu 2 theme, thang typography, `QPalette`, QSS cục bộ (bảng/tab/scrollbar/popup), bộ vẽ kính–gel–orb–bóng–chữ, **cache pen/brush/font/gradient** |
| `scene.py` | Cảnh nền (trời, nắng + lens flare, aurora, mây, bong bóng, đồi cỏ) vẽ vào `QPixmap` cache; hậu kỳ **Gaussian blur + tăng màu bằng Pillow**; fast-path khi kéo giãn |
| `widgets.py` | Control Aero tái sử dụng: `AeroSurface`, `AeroGlassCard`, `AeroGlossyButton`, `AeroIcon`, `AeroIconButton`, `AeroWindowButton`, `AeroStatusPill`, `AeroBadge`, `AeroProgressBar`, `AeroLineEdit`, `AeroComboBox`, `NumberField`, `AeroCheckBox`, `AeroSlider`, `AeroDropZone`, `BrandOrb`, `AeroSeparator` |
| `components.py` | Mảnh ghép đặc thù app dựng trên `widgets`: `CardHeader`, `StatTile`, `ActionTile`, `ActivityFeed`, `Field`, `FilePicker`, `EmptyState`, `ErrorBanner`, `DataTable`+`TableHeader`, `Toast`, `ElidedLabel`, `make_button`, `restyle_tree` |
| `window_frame.py` | Cửa sổ **không viền**: khung kính bo góc + bóng, blur-behind DWM theo region, dark-mode/viền/góc bo DWM, hit-test mép, `startSystemMove/Resize` |
| `main_window.py` | `TopBar` (thanh tiêu đề), `StatusBar`, `MainWindow` với 4 trang; toàn bộ logic cũ giữ nguyên |
| `gallery.py` | `python -m tftp.gui.gallery` — phòng trưng bày mọi control để soát giao diện |
| `motion.py` | Drift trang, counter, pulse, ticker (không đổi) |
| `web_gateway.py`, `logging_bridge.py` | Không đổi |

## 3. Bố cục

**Chrome**

- **Thanh tiêu đề** cao 64 px, kính sáng bo góc trên theo khung cửa sổ: brand orb
  (quả cầu gel + giọt nước), tên + eyebrow, **nav pill** trong rãnh kính, pill
  trạng thái server (chấm nhịp thở), nút đổi theme (mặt trời/mặt trăng), cụm nút
  thu nhỏ – phóng to – đóng (close đỏ khi hover). Kéo thanh tiêu đề =
  `startSystemMove` (giữ Aero Snap); nháy đúp = phóng to/khôi phục.
- **Thanh trạng thái** cao 34 px: thông báo một dòng (elide, tooltip đầy đủ) +
  gợi ý phím tắt.
- **Trang** cuộn được, nền trong suốt để cảnh Aero hiện qua khe giữa các card;
  scrollbar tự vẽ kiểu Aero (không còn thanh xám của Fusion).

**Trang**

1. **Tổng quan** — hero (medallion trạng thái + tiêu đề lớn + uptime + endpoint +
   CTA Khởi động/Dừng + liên kết phụ) · hàng 4 `StatTile` (file, dung lượng, phiên,
   blksize) · `ActivityFeed` 6 dòng cạnh card lối tắt (2 `ActionTile` + link).
2. **Truyền file** — card *Phiên truyền* (đích đến dùng chung + hàng đợi + huỷ/xoá
   hàng đợi) · hai card Tải về/Gửi lên (form, hàng tuỳ chọn mode/blksize/timeout/
   retries, CTA bám đáy, banner lỗi, thanh tiến trình, trạng thái) · card *File trên
   server*.
3. **Máy chủ** — card *Cổng web* (segmented Tắt/LAN/Tailscale, URL chỉ đọc + sao
   chép, dòng trạng thái) · card *Cấu hình máy chủ* (lắng nghe, họ địa chỉ, thư mục
   gốc, 4 giới hạn, 5 tuỳ chọn) · card *Thư mục gốc* (bảng + empty state).
4. **Nhật ký** — thanh công cụ (bộ lọc mức, tự cuộn, Wireshark, lưu/xoá) · tab
   *Luồng gói TFTP* (bảng + empty state) / *Nhật ký ứng dụng* (ô mono nền kính tối).

## 4. Tương tác & chuyển động

- **Nút gel**: hover 150 ms `OutCubic` (quầng cyan + sáng viền), nhấn: lún 1 px +
  scale **0.98** quanh tâm; disabled là bề mặt kính xám (không phải gel mờ).
- **Thanh tiến trình**: rãnh kính lõm, khối gel **xanh lá Windows 7**, vạch chia
  10 %, dải shimmer chạy liên tục bằng `QPropertyAnimation` (1,7 s, vòng lặp);
  không rõ tổng → chế độ marquee. Ẩn widget thì dừng animation (không đốt CPU).
- **Slider**: rãnh kính + phần đã trượt là gel aqua + núm giọt nước có gloss và
  quầng sáng khi hover/kéo.
- **Ô nhập / combo**: nền kính lõm, focus vẽ focus ring cyan phát sáng; ô lỗi
  viền đỏ; combo có nút mũi tên gel nhỏ bên phải, popup kính bo góc.
- **Panel/card**: hover (với `ActionTile`) nhấc nhẹ bằng bóng + quầng sáng.
- Chuyển trang drift 500 ms `OutCubic`; mở app fade 260 ms (giữ từ `motion.py`).

## 5. Cửa sổ không viền + DWM (`window_frame.py`)

- `FramelessWindowHint`, nền trong suốt từng điểm ảnh; tự vẽ khung bo 16 px + bóng
  đổ mềm, viền kính ngoài.
- **Blur-behind thật của Windows**: `DwmEnableBlurBehindWindow` với
  `DWM_BB_BLURREGION` (region bo góc) → nền desktop phía sau được làm mờ, phần bóng
  ngoài khung không bị mờ theo. Cảnh nền vẽ ở opacity 0.93 để kính "xuyên thấu".
- Đồng bộ DWM: `DWMWA_USE_IMMERSIVE_DARK_MODE` theo theme, tắt bo góc/viền của OS
  (`DWMWA_WINDOW_CORNER_PREFERENCE`, `DWMWA_BORDER_COLOR`) vì đã tự vẽ.
- Kéo giãn: `WM_NCHITTEST` trả mã mép (kể cả khi widget con phủ kín mép) +
  `startSystemResize`; kéo cửa sổ bằng `startSystemMove`. Nền tảng khác/offscreen
  thì tự tắt hiệu ứng native, app vẫn chạy.
  > **DPI:** `lParam` của `WM_NCHITTEST` là **điểm ảnh vật lý**, không phải toạ độ
  > logic của Qt. Phải `ScreenToClient` rồi chia `devicePixelRatio`; nếu dùng
  > thẳng `mapFromGlobal`, trên màn hình 125 %/150 % vùng mép bị nới rộng ~20 %
  > và "ăn" vào tận giữa cửa sổ — Windows biến cú bấm vào nút thu nhỏ/phóng
  > to/đóng (và các ô ở cột phải) thành kéo giãn viền, nên chúng "không bấm được".
- **Vì sao không dùng `PySide6-Frameless-Window`?** Repo giữ nguyên nguyên tắc
  "GUI không thêm dependency"; phần cần dùng (frameless + DWM) chỉ ~200 dòng
  ctypes nên viết trực tiếp, tránh ràng buộc phiên bản. Nếu sau này muốn dùng
  thư viện đó thì `window_frame.py` là điểm thay thế duy nhất.

## 6. Hiệu năng

- **Không cấp phát trong `paintEvent`**: `QPen`/`QBrush`/`QFont`/gradient đều cache
  theo khoá (màu, độ dày, kích thước) trong `theme.py`; cache xoá khi đổi theme
  (`theme.generation()` tham gia mọi khoá).
- **Cảnh nền**: cache `QPixmap` theo (kích thước, theme, DPR, generation); lớp khí
  quyển vẽ ở **nửa độ phân giải** rồi làm mờ Pillow và cache riêng. Đo trên máy
  dev (1416×876, DPR 1.25): lần đầu ~35 ms, lần sau ~7–10 ms (dùng lại cache).
- **Kéo giãn cửa sổ**: trong lúc kéo, cảnh dùng bản cache gần nhất phóng vừa khung
  (`paint_scene(precise=False)`), thả chuột 220 ms sau mới dựng lại đúng kích
  thước — không giật, không dựng lại 35 ms mỗi frame.
- Mọi hình học dùng `QRectF` toạ độ thực + `devicePixelRatio` → sắc nét trên
  màn hình 2K/4K; animation 60 fps vì chỉ đổi một biến và `update()`.
- **Nhật ký gói TFTP**: `_on_packet` chỉ gom gói vào buffer, GUI đổ vào bảng theo
  lô 120 ms (`_flush_packets`), cắt tràn theo lô và scroll một lần; các cột thời
  gian/luồng/gói dùng bề rộng **cố định** thay vì `ResizeToContents` (Qt đo lại
  toàn bộ hàng mỗi lần chèn — O(n)). Trước khi sửa, upload 2 MB qua web làm
  event loop đứng ~25 s và phiên TFTP bị timeout; sau khi sửa: transfer 2 MB
  ~1 s, gap event loop lớn nhất ~70 ms, file lên danh sách web ngay.

## 7. Trạng thái & accessibility

- Mọi control tương tác có focus ring cyan; `ActionTile`/`DropZone` nhận
  `StrongFocus` và kích hoạt bằng Enter/Space như chuột.
- `AeroCheckBox` tự vẽ và ẩn indicator bằng QSS, nên `QCheckBox::hitButton` của
  Qt (dựa trên "click rect" do style tính) co về rỗng — widget override
  `hitButton` để **cả nhãn là vùng bấm**, đúng như mắt thấy.
- `accessibleName`/`accessibleDescription` giữ nguyên cho ô nhập, nút, bộ lọc log,
  vùng kéo–thả, 2 ô lối tắt.
- Màu chữ trên kính đạt tương phản tốt ở cả 2 theme; nhãn phụ dùng token riêng để
  đổi theme là đổi màu ngay (`muted()` + `_restyle_token_labels`).

## 8. Kiểm thử

```bash
# Chạy toàn bộ test GUI (offscreen)
QT_QPA_PLATFORM=offscreen python -m unittest tests.test_gui_smoke tests.test_gui_features

# Lint + type check
python -m ruff check tftp
python -m mypy tftp

# Phòng trưng bày control (kiểm thử trực quan)
python -m tftp.gui.gallery
```

Ảnh chụp trong tài liệu được tạo bằng cách dựng `MainWindow`/`GalleryWindow`, đổi
theme rồi `window.grab()` từng trang (script tạm, không commit).

**Ràng buộc bất biến**: API worker/thread/signal giữ nguyên; tên thuộc tính mà
test dùng (`log_view`, `status_bar.message`, `hero_start`, `files_table`,
`tile_download`, `upload_drop`, `queue_status`, `cancel_button`, …) giữ nguyên;
hỗ trợ light + dark; mã lõi TFTP không import PySide6.

## 9. Ảnh chụp

| Trang Truyền file | Trang Máy chủ |
|---|---|
| ![Truyền file](docs/gui-transfer-light.png) | ![Máy chủ](docs/gui-server-light.png) |

| Trang Nhật ký | Phòng trưng bày widget |
|---|---|
| ![Nhật ký](docs/gui-log-light.png) | ![Gallery](docs/gui-gallery-light.png) |

| Gallery, theme tối | Nhật ký, theme tối |
|---|---|
| ![Gallery tối](docs/gui-gallery-dark.png) | ![Nhật ký tối](docs/gui-log-dark.png) |
