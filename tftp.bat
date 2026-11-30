@echo off
chcp 65001 >nul
setlocal
title TFTP Console
cd /d "%~dp0"

rem --- Chon python: uu tien .venv, khong co thi dung python tren PATH ---
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

rem --- Kiem tra dependency GUI va web, tu cai extras neu thieu ---
"%PY%" -c "import PySide6, flask, waitress" >nul 2>&1
if errorlevel 1 (
  echo.
  echo  [!] Thieu dependency GUI/web - dang cai dat...
  "%PY%" -m pip install -e ".[gui,web]"
  if errorlevel 1 (
    echo.
    echo  [LOI] Khong cai duoc dependency GUI/web. Thu chay thu cong:
    echo        %PY% -m pip install -e ".[gui,web]"
    echo.
    pause
    exit /b 1
  )
)

rem --- Che do Tailscale: GUI tu bind web vao IP 100.x ---
rem Dung: tftp.bat tailscale
if /i "%~1"=="tailscale" (
  echo.
  echo  Che do Tailscale: web gateway bind vao IP 100.x, chi cho phep 100.64.0.0/10.
  echo  Dia chi mo tren thiet bi nam trong app: trang May chu - Cong web.
  echo.
  "%PY%" -m tftp.tftp_gui --start-server --web tailscale
  exit /b 0
)

rem --- Tim IPv4 va subnet cua card mang co default gateway ---
rem Khong dung "Get-NetRoute | Select -First 1": khi nhieu card cung metric
rem (Wi-Fi + Ethernet, hoac card ao VMware) no co the chon card khong co IPv4
rem that, khien script bao "khong tim thay IPv4 LAN" du mang van binh thuong.
rem Cach duoi liet ke moi card co gateway roi lay dia chi hop le dau tien,
rem bo qua APIPA 169.254.x, loopback va dai Tailscale 100.x.
set "LAN_HOST="
set "LAN_CIDR="
for /f "usebackq tokens=1,2 delims=/" %%A in (`powershell -NoProfile -Command "$c = Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4DefaultGateway -ne $null } | Sort-Object InterfaceMetric; $a = $c | ForEach-Object { @($_.IPv4Address) } | Where-Object { $_ -and $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '100.*' } | Select-Object -First 1; if ($a) { Write-Output ($a.IPAddress + '/' + $a.PrefixLength) }"`) do (
  set "LAN_HOST=%%A"
  set "LAN_CIDR=%%A/%%B"
)

if not defined LAN_HOST (
  echo.
  echo  [LOI] Khong tim thay IPv4 LAN.
  echo        - Kiem tra Wi-Fi/Ethernet da ket noi chua.
  echo        - Neu muon dung qua Tailscale, chay: tftp.bat tailscale
  echo.
  pause
  exit /b 1
)

echo.
echo  IP LAN:       %LAN_HOST%
echo  Cong web:     chon LAN / Tailscale trong app (trang May chu)
echo  Trang GitHub: https://duckman27052006-sudo.github.io/nhom-11/
echo.
echo  TFTP server se tu khoi dong tai 127.0.0.1:6969 trong GUI.
echo  Doi trang thai "Server dang chay" truoc khi gui file tren web.
echo.
echo  Tat app: dong cua so GUI, hoac Ctrl+C tai cua so nay.
echo  Ca hai cong 8080 va 6969 se duoc nha.
echo.

rem --- GUI tu quan ly web gateway (LAN/Tailscale), xem tftp/gui/web_gateway.py ---
rem "auto" = dung che do da chon lan truoc trong app, mac dinh LAN.
rem Khong kiem tra errorlevel: nguoi dung tat app bang stop.bat/cua so GUI thi
rem tien trinh tra ma khac 0, khong phai loi khoi dong.
"%PY%" -m tftp.tftp_gui --start-server --web auto
exit /b 0
