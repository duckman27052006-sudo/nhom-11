# Giao diện web portal

Tài liệu này mô tả hệ thống thiết kế của portal LAN (`portal.html`, `portal.css`,
`fonts.css`) và các ràng buộc khi sửa giao diện. Mục tiêu: giữ giao diện nhất quán,
dễ bảo trì, không phá logic trong `portal.js`.

## 1. Hướng thiết kế

**“Patch panel”** — lấy chất liệu từ thế giới thiết bị mạng: giấy lạnh, mực đậm,
nhãn cổng bằng mono, một điểm nhấn cam tín hiệu. Không dùng glassmorphism, gradient
bóng bẩy hay nút “gel” như bản cũ.

- Nền: giấy lạnh có lưới mảnh 48px, không thuần trắng/đen.
- Một accent duy nhất: cam cháy (`#b23a1c` sáng / `#ff7a4b` tối).
- Đường kẻ 1px thay cho card bóng đổ; bo góc nhỏ (3–5px).
- Nhãn kỹ thuật, số liệu, thời gian dùng **JetBrains Mono**; nội dung dùng
  **Be Vietnam Pro** (hỗ trợ đầy đủ tiếng Việt).
- Chuyển động tối thiểu, tôn trọng `prefers-reduced-motion`.

## 2. Token

| Token | Sáng | Tối |
|---|---|---|
| `--bg` | `#eef0f1` | `#0c1317` |
| `--surface` | `#f8f9f9` | `#121d23` |
| `--surface-2` | `#ffffff` | `#17252c` |
| `--ink` | `#101a20` | `#e8eef1` |
| `--muted` | `#5d6f78` | `#93a4ad` |
| `--line` | `#cbd4d8` | `#26343c` |
| `--accent` | `#b23a1c` | `#ff7a4b` |
| `--accent-soft` | `#f7e5de` | `#3a1d14` |
| `--ok` / `--warn` / `--danger` | `#1d6b49` / `#7d5a00` / `#a32b21` | `#6fd3a3` / `#e8b25a` / `#ff8a7a` |

Dark mode chạy theo hệ điều hành; nút đổi theme ghi `localStorage["tftp-theme"]`
= `light` / `dark`, không có giá trị thì theo hệ thống.

## 3. Kiểu chữ

- `--font-ui`: Be Vietnam Pro (400/500/600/700/800), self-host trong
  `static/fonts/*.woff2`, CSS ở `static/fonts.css`.
- `--font-mono`: JetBrains Mono (400–700) cho nhãn, số, thời gian, kích thước.
- Tiêu đề dùng weight 800, letter-spacing âm; nhãn nhỏ dùng mono 8.5–9.5px,
  uppercase, tracking 0.1em.
- Không load font từ Internet: CSP `default-src 'self'` và portal phải chạy offline.

## 4. Bố cục

```
appbar  (thương hiệu · tabs · tìm kiếm · LAN · theme · tài khoản)
page
├─ auth        (brief + sơ đồ LAN + card đăng nhập)
└─ workspace
   ├─ workspace-head (lời chào + 3 readout)
   ├─ grid
   │  ├─ files panel (upload + bảng tệp)
   │  └─ chat panel (messages + composer)
   ├─ admin panel (stats + members + audit/rules)
   └─ footer
```

- Desktop ≥1180px: files/chat 2 cột; admin full width.
- 980–1180px: files/chat xếp dọc, chat cao 540px.
- ≤980px: appbar không sticky, search và tabs xuống hàng.
- ≤720px: bảng tệp chuyển thành dạng card; action của member xuống dòng.
- ≤520px: thu gọn readout, ẩn phần giới thiệu dài ở trang đăng nhập.

## 5. Hợp đồng với JavaScript

`portal.js` truy cập trực tiếp theo ID. **Không đổi/xoá các ID sau** nếu không sửa
JS tương ứng:

- Khung: `auth`, `workspace`, `admin`, `account`, `nav-links`, `search`,
  `theme-toggle`, `logout`.
- Auth: `auth-title`, `auth-copy`, `login-tab`, `register-tab`, `auth-form`,
  `auth-name`, `auth-password`, `auth-confirm`, `confirm-field`, `auth-submit`,
  `auth-error`.
- Files: `files-panel`, `file-count`, `refresh-files`, `upload-form`, `drop-zone`,
  `upload-file`, `choose-file`, `upload-submit`, `upload-name`, `upload-limit`,
  `progress`, `progress-fill`, `progress-label`, `file-status`, `file-list`,
  `files-empty`.
- Chat: `chat-panel`, `chat-state`, `messages`, `chat-empty`, `new-messages`,
  `chat-form`, `chat-body`, `chat-submit`, `chat-counter`, `chat-error`,
  `chat-restriction`, `restriction-text`.
- Admin: `admin-refresh`, `clear-chat`, `stat-users`, `stat-admins`, `stat-banned`,
  `stat-muted`, `stat-total-messages`, `members`, `actions-log`, `admin-state`.
- Chung: `boot-status`, `reconnect`, `modal-root`, `toasts`.

Các class do JS sinh ra (`.member`, `.msg`, `.act`, `.pill`, `.empty`, `.file-icon`
…) được style trong `portal.css`; đổi tên class phải sửa cả JS và CSS.

## 6. Component

| Thành phần | Class chính | Ghi chú |
|---|---|---|
| Nút | `.gel`, `.gel--accent`, `.gel--ghost`, `.gel--danger`, `.gel--gold`, `.gel--sm`, `.gel--icon` | alias cũ `.gel--aqua`, `.gel--glass` vẫn được style để JS cũ chạy |
| Ô nhập | `.field input/textarea` | focus ring 3px accent-soft |
| Tab | `.tabs` | active bằng `[aria-pressed="true"]` hoặc `.is-active` |
| Badge/pill | `.badge`, `.pill--ok/warn/danger/admin` | mono, viền 1px |
| Avatar | `.avatar`, `.avatar--leaf/gold/coral/aqua` | squircle 4px, màu theo `--tone` HSL |
| Modal | `.modal`, `.window__bar`, `.modal__body`, `.modal__foot`, `.choices` | JS dựng DOM, CSS chỉ style |
| Toast | `.toast--ok/warn/err` | cố định góc phải dưới |

## 7. Accessibility

- Có skip link, `:focus-visible` toàn cục, focus trap trong modal (JS).
- Axe (WCAG 2.0/2.1 A+AA) trên auth sáng/tối, workspace và admin: **0 vi phạm**.
- Ảnh/icon trang trí có `aria-hidden`; nút icon có `aria-label`.
- `prefers-reduced-motion` tắt animation; `prefers-color-scheme` đổi theme.
- Không dùng `window.alert`; lỗi hiển thị inline hoặc toast.

## 8. Cập nhật font

Font được tải sẵn trong `static/fonts/` (không gọi Google Fonts lúc chạy). Nếu cần
thay font:

1. Tải woff2 cho các subset `latin`, `latin-ext`, `vietnamese`.
2. Sinh `static/fonts.css` với `@font-face` trỏ `url('fonts/...woff2')`.
3. Cập nhật `--font-ui` / `--font-mono`.
4. Giữ file license OFL trong `static/fonts/`.

## 9. Kiểm thử giao diện

- Test API/DOM tối thiểu: `python -m unittest tests.test_web_upload tests.test_web_portal`.
- Kiểm tra thủ công/Playwright: đăng nhập, gửi chat, upload/download/delete,
  mở modal khóa, đổi theme, tìm kiếm, responsive 390/768/1024/1440.
- Nếu dùng axe: chạy trên `auth`, `workspace`, `admin` và modal mở.
