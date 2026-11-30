# Trivial File Transfer Protocol (TFTP)

Bản cài đặt TFTP theo **RFC 1350**, **TFTP Option Extension (RFC 2347)** và
**Windowsize Option (RFC 7440)** viết bằng Python 3.10+. Lõi TFTP chỉ dùng thư
viện chuẩn; GUI và web upload là các phần tùy chọn cần cài dependency riêng.

| Thành phần | File | Nội dung |
|---|---|---|
| Server | `tftp/tftp_server.py` | Đa luồng, mỗi phiên một TID riêng, hỗ trợ đọc/ghi |
| Client | `tftp/tftp_client.py` | Tải về (RRQ) và gửi lên (WRQ), có CLI |
| Web LAN | `tftp/web_upload/`, `tftp/web_store.py` | Tài khoản, vai trò quản trị, kiểm duyệt chat, tải/gửi file và phòng chat chung (extras `[web]`) |
| GUI | `tftp/tftp_gui.py`, `tftp/gui/` | Giao diện PySide6 phong cách Frutiger Aero: `theme` (token + bộ vẽ kính/gel), `scene` (phông nền trời/đồi cỏ, hậu kỳ Pillow), `widgets` (control tự vẽ), `components` (mảnh ghép app), `window_frame` (cửa sổ không viền + blur DWM), `web_gateway` (cổng web LAN/Tailscale trong app), `motion` (hiệu ứng), `main_window` (4 trang), `gallery` (phòng trưng bày widget) |
| Gói tin | `tftp/tftp_packet.py` | Đóng gói / giải mã RRQ, WRQ, DATA, ACK, ERROR, OACK |
| Mã lỗi | `tftp/tftp_errors.py` | Bảng mã lỗi RFC 1350 + ngoại lệ |
| Địa chỉ | `tftp/tftp_net.py` | Phân giải/chuẩn hóa IPv4, IPv6, zone ID, sockaddr |
| Cấu hình | `tftp/tftp_config.py` | JSON strict, kiểm tra trước khi chạy |
| Logging | `tftp/tftp_logging.py` | Log rotation dùng stdlib |
| Số liệu | `tftp/tftp_metrics.py` | Counter / gauge / timer, xuất log + JSON |
| Ghi file | `tftp/tftp_fs.py` | Commit atomic không ghi đè, có fallback cho filesystem không hỗ trợ hard link |
| Test | `tests/` | Unit + tích hợp + fuzz + soak, gồm IPv4/IPv6 |
| Triển khai | `deploy/` | Docker Compose + WireGuard/Caddy mẫu cho nhiều trụ sở |

## 1. Cài đặt

Không cần cài thêm gói nào, chỉ cần Python 3.10 trở lên. Đứng tại thư mục
repository (thư mục chứa `pyproject.toml`) rồi chạy:

```bash
python --version
python -m pip install -e .            # cài package "tftp" + 4 lệnh tftp-*
```

Cài đặt là tuỳ chọn: có thể chạy trực tiếp bằng `python -m tftp.tftp_server`
mà không cần `pip install`.

GUI là **tuỳ chọn**, cần PySide6:

```bash
python -m pip install -e ".[gui]"     # hoặc: python -m pip install PySide6
```

## 1b. Giao diện đồ hoá (GUI)

```bash
python -m tftp.tftp_gui
```

Trên Windows, `tftp.bat` tự khởi động TFTP loopback cho web. Nếu mở GUI thủ công,
bấm **Khởi động server** trước khi upload hoặc dùng `python -m tftp.tftp_gui --start-server`.

Bố cục chia **4 trang** để không dồn hết chức năng vào một màn hình:

| Trang | Nội dung |
|---|---|
| **Tổng quan** | Hero đổi theo trạng thái server (uptime, endpoint), hàng 4 ô số liệu, hoạt động gần đây cạnh lối tắt nhanh |
| **Truyền file** | Card **"Phiên truyền"** với một đích đến dùng chung + hàng đợi · Tải về \| Gửi lên · bảng File trên server (bấm hàng để điền ô tải về), banner lỗi + toast |
| **Máy chủ** | Card **Cổng web** (Tắt / LAN / Tailscale) · cấu hình lắng nghe, thư mục gốc, 4 giới hạn, tùy chọn · bảng file (trạng thái trống có nút hành động), bấm đúp để điền vào ô tải về |
| **Nhật ký** | Luồng gói client trực tiếp (RRQ/WRQ/OACK/DATA/ACK/ERROR) với trạng thái trống, log thời gian thực, lọc mức, lưu log và nút mở Wireshark |

