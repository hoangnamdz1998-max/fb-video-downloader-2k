import os
import sys
import time
import uuid
import threading
import glob
import re
import socket
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional

import imageio_ffmpeg
import yt_dlp
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
STATIC_DIR = BASE_DIR / "static"

DOWNLOAD_DIR.mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)

FFMPEG_PATH = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()

app = FastAPI(title="Facebook Video Downloader 2K")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

jobs: Dict[str, Dict[str, Any]] = {}

class VideoInfoRequest(BaseModel):
    url: str

class DownloadRequest(BaseModel):
    url: str
    quality: Optional[str] = "best"
    no_audio: Optional[bool] = True

def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def cleanup_old_files():
    now = time.time()
    for f in DOWNLOAD_DIR.glob("*"):
        try:
            if f.is_file() and now - f.stat().st_mtime > 1800:
                f.unlink(missing_ok=True)
        except Exception:
            pass

def periodic_cleanup():
    while True:
        time.sleep(300)
        cleanup_old_files()

cleanup_thread = threading.Thread(target=periodic_cleanup, daemon=True)
cleanup_thread.start()

def get_cookie_file() -> Optional[str]:
    cookie_path = BASE_DIR / "cookies.txt"
    env_cookies = os.environ.get("FB_COOKIES", "").strip()
    if env_cookies:
        try:
            cookie_path.write_text(env_cookies, encoding="utf-8")
            return str(cookie_path)
        except Exception:
            pass
    if cookie_path.exists() and cookie_path.stat().st_size > 0:
        return str(cookie_path)
    return None

def get_ydl_base_opts():
    opts = {
        "ffmpeg_location": FFMPEG_PATH,
        "quiet": True,
        "no_warnings": True,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    }
    cookie_file = get_cookie_file()
    if cookie_file:
        opts["cookiefile"] = cookie_file
    return opts

def detect_video_codec(filepath: str) -> str:
    try:
        cmd = [FFMPEG_PATH, "-i", filepath]
        res = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        for line in res.stderr.split("\n"):
            if "Video:" in line:
                line_lower = line.lower()
                if "h264" in line_lower or "avc1" in line_lower:
                    return "h264"
                if "vp9" in line_lower or "vp09" in line_lower:
                    return "vp9"
                if "av01" in line_lower or "av1" in line_lower:
                    return "av1"
                if "hevc" in line_lower or "h265" in line_lower:
                    return "h265"
        return "other"
    except Exception:
        return "unknown"

def convert_to_phone_friendly_h264(input_file: Path, no_audio: bool):
    codec = detect_video_codec(str(input_file))
    temp_output = input_file.with_name(f"temp_h264_{input_file.name}")

    if codec == "h264":
        cmd = [
            FFMPEG_PATH, "-y", "-i", str(input_file),
            "-c:v", "copy",
            "-movflags", "+faststart"
        ]
        if no_audio:
            cmd.append("-an")
        else:
            cmd.extend(["-c:a", "copy"])
    else:
        cmd = [
            FFMPEG_PATH, "-y", "-i", str(input_file),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "19",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart"
        ]
        if no_audio:
            cmd.append("-an")
        else:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.append(str(temp_output))
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode == 0 and temp_output.exists() and temp_output.stat().st_size > 0:
        input_file.unlink(missing_ok=True)
        temp_output.rename(input_file)
    else:
        temp_output.unlink(missing_ok=True)

