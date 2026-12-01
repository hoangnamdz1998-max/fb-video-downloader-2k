@echo off
chcp 65001 >nul
title FB Video Downloader 2K - Cloudflare Tunnel

echo ========================================================
echo       KHOI DONG APP TAI VIDEO FACEBOOK 2K CHO DIEN THOAI
echo ========================================================
echo.

cd /d "%~dp0"

echo [1/3] Kiem tra thu vien...
pip install -q fastapi uvicorn yt-dlp imageio-ffmpeg qrcode

echo [2/3] Dang khoi chay Server backend...
start /b python server.py > server.log 2>&1
timeout /t 2 >nul

echo [3/3] Dang tao duong link HTTPS toc do cao cho dien thoai...
start "" .\cloudflared.exe tunnel --url http://127.0.0.1:8000

echo.
echo ========================================================
echo  May chu da san sang! Kiem tra cua so Cloudflare de lay
echo  link https://...trycloudflare.com mo tren dien thoai.
echo ========================================================
echo.
pause