Cửa sổ **không viền**: thanh tiêu đề tự vẽ (brand orb, nav pill, pill trạng thái,
nút thu nhỏ/phóng to/đóng phát sáng) và nền kính mờ do DWM làm blur
(`tftp/gui/window_frame.py`). Toàn bộ control tự vẽ bằng `QPainter`
(`tftp/gui/widgets.py`) theo phong cách **Frutiger Aero**: bầu trời chuyển sắc có
nắng loé, aurora, bong bóng và đồi cỏ ở đáy (`tftp/gui/scene.py`, hậu kỳ
Gaussian blur bằng Pillow nếu có), panel kính viền trắng, nút gel bóng, thanh
tiến trình xanh lá có dải sáng chạy, chữ mực xanh đậm.

Xem toàn bộ control (nút, ô nhập, combo, số, checkbox, slider, tiến trình, pill,
icon, bảng) trong phòng trưng bày:

```bash
python -m tftp.gui.gallery
```

Chi tiết ngôn ngữ thiết kế, token và ràng buộc hiệu năng xem `GUI_REDESIGN.md`.

![Tổng quan, theme sáng](docs/gui-overview-light.png)

Phím tắt: `Ctrl+L` xóa nhật ký · `Ctrl+K` dừng server.

GUI nhớ cấu hình qua `QSettings` (host/port/root/blksize/timeout/retries/mode,
theme, kích thước cửa sổ, đường dẫn tải/gửi gần nhất) nên mở lại không phải nhập
tay. Trang **Truyền file** có **hàng đợi** (xếp thêm việc khi đang truyền), nút
**Huỷ** dừng transfer hiện tại mà không đóng ứng dụng, và các ô bấm/drop zone
nhận focus bàn phím (Enter/Space) cùng tên accessible cho trình đọc màn hình.

Hiệu ứng (tất cả nằm gọn trong `tftp/gui/motion.py`): chuyển trang trôi nhẹ từ
dưới lên, cửa sổ mờ dần khi mở, chấm trạng thái nhịp thở, thanh tiến trình
shimmer khi chưa rõ tổng, ô số liệu đếm tăng dần, toast góc phải dưới.

> **Về màu sắc:** GUI **không dùng stylesheet (QSS)**. Trên Qt 6.12 + Windows,
> `setStyleSheet` chỉ áp được cho một phần cây widget và không ổn định giữa các
> lần chạy. Thay vào đó: widget do hệ điều hành vẽ lấy màu từ `QPalette`
> (`theme.build_palette`), còn bề mặt thương hiệu (card, ô, nút, pill, thanh tiến
> trình) tự vẽ bằng `QPainter`. Nhờ vậy cả hai theme sáng/tối đều hiển thị đúng.

> Server và client chạy ở thread riêng, nên giao diện không bao giờ treo khi đang
> truyền file. Mã lõi (`tftp/tftp_*.py`) không phụ thuộc PySide6.

## 2. Chạy thử nhanh (2 cửa sổ terminal)

### Bản web LAN: tài khoản, tải file và chat

Cài dependency web:

```powershell
python -m pip install -e ".[web]"
```

Mở hai terminal tại thư mục repository:

```powershell
# Terminal 1: TFTP server; mặc định không ghi đè file trùng tên
python -m tftp.tftp_server --host 127.0.0.1 --port 6969 --root files

# Terminal 2: chạy thử trên máy này
python -m tftp.web_upload --host 127.0.0.1 --port 8080 --root files
```

Mở `http://127.0.0.1:8080`, tạo tài khoản để xem/gửi/tải file và trò chuyện trong
phòng chat chung. Đăng ký thành công tự đăng nhập. Tài khoản đầu tiên là quản trị
viên: mở mục **Quản trị** để khóa/mở khóa thành viên, hạn chế chat, cấp/hạ quyền và
xóa lịch sử trò chuyện. Cấp quyền cho tài khoản khác bằng
`--admin <tên_tài_khoản>`. Tài khoản, phiên, vai trò, nhật ký kiểm duyệt và lịch sử
chat lưu trong `web-data/`, tách khỏi thư mục file.

Cho điện thoại/máy khác cùng LAN truy cập: thay lệnh terminal 2 bằng lệnh sau
(đổi IP/subnet mẫu thành mạng thực tế, xem `ipconfig`):

```powershell
python -m tftp.web_upload --host 192.168.10.10 --port 8080 --allowed-network 192.168.10.0/24 --root files
```

Thiết bị cùng mạng mở `http://192.168.10.10:8080`. Cho phép TCP 8080 trong firewall
chỉ cho subnet LAN cần dùng. TFTP qua loopback nên không cần mở UDP cho thiết bị web.
HTTP LAN không mã hóa; chỉ dùng trong mạng tin cậy. Hướng dẫn đầy đủ:
[Cổng web LAN](docs/web-upload.md). Công ty có nhiều trụ sở: xem bộ triển khai
[Docker + WireGuard](deploy/README.md).

### Bản CLI

### Cửa sổ 1 — khởi động server

```bash
python -m tftp.tftp_server --host 0.0.0.0 --port 6969 --root files -v
```

