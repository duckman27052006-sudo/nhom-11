@echo off
chcp 65001 >nul
setlocal
title Ra soat truoc khi commit
cd /d "%~dp0"

rem Ra soat repo public truoc khi commit: bao cao/slide, khoa rieng, du lieu
rem nguoi dung, file qua nang, va cac quy tac .gitignore bat buoc.
rem Cung cai dat pre-commit hook de moi lan `git commit` tu kiem tra.

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo  === Cai pre-commit hook (mot lan) ===
git config core.hooksPath .githooks
echo  core.hooksPath = %CD%\.githooks
echo.
echo  === Ra soat ===
"%PY%" -m tools.privacy_guard --all
set "RC=%ERRORLEVEL%"
echo.
echo  === File dang thay doi ===
git status --short
echo.
if "%RC%"=="0" (
  echo  [OK] San sang commit.
) else (
  echo  [CHAN] Co van de - khong nen commit.
)
echo.
pause
exit /b %RC%