@app.post("/api/info")
def get_video_info(req: VideoInfoRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp link video Facebook")

    ydl_opts = get_ydl_base_opts()
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        err_msg = str(e)
        if "Private video" in err_msg or "login" in err_msg.lower():
            raise HTTPException(status_code=400, detail="Video này ở chế độ riêng tư hoặc yêu cầu đăng nhập Facebook")
        raise HTTPException(status_code=400, detail=f"Không thể đọc video: {err_msg}")

    if not info:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin video")

    formats = info.get("formats", [])
    has_2k = False
    has_1080 = False
    has_720 = False
    has_sd = False

    for f in formats:
        h = f.get("height")
        if h:
            if h >= 1440:
                has_2k = True
            elif h >= 1080:
                has_1080 = True
            elif h >= 720:
                has_720 = True
            elif h >= 360:
                has_sd = True

    available_options = []
    if has_2k:
        available_options.append({"id": "1440", "label": "🌟 Siêu nét 2K (1440p)", "badge": "2K Ultra HD", "is_best": True})
    if has_1080:
        available_options.append({"id": "1080", "label": "💎 Full HD (1080p)", "badge": "1080p", "is_best": not has_2k})
    if has_720:
        available_options.append({"id": "720", "label": "⚡ Chuẩn HD (720p)", "badge": "720p", "is_best": False})
    if has_sd:
        available_options.append({"id": "480", "label": "📱 Tiêu chuẩn (SD)", "badge": "SD", "is_best": False})
    
    available_options.insert(0, {
        "id": "best",
        "label": f"🚀 Tốt nhất ({'2K' if has_2k else ('1080p' if has_1080 else 'HD')})",
        "badge": "Khuyên dùng",
        "is_best": True
    })

    duration_sec = info.get("duration") or 0
    duration_str = f"{int(duration_sec // 60):02d}:{int(duration_sec % 60):02d}" if duration_sec else "N/A"

    raw_title = info.get("title") or "Video Facebook"
    # Cắt ngắn tiêu đề nếu quá dài để hiển thị gọn gàng
    clean_title = (raw_title[:60] + "...") if len(raw_title) > 60 else raw_title

    return {
        "title": clean_title,
        "thumbnail": info.get("thumbnail"),
        "uploader": info.get("uploader") or info.get("channel") or "Facebook Creator",
        "duration": duration_str,
        "duration_seconds": duration_sec,
        "views": info.get("view_count"),
        "options": available_options,
        "max_resolution": "2K" if has_2k else ("1080p" if has_1080 else "HD/SD")
    }

def run_download_job(job_id: str, url: str, quality: str, no_audio: bool):
    jobs[job_id]["status"] = "processing"
    jobs[job_id]["progress"] = 5
    jobs[job_id]["message"] = "Đang kết nối Facebook & chuẩn bị luồng dữ liệu 2K..."

    def progress_hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            percent = int((downloaded / total * 80)) if total > 0 else 40
            speed = d.get("_speed_str") or ""
            jobs[job_id]["progress"] = max(10, min(percent, 80))
            jobs[job_id]["message"] = f"Đang tải video 2K: {jobs[job_id]['progress']}% ({speed})"
        elif d["status"] == "finished":
            jobs[job_id]["progress"] = 85
            jobs[job_id]["message"] = "Đang tối ưu chuẩn H.264 tương thích iPhone..."

    ydl_opts = get_ydl_base_opts()
    ydl_opts["progress_hooks"] = [progress_hook]

    if no_audio:
        if quality == "best" or quality == "1440":
            format_str = "bestvideo[height<=1440][vcodec^=avc1]/bestvideo[height<=1440]/bestvideo/best"
        elif quality.isdigit():
            target_h = int(quality)
            format_str = f"bestvideo[height<={target_h}][vcodec^=avc1]/bestvideo[height<={target_h}]/bestvideo/best"
        else:
            format_str = "bestvideo[vcodec^=avc1]/bestvideo/best"
    else:
        if quality == "best" or quality == "1440":
            format_str = "bestvideo[height<=1440]+bestaudio/bestvideo+bestaudio/best"
        elif quality.isdigit():
            target_h = int(quality)
            format_str = f"bestvideo[height<={target_h}]+bestaudio/bestvideo+bestaudio/best"
        else:
            format_str = "bestvideo+bestaudio/best"

    ydl_opts["format"] = format_str
    ydl_opts["merge_output_format"] = "mp4"

    out_template = str(DOWNLOAD_DIR / f"{job_id}.%(ext)s")
    ydl_opts["outtmpl"] = out_template

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)

        matched_files = list(DOWNLOAD_DIR.glob(f"{job_id}.*"))
        if not matched_files:
            raise Exception("Không tìm thấy file sau khi tải xong.")

        final_file = matched_files[0]
        jobs[job_id]["progress"] = 90
        jobs[job_id]["message"] = "Đang chuyển định dạng H.264 tương thích iPhone..."

        convert_to_phone_friendly_h264(final_file, no_audio=no_audio)

        jobs[job_id]["status"] = "completed"
        jobs[job_id]["progress"] = 100
        jobs[job_id]["message"] = "Hoàn tất! Video 2K chuẩn H.264 sẵn sàng lưu."
        jobs[job_id]["file_path"] = str(final_file)
        
        # TÊN FILE NGẮN GỌN, CHUYÊN NGHIỆP, KHÔNG CHỨA BÀI VIẾT DÀI
        clean_name = f"FB_Video_2K_{job_id[:6]}.mp4"
        jobs[job_id]["file_name"] = clean_name
        jobs[job_id]["file_size"] = final_file.stat().st_size
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["message"] = f"Lỗi: {str(e)}"

@app.post("/api/download")
def start_download(req: DownloadRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Thiếu link video Facebook")

    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {
        "status": "queued",
        "progress": 0,
        "message": "Đang xếp hàng tải...",
        "file_path": None,
        "file_name": None,
        "file_size": 0,
    }

    thread = threading.Thread(
        target=run_download_job,
        args=(job_id, url, req.quality or "best", req.no_audio if req.no_audio is not None else True),
        daemon=True
    )
    thread.start()

    return {"job_id": job_id}

@app.get("/api/progress/{job_id}")
def check_progress(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ tải này")
    return job

@app.get("/api/get-file/{job_id}")
def get_file(job_id: str):
    job = jobs.get(job_id)
    if not job or job.get("status") != "completed":
        raise HTTPException(status_code=404, detail="File chưa sẵn sàng hoặc đã hết hạn")

    file_path = Path(job["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File không tồn tại trên hệ thống")

    filename = job.get("file_name") or f"FB_Video_{job_id[:6]}.mp4"

    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type="video/mp4"
    )

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/api/network-info")
def get_network_info():
    local_ip = get_local_ip()
    port = int(os.environ.get("PORT", 8000))
    mobile_url = f"http://{local_ip}:{port}"
    return {
        "local_ip": local_ip,
        "port": port,
        "mobile_url": mobile_url
    }

app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    print(f"Server starting on http://0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, access_log=False)