```
14:00:01 INFO    TFTP server sẵn sàng: udp://0.0.0.0:6969, thư mục gốc=...\files, blksize=1468, timeout=5.0s, retries=5
```

### Cửa sổ 2 — tải file về (RRQ)

```bash
python -m tftp.tftp_client --server 127.0.0.1:6969 --get sample.bin --save sample_copy.bin
python -m tftp.tftp_client --server 127.0.0.1:6969 --get hello.txt --blocksize 1468
```

### Cửa sổ 2 — gửi file lên (WRQ)

```bash
python -m tftp.tftp_client --server 127.0.0.1:6969 --put sample_copy.bin --remote uploaded.bin
```

Kiểm tra kết quả: `files/uploaded.bin` sẽ xuất hiện với nội dung giống hệt `files/sample.bin`.

> **Lưu ý về port 69**: RFC 1350 quy định well-known port là UDP 69, nhưng trên
> Windows/Linux cần chạy với quyền quản trị mới bind được port < 1024. Vì vậy mặc
> định dùng **6969**; nếu chạy bằng quyền admin có thể dùng `--port 69` và client
> chỉ cần `--server <ip>:69`.

## 3. Giao diện desktop

Trên Windows, mở `tftp.bat` — script tự kiểm tra `.venv`, cài PySide6 nếu thiếu,
rồi mở thẳng giao diện **TFTP Console** (không còn menu terminal).

`tftp.bat` chạy GUI và web gateway trong **một console duy nhất** (xem
`tftp/tftp_run.py`). Tắt app bằng một trong ba cách — đóng cửa sổ GUI, `Ctrl+C`
ở console, hoặc đóng console — cả hai cổng **TCP 8080** và **UDP 6969** đều được
nhả. Nếu app bị treo, chạy `stop.bat` để dừng mọi tiến trình còn sót và chờ cổng
trống:

```bat
stop.bat
```

Trước đây mỗi dịch vụ mở một cửa sổ riêng, nên đóng GUI vẫn để web gateway giữ
cổng 8080 và lần mở sau báo `[WinError 10048] Only one usage of each socket address`.
Nay `tftp.bat` kiểm tra cổng trước khi chạy và báo rõ nếu cần `stop.bat`.

### Truy cập qua Tailscale

`http://<IP-LAN>:8080` chỉ dùng được trong LAN. Máy ở ngoài mạng phải đi qua
Tailscale và dùng **IP Tailscale `100.x`**, không phải IP LAN:

```bat
tftp.bat tailscale
```

Lệnh này tự lấy IP từ `tailscale ip -4`, bind web gateway vào đó và chỉ cho phép
dải `100.64.0.0/10`. Thiết bị khác trong tailnet mở
`http://100.x.y.z:8080` (xem IP bằng `tailscale ip -4` trên máy chủ).

Không trỏ trình duyệt vào IP LAN khi đang dùng Tailscale: gói tin tới
`192.168.x.x` không được định tuyến qua tailnet trừ khi máy chủ quảng bá
subnet route (`tailscale up --advertise-routes=...`) và route đó được duyệt.

Cũng có thể mở trực tiếp từ thư mục dự án:

```bash
python -m tftp.tftp_gui
```

## 4. Tham số CLI

### Server

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--host` | `0.0.0.0` | địa chỉ IPv4 lắng nghe |
| `--host6` | `::` | địa chỉ IPv6 lắng nghe khi `--family ipv6/dual` |
| `--family` | `auto` | `auto`, `ipv4`, `ipv6` hoặc `dual` (hai listener riêng, cùng port) |
| `--port` | `6969` | port UDP (69 nếu có quyền admin) |
| `--root` | `files` | thư mục gốc phục vụ / lưu file |
| `--timeout` | `5` | giây chờ mỗi gói tin |
| `--retries` | `5` | số lần gửi lại tối đa |
| `--blksize` | `1468` | kích thước khối mặc định khi không thương lượng được |
| `--overwrite` | tắt | cho phép ghi đè; mặc định từ chối bằng ERROR 6 |
| `--no-options` | tắt | tắt thương lượng option RFC 2347 |
| `--max-clients` | `32` | số phiên đồng thời tối đa |
| `--max-file-size` | 256 MiB | giới hạn mỗi file upload (0 = không giới hạn) |
| `--min-free-bytes` | 16 MiB | luôn chừa lại dung lượng trống tối thiểu |
| `--max-total-bytes` | 500 MiB | quota tổng thư mục gốc (0 = không giới hạn) |
| `--evict-oldest` | tắt | khi đầy quota thì **xoá file cũ nhất** để nhận upload |
| `--max-transfer-seconds` | `3600` | thời gian tối đa một transfer, áp cho cả RRQ và WRQ (0 = không giới hạn) |
| `--tid-port-range` | ngẫu nhiên | dải port TID, ví dụ `50000-50100` |
| `--windowsize` | `1` | RFC 7440: số DATA gửi trước khi chờ ACK (1..64; 1 = RFC 1350) |
| `--cleanup-temp-age` | `86400` | xóa file `.part` cũ hơn N giây khi khởi động |
| `--allow-subdirs` | tắt | cho phép `incoming/file` trong root (mặc định chặn mọi `/`) |
| `--max-requests-per-second` | `100` | giới hạn request/s chống flood |
| `--config` | — | file cấu hình JSON; xem `docs/deployment.md` |
| `--check-config` | tắt | kiểm tra cấu hình rồi thoát, không mở listener |
| `--stats-interval` | `0` (tắt) | in bảng số liệu vận hành mỗi N giây |
| `--stats-json` | — | ghi số liệu vận hành ra file JSON khi dừng |
| `--log-file` | — | ghi log ra file có rotation |
| `--log-max-bytes` / `--log-backups` | 10 MiB / 5 | kích thước rotate và số bản giữ lại |
| `--version` | | in version rồi thoát |
| `-v` | | log từng gói tin |

> **Giới hạn thiết kế**: mặc định server chặn mọi tên chứa `/`, `\`, `:` nên
> không thể chia `root` thành `incoming/`, `public/`... Dùng `--allow-subdirs`
> để mở (vẫn chặn `..`, đường dẫn tuyệt đối, ký tự điều khiển `< > : " | ? *`,
> tên réserved Windows `CON/NUL/...`, và kiểm tra `commonpath` trong root).

> **Quota không tự xoá dữ liệu**: khi chạm `--max-total-bytes`, server **từ chối**
> upload bằng `ERROR 3`. Chỉ khi bật `--evict-oldest` (hoặc tick ô tương ứng
> trong GUI) server mới xoá file cũ nhất để nhường chỗ, và mỗi lần xoá đều ghi
> log mức `WARNING` kèm đường dẫn.

### Client

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--server` | `127.0.0.1:6969` | `host` hoặc `host:port` (hỗ trợ `[::1]:port`) |
| `--get` / `--put` | — | bắt buộc chọn một trong hai |
| `--save` | tên file gốc | nơi lưu khi `--get` |
| `--overwrite` | tắt | cho phép ghi đè file đích khi `--get` |
| `--family` | `auto` | `auto` (A + AAAA), `ipv4` hoặc `ipv6` |
| `--total-timeout` | không giới hạn | thời gian tổng tối đa cho một transfer |
| `--remote` | tên file gốc | tên file trên server khi `--put` |
| `--mode` | `octet` | `octet` (nhị phân) hoặc `netascii` |
| `--blocksize` | `512` | kích thước khối mong muốn (8..65464) |
| `--windowsize` | `1` | RFC 7440: số block gửi trước khi chờ ACK (1..64) |
| `--timeout` | `5` | giây chờ |
| `--retries` | `5` | số lần thử lại |
| `--no-options` | tắt | giao thức thuần RFC 1350, blksize cố định 512 |
| `--stats` | tắt | in số liệu vận hành (metrics) khi kết thúc |
| `--stats-json` | — | ghi số liệu vận hành ra file JSON |
| `--log-file` | — | ghi log ra file |
| `--version` | | in version rồi thoát |
| `-v` | | log từng gói tin |

> `blksize` hợp lệ 8..65464. Nếu client xin ngoài khoảng, server trả giá trị
> mặc định của server (`--blksize`, mặc định 1468) theo RFC 2347, client phải
> chấp nhận giá trị đó.

Mã thoát: `0` thành công, `1` lỗi TFTP (ERROR của server, timeout...), `2` lỗi hệ thống.

## 4b. IPv6 và an toàn triển khai

```bash
# Server chỉ IPv6 loopback
python -m tftp.tftp_server --host ::1 --family ipv6 --root files

# Server dual-stack: IPv4 0.0.0.0 và IPv6 :: trên cùng port
python -m tftp.tftp_server --host 0.0.0.0 --host6 :: --family dual --port 6969

# Client IPv6 (global hoặc link-local kèm zone)
python -m tftp.tftp_client --server "[2001:db8::10]:6969" --get sample.bin
python -m tftp.tftp_client --server "[fe80::1%12]:6969" --family ipv6 --get sample.bin
```

- Mỗi phiên server tạo socket TID cùng họ địa chỉ với listener; reply luôn về
  đúng sockaddr (gồm scope ID) của client.
- `dual` dùng hai socket riêng với `IPV6_V6ONLY=1`, không phụ thuộc mặc định OS.
- `--windowsize N` bật RFC 7440: gửi tối đa N DATA trước khi chờ ACK, giảm hẳn
  số lần dừng chờ round-trip trên link có RTT. Mặc định `1` = hành vi RFC 1350;
  server trả giá trị ≤ giá trị client xin và không bao giờ vượt 64 block.
  Benchmark tương đối: [`docs/benchmark.md`](docs/benchmark.md).
- TFTP **không có xác thực/mã hóa**. Chỉ triển khai trong LAN/VLAN tin cậy, giới
  hạn nguồn bằng firewall/VPN và **không mở trực tiếp ra Internet**.
- Firewall phải cho phép cả UDP 6969 **và dải TID** (`--tid-port-range`) từ
  subnet được duyệt. Xem `docs/deployment.md` và `docs/ipv6.md`.
- Cấu hình dịch vụ, log rotation và quy trình vận hành: `docs/operations.md`.

## 4c. Trang web gửi file qua TFTP trong LAN

Trình duyệt gửi file qua HTTP tới gateway; backend dùng TFTP WRQ để chuyển file
đến TFTP server. File cuối cùng được TFTP server ghi vào thư mục gốc TFTP, nên
các giới hạn và chính sách ghi đè của server vẫn được áp dụng. Web gateway mặc
định chỉ bind `127.0.0.1`; để máy khác truy cập, chỉ định IP private và subnet
được phép.

```powershell
python -m pip install -e ".[web]"
python -m tftp.web_upload `
  --host 192.168.10.10 `
  --port 8080 `
  --allowed-network 192.168.10.0/24 `
  --tftp-server 127.0.0.1:6969
```

Người dùng trong subnet được phép mở `http://192.168.10.10:8080`, đăng ký hoặc đăng
nhập để gửi/tải file và vào phòng chat chung. TFTP server phải đang chạy; nếu chạy trên
cùng máy, địa chỉ mặc định `127.0.0.1:6969` là phù hợp. Mỗi file web mặc định
tối đa 100 MiB; file trùng tên được TFTP server xử lý theo cấu hình
`--overwrite`. Thay IP/subnet mẫu bằng cấu hình LAN thực tế và chỉ mở TCP 8080
từ subnet đó trong firewall.

Quản trị viên có bảng điều khiển riêng: khóa tài khoản (thu hồi phiên ngay), hạn
chế gửi tin nhắn có thời hạn, cấp/hạ quyền, xóa từng tin hoặc xóa lịch sử chat của
một thành viên/cả phòng. Tài khoản đầu tiên của data-dir trống là quản trị viên;
dùng `--admin <tên>` để nâng một tài khoản đã đăng ký. Chi tiết quy tắc an toàn và
bảng quyền: [Cổng web LAN](docs/web-upload.md).

GitHub Pages có thể làm link vào công khai tại
`https://duckman27052006-sudo.github.io/nhom-11/`. Trang yêu cầu người dùng nhập
URL gateway LAN, lưu URL trên trình duyệt rồi chuyển tới gateway. Upload chỉ
hoạt động khi thiết bị ở cùng mạng Wi-Fi; file không đi qua GitHub. Có thể đặt
DNS nội bộ như `upload.lan` để người dùng nhập URL dễ nhớ hơn. Bật Pages với
nguồn **GitHub Actions** để workflow `.github/workflows/pages.yml` triển khai
thư mục `site/`.

Bind address chỉ nhận một IP private/CGNAT cụ thể (không nhận wildcard/public IP);
gateway kiểm tra subnet client, Host header (chống DNS rebinding), giới hạn
kích thước HTTP, kiểm tra Origin và CSRF và phiên tài khoản; danh sách, tải/gửi
file và chat đều yêu cầu đăng nhập. Truy cập bằng tên miền nội bộ thì thêm
`--trusted-host ten-mien`; `GET /healthz` trả 200/503 kèm trạng thái SQLite và TFTP.
TFTP server thấy IP của gateway; web log ghi IP trình duyệt. HTTP nội bộ không mã hóa TLS,
TFTP cũng không mã hóa: không chuyển tiếp cổng từ Internet. Cấu hình đầy đủ:
`docs/web-upload.md`.

## 4d. Nhiều trụ sở

Một công ty có hai văn phòng nên chạy **một** gateway trung tâm và nối hai LAN bằng
VPN site-to-site; cả hai dùng chung một `web-data/portal.sqlite3`. Thêm cả hai
subnet vào `--allowed-network`, và không NAT lưu lượng chi nhánh để ACL nhận đúng
IP nguồn. Bộ Docker Compose + WireGuard mẫu, hướng dẫn HTTPS nội bộ và Tailscale:
[deploy/README.md](deploy/README.md).

Khi đặt gateway sau reverse proxy TLS, dùng `--trusted-proxy <CIDR>` và
`--secure-cookie`; gateway chỉ tin `X-Forwarded-For/Proto/Host` từ IP proxy đã khai
báo. `--host` và `--allowed-network` cũng chấp nhận dải Tailscale
`100.64.0.0/10`. Muốn xem mô phỏng hai trụ sở ngay trên một máy:
`python deploy/lab_two_sites.py`.

## 5. Dùng như thư viện

```python
from tftp.tftp_client import TftpClient
from tftp.tftp_server import TftpServer
import threading

server = TftpServer("127.0.0.1", 6969, root="files", timeout=5, retries=5)
threading.Thread(target=server.serve_forever, daemon=True).start()

client = TftpClient("127.0.0.1", 6969, blksize=1468, timeout=5, retries=5)
client.download("sample.bin", "sample_copy.bin")   # RRQ
client.upload("sample_copy.bin", "uploaded.bin")   # WRQ

server.shutdown()
```

## 6. Chạy test

```bash
python -m unittest discover -v          # toàn bộ: unit + tích hợp + fuzz + soak
python -m unittest tests.test_packet -v  # chỉ unit test gói tin
python -m unittest tests.test_e2e -v     # chỉ test tích hợp
python -m unittest tests.test_fuzz -v    # chỉ malformed packet + fuzz
python -m unittest tests.test_soak -v    # chỉ soak / stress
python -m unittest tests.test_metrics -v # chỉ registry metrics
python -m unittest tests.test_net -v     # IPv4/IPv6, dual-stack, chính sách ghi
python -m unittest tests.test_config -v  # cấu hình JSON + log rotation
python -m unittest tests.test_windowsize -v  # RFC 7440: cửa sổ, mất gói cả 2 chiều

ruff check .                             # lint
python -m mypy tftp                      # type check toàn package (kể cả GUI)
coverage run --source=tftp -m unittest discover -s tests -t . && coverage report  # coverage (cần [dev])
bash scripts/interop.sh                  # tftpd-hpa + atftp (cần Linux/CI)
```

### 6b. Rà soát trước khi commit

Repo này public, nên trước mỗi commit nên chạy:

```powershell
python -m tools.privacy_guard --all
```

Lệnh này chặn: báo cáo/slide có họ tên, khoá riêng, dữ liệu người dùng, file
lớn hơn 2 MB, đường dẫn tuyệt đối chứa tên tài khoản Windows, và báo khi
`.gitignore` mất quy tắc bảo vệ. Cờ `--all` thêm cảnh báo khi email commit vẫn
là email cá nhân.

Bật chốt tự động một lần:

```bash
git config core.hooksPath .githooks
```

Từ đó mỗi `git commit` chạy cùng bộ luật (`tools/privacy_guard.py`) và bị chặn
nếu có vi phạm. Trên Windows, `check.bat` làm cả hai việc: cài hook, rà soát và
in `git status`. Cùng bộ luật này cũng chạy trong CI qua `tests/test_privacy.py`.

Test tích hợp tự bật server trên một port ngẫu nhiên nên **không cần quyền admin**
và không xung đột với dịch vụ TFTP thật của hệ điều hành. Các test bao phủ:

| # | Test | Nội dung |
|---|---|---|
| 1 | file rỗng | 0 byte, kết thúc đúng sau một DATA rỗng |
| 2 | đúng 512 byte | 2 block (block 2 rỗng), nội dung khớp |
| 3 | file lớn | >3 MiB với `blksize=1468`, so sánh byte-for-byte |
| 4 | upload | file mới xuất hiện đúng nội dung trên đĩa server |
| 5 | file không tồn tại | ERROR code 1 |
| 6 | ghi đè bị chặn | ERROR code 6 mặc định; `--overwrite` mới cho phép |
| 7 | mất ACK | client gửi lại đúng ACK cũ, truyền vẫn hoàn tất |
| 8 | nhiều client song song | 8 client cùng lúc, không lẫn dữ liệu |
| 9 | netascii | LF ↔ CR LF, CR ↔ CR NUL; giữ đúng CR đơn lẻ qua biên block |
| 10 | path traversal | `../secret.txt` bị từ chối (ERROR 2) |
| 11 | RRQ lặp lại | server trả lời lại từ **cùng TID** |
| 12 | gói tin hỏng | opcode lạ / datagram rỗng → ERROR 4, không tạo phiên |
| 13 | tương thích option | client đề nghị option, server `--no-options` → vẫn truyền được |
| 14 | timeout < 1s | OACK không bao giờ trả `timeout=0` |
| 15 | option lặp | `blksize` gửi hai lần → ERROR 4 |
| 16 | DATA vượt blksize | client gửi khối to hơn thỏa thuận → ERROR 4 |
| 17 | fuzz parser | hàng nghìn gói ngẫu nhiên/biến thể, `unpack` không bao giờ ném lỗi thô |
| 18 | fuzz tên file | 2000 tên ngẫu nhiên không đường dẫn nào thoát khỏi `--root` |
| 19 | fuzz netascii | chỉ khối cuối được ngắn hơn blksize, dữ liệu khớp byte-for-byte |
| 20 | server chịu rác | 300 datagram rác + corpus, server vẫn sống và `errors.unhandled = 0` |
| 21 | soak file lớn | 16 MiB (mặc định, nâng được) tải lên/tải xuống, khớp từng byte |
| 22 | soak block wrap | 70 000+ block, wrap nhiều vòng 16 bit |
| 23 | soak nhiều client | 24 client (mặc định) tải song song + đọc/ghi trộn, không lẫn dữ liệu |
| 24 | soak mất gói | proxy UDP bỏ 20% gói, truyền vẫn hoàn tất nhờ retransmission |
| 25 | soak rò rỉ | nhiều chu kỳ liên tiếp: không sót phiên, file `.part`, thread |
| 26 | metrics | counter/gauge/timer đầy đủ, `render()`/JSON đúng |
| 27 | IPv6 end-to-end | RRQ/WRQ qua `::1`, tự skip nếu máy không có IPv6 loopback |
| 28 | dual-stack | hai listener IPv4/IPv6 cùng port, TID đúng family |
| 29 | symlink/reparse | RRQ không đọc được file link ra ngoài root |
| 30 | quota an toàn | mặc định **từ chối** khi đầy quota, không xoá file người dùng |
| 31 | deadline tải về | RRQ cũng bị chặn bởi `--max-transfer-seconds` như WRQ |
| 32 | filesystem không hard link | exFAT/FAT32 (USB) vẫn upload/download được (fallback `O_EXCL`) |
| 33 | cổng độc quyền | hai server không thể bind trùng một cổng UDP |
| 34 | WRQ + OACK | client gửi thẳng DATA 1, không gửi ACK 0 thừa (RFC 2347) |
| 35 | dally ACK cuối | client gửi lặp DATA cuối vẫn được ACK lại (RFC 1350 §5) |
| 36 | RTT metric | `exchange.rtt` không bao giờ ghi uptime của process |
| 37 | windowsize | RFC 7440: OACK đúng, cửa sổ go-back-N, mất gói cả RRQ và WRQ |
| 38 | chống flood gói rác | session có ngân sách gói không tiến triển + deadline; ERROR trả về bị rate-limit |
| 39 | subdir ẩn | `--allow-subdirs` không đọc `.git/config`, `.env`, `x.part` |
| 40 | lọc log GUI | bộ lọc mức dựa trên level thật, không dựa vào chuỗi trong text |
| 41 | TLS/health web | proxy HTTPS tự bật `__Host-`+Secure+HSTS; `/livez` rẻ, `/readyz` sâu, `/metrics` |
| 42 | dally dài hơn timeout | DATA cuối gửi lại sau đúng một `timeout` vẫn được ACK |

Soak test nặng hơn bằng biến môi trường:

```bash
TFTP_SOAK_MB=100 TFTP_SOAK_CLIENTS=40 TFTP_SOAK_CYCLES=20 python -m unittest tests.test_soak -v
TFTP_SKIP_SOAK=1 python -m unittest discover      # bỏ qua soak khi cần chạy nhanh
```

## 7. Đo đạc vận hành

```bash
python -m tftp.tftp_server --stats-interval 60        # in số liệu mỗi 60s
python -m tftp.tftp_server --stats-json metrics.json   # xuất JSON khi dừng
python -m tftp.tftp_client --get big.bin --stats       # in số liệu client
```

Mỗi bên đo: số phiên (bắt đầu / hoàn tất / timeout), số gói tin gửi-nhận,
**số lần gửi lại**, byte thật, RTT và thời gian phiên với `p50/p95/p99`, số phiên
đang chạy. Danh mục đầy đủ và cách tính tỉ lệ lỗi:
[`docs/observability.md`](docs/observability.md).

Cổng web xuất Prometheus text tại `/metrics` (quản trị viên, hoặc bearer token
qua `--metrics-token`), đồng thời tách rõ:
`/livez` chỉ kiểm SQLite (liveness rẻ) và `/readyz` kiểm cả TFTP (readiness).
`/healthz` giữ nguyên hành vi cũ để không phá monitoring đã có.

## 8. Kiểm tra bằng Wireshark

Trong GUI, mở trang **Nhật ký** rồi bấm **Mở Wireshark**. Nếu tìm thấy
`dumpcap.exe` và Npcap Loopback Adapter, GUI tự bắt đầu capture UDP trên loopback,
cấu hình Decode As cho cổng server và lọc hiển thị `udp && ip.addr == 127.0.0.1`.
Nhờ đó gói SSDP/multicast từ thiết bị LAN không làm nhiễu danh sách, trong khi
DATA/ACK qua TID tạm vẫn hiện kể cả khi Wireshark chưa nhận dạng là TFTP. Một số
gói có thể mang nhãn UDP; nhấp phải gói rồi chọn **Follow → UDP Stream** để xem
trao đổi. Nếu không tìm thấy adapter, chọn Npcap Loopback Adapter trong Wireshark,
dùng display filter trên và bấm Start. Bắt gói trước khi truyền file. Luồng gói
trong GUI là trace phía client; Wireshark cho thấy datagram thật trên mạng.

Trên Windows, dùng adapter **Npcap Loopback Adapter** khi client/server cùng máy.
Không đặt capture filter `udp port 6969`: sau RRQ/WRQ, TFTP chuyển sang TID dùng
port UDP tạm. Dùng capture filter `udp and host 127.0.0.1` và display filter
`udp && ip.addr == 127.0.0.1`; không dùng display filter `tftp` đơn lẻ vì một số
Wireshark không giải mã DATA/ACK trên TID tạm. Nếu cần, chọn gói đầu tiên đến
port 6969 → chuột phải → **Decode As…** → TFTP.

```bash
tshark -i any -f "udp and host 127.0.0.1" -Y "udp && ip.addr == 127.0.0.1" -V
```

Bộ lọc hiển thị chuỗi: `RRQ → OACK → ACK 0 → DATA 1 → ACK 1 → ...` (với WRQ là
`WRQ → OACK → DATA 1 → ACK 1 → ...`, không có `ACK 0`).

## 9. Đặc điểm đã triển khai

- Lock-step mặc định (1 block/ACK); `--windowsize N` bật cửa sổ RFC 7440 để
  giảm số lần dừng chờ, kèm go-back-N khi mất gói.
- Timeout + retransmission với giới hạn số lần thử.
- TID riêng cho từng phiên, kiểm tra nguồn gói để chống lẫn dữ liệu giữa các client.
- So khớp `(addr, filename, mode, options)` để phát hiện OS cấp lại cùng port
  cho client mới (không replay nhầm phiên cũ).
- Block number 16 bit wrap về 0 sau 65535 (`(block+1) & 0xFFFF`), truyền được
  file >32 MB với blksize 512.
- `blksize` (8..65464), `timeout` (1..255), `tsize` + gói OACK (RFC 2347).
  RRQ gửi `tsize=0` để hỏi kích thước, WRQ gửi `tsize=<size thật>` để server
  kiểm tra `--max-file-size` trước khi nhận.
- Chống "Sorcerer's Apprentice Syndrome": chỉ gửi lại đúng gói đang chờ, có ngân sách gói rác.
- Chặn path traversal, ký tự điều khiển, `<>:"|?*`, tên réserved Windows;
  ghi file tạm rồi `os.replace` để không để lại file dở dang.
- Lock theo tên file khi WRQ: 2 upload cùng tên thì 1 bên nhận ERROR 6.
- Chế độ `octet` và `netascii` (netascii luôn chia chunk **đúng blksize** trừ block cuối,
  và decoder tự nối cặp CR LF / CR NUL bị tách qua 2 block — không bao giờ cắt cụt file).
- File rỗng, file đúng bằng bội số blksize, file nhiều MB.
- Siết parser: option lặp, giá trị option không phải số thuần, OACK rác,
  ERROR thiếu byte 0, DATA vượt blksize — đều bị từ chối bằng ERROR chuẩn.
- Metrics counter/gauge/timer với p50/p95/p99, xuất log định kỳ hoặc JSON.
- Graceful shutdown (SIGTERM/SIGINT): gửi ERROR, đóng phiên, `join` thread.
- `--version`, `--log-file`, `pyproject.toml`, `.gitignore`, CI (test + lint + soak riêng).
- IPv4/IPv6 end-to-end, dual-stack hai listener, TID cùng family, zone ID cho
  link-local; xem [`docs/ipv6.md`](docs/ipv6.md).
- Mặc định không ghi đè, giới hạn upload 256 MiB, quota/chừa đĩa, timeout tổng,
  dải TID, dọn `.part`; xem [`docs/operations.md`](docs/operations.md).
- Cấu hình JSON strict + `--check-config`, log rotation; triển khai service và
  firewall mẫu tại [`docs/deployment.md`](docs/deployment.md).
- Metrics Prometheus qua `render_prometheus()` và `/metrics` của gateway; tách
  `/livez` (SQLite) khỏi `/readyz` (SQLite + TFTP).
- TLS an toàn hơn khi đặt sau reverse proxy: cookie `__Host-` + `Secure` tự bật,
  HSTS, CSP/COOP/CORP/Permissions-Policy.
- Benchmark tương đối blksize × windowsize: [`docs/benchmark.md`](docs/benchmark.md)
  (`tools/benchmark.py`).
- CI: Linux 3.10–3.14 + Windows, GUI offscreen, coverage ≥75 %, entry-point
  smoke, soak riêng và job interop `tftpd-hpa`/`atftp` (`scripts/interop.sh`).
- Ghi chú RFC 7440: [`docs/RFC-7440-notes.md`](docs/RFC-7440-notes.md).
- Ma trận interop tự động hoá: [`docs/interop.md`](docs/interop.md).

Chi tiết ghi chú chuẩn và các điểm dễ sai: [`docs/RFC-1350-notes.md`](docs/RFC-1350-notes.md).
Số liệu vận hành: [`docs/observability.md`](docs/observability.md).
