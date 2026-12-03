import os
import time
import uuid
import threading
import hashlib
import re
import socket
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List

import imageio_ffmpeg
import yt_dlp
from fastapi import FastAPI, HTTPException, UploadFile, File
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

app = FastAPI(title="FB Video Downloader 2K & Music Remix")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory trackers & caches
jobs: Dict[str, Dict[str, Any]] = {}
music_search_cache: Dict[str, Dict[str, Any]] = {}
resolved_audio_cache: Dict[str, Dict[str, Any]] = {}

MOOD_PRESETS: Dict[str, Dict[str, str]] = {
    "trend": {
        "label": "🔥 Hot Trend TikTok",
        "query": "nhac tiktok trend hot remix",
    },
    "chill": {
        "label": "🌿 Chill / Thủy Sinh",
        "query": "nhac lofi chill khong loi thu gian",
    },
    "piano": {
        "label": "🎹 Piano Nhẹ Nhàng",
        "query": "piano chill khong loi thu gian",
    },
    "remix": {
        "label": "⚡ Remix / Sôi Động",
        "query": "nhac remix tiktok cuc manh",
    },
    "cinematic": {
        "label": "🎬 Cinematic / Du Lịch",
        "query": "cinematic ambient chill beat",
    },
    "sad": {
        "label": "💔 Nhạc Buồn Tâm Trạng",
        "query": "nhac buon lofi tam trang",
    },
}

MOOD_KEYWORDS: List[tuple] = [
    ("chill", ["thủy sinh", "thuy sinh", "aquarium", "bể cá", "be ca", "hồ cá", "ho ca", "bonsai", "cây", "cay", "decor", "cảnh", "thiên nhiên", "chill", "hoàng hôn", "mưa", "cà phê", "coffee", "cá cảnh", "san hô", "téP", "lũa"]),
    ("remix", ["biến hình", "bien hinh", "xe", "moto", "supercar", "gym", "workout", "dance", "nhảy", "quẩy", "remix", "vinahouse", "gaming", "highlight"]),
    ("cinematic", ["du lịch", "du lich", "travel", "flycam", "drone", "review", "kiến trúc", "nhà đẹp", "resort", "cắm trại", "camping", "phong cảnh"]),
    ("sad", ["buồn", "buon", "tâm trạng", "tam trang", "cô đơn", "kỷ niệm", "chia tay", "một mình", "khóc"]),
    ("piano", ["piano", "thư giãn", "thu gian", "ngủ", "thiền", "yoga", "học bài", "study"]),
]


class VideoInfoRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    quality: Optional[str] = "best"
    no_audio: Optional[bool] = True
    music_url: Optional[str] = None
    music_title: Optional[str] = None
    music_upload_id: Optional[str] = None
    music_start: Optional[float] = 0.0
    music_volume: Optional[float] = 1.0
    orig_volume: Optional[float] = 0.0
    fade_out: Optional[bool] = True
    auto_pick_music: Optional[bool] = False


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


threading.Thread(target=periodic_cleanup, daemon=True).start()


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


def get_ydl_base_opts() -> Dict[str, Any]:
    opts: Dict[str, Any] = {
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


def format_duration(sec: Optional[float]) -> str:
    if not sec or sec <= 0:
        return "N/A"
    sec_int = int(sec)
    return f"{sec_int // 60:02d}:{sec_int % 60:02d}"


def suggest_music_mood(title: str, description: str = "", uploader: str = "") -> Dict[str, str]:
    text = f"{title} {description} {uploader}".lower()
    for mood, keywords in MOOD_KEYWORDS:
        matched = [kw for kw in keywords if kw in text]
        if matched:
            return {
                "mood": mood,
                "label": MOOD_PRESETS[mood]["label"],
                "reason": f"Hợp với nội dung video ({', '.join(matched[:2])})",
            }
    return {
        "mood": "trend",
        "label": MOOD_PRESETS["trend"]["label"],
        "reason": "Gợi ý nhạc Hot Trend đang thịnh hành",
    }


def probe_media_info(filepath: str) -> Dict[str, Any]:
    """Đọc codec, thời lượng và kiểm tra xem file có stream âm thanh hay không."""
    info = {"codec": "unknown", "duration": 0.0, "has_audio": False}
    try:
        cmd = [FFMPEG_PATH, "-i", filepath]
        res = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        for line in res.stderr.split("\n"):
            if "Duration:" in line:
                m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", line)
                if m:
                    h, mins, secs = float(m.group(1)), float(m.group(2)), float(m.group(3))
                    info["duration"] = h * 3600 + mins * 60 + secs
            if "Video:" in line:
                low = line.lower()
                if "h264" in low or "avc1" in low:
                    info["codec"] = "h264"
                elif "vp9" in low or "vp09" in low:
                    info["codec"] = "vp9"
                elif "av01" in low or "av1" in low:
                    info["codec"] = "av1"
                elif "hevc" in low or "h265" in low:
                    info["codec"] = "h265"
            if "Audio:" in line:
                info["has_audio"] = True
    except Exception:
        pass
    return info


def convert_to_phone_friendly_h264(input_file: Path, keep_audio: bool):
    """Chuẩn hóa video sang H.264 (yuv420p) + faststart để iPhone/Android/Zalo phát mượt 100%."""
    media = probe_media_info(str(input_file))
    codec = media["codec"]
    temp_output = input_file.with_name(f"temp_h264_{input_file.name}")

    if codec == "h264":
        cmd = [FFMPEG_PATH, "-y", "-i", str(input_file), "-c:v", "copy", "-movflags", "+faststart"]
        if keep_audio and media["has_audio"]:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")
    else:
        cmd = [
            FFMPEG_PATH, "-y", "-i", str(input_file),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
        ]
        if keep_audio and media["has_audio"]:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")

    cmd.append(str(temp_output))
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode == 0 and temp_output.exists() and temp_output.stat().st_size > 0:
        input_file.unlink(missing_ok=True)
        temp_output.rename(input_file)
    else:
        temp_output.unlink(missing_ok=True)


def search_soundcloud_tracks(query: str, limit: int = 12) -> List[Dict[str, Any]]:
    cache_key = f"{query.strip().lower()}:{limit}"
    cached = music_search_cache.get(cache_key)
    if cached and time.time() - cached["ts"] < 600:
        return cached["items"]

    ydl_opts = get_ydl_base_opts()
    ydl_opts["extract_flat"] = True

    items: List[Dict[str, Any]] = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        res = ydl.extract_info(f"scsearch{limit}:{query}", download=False)
        for idx, entry in enumerate(res.get("entries") or []):
            track_url = entry.get("webpage_url") or entry.get("url")
            if not track_url:
                continue
            dur = float(entry.get("duration") or 0)
            items.append({
                "id": f"sc_{idx}_{hashlib.md5(track_url.encode()).hexdigest()[:8]}",
                "title": entry.get("title") or "Nhạc nền không tên",
                "uploader": entry.get("uploader") or "SoundCloud",
                "duration": dur,
                "duration_str": format_duration(dur),
                "url": track_url,
                "is_short": 12 <= dur <= 480,
            })

    # Ưu tiên các bài có độ dài vừa phải (12s - 8 phút) lên đầu
    items.sort(key=lambda x: (not x["is_short"], x["duration"] if x["duration"] > 0 else 99999))
    music_search_cache[cache_key] = {"ts": time.time(), "items": items}
    return items


def resolve_audio_stream(music_url: str) -> Dict[str, Any]:
    """Lấy link stream trực tiếp và thông tin bài nhạc từ SoundCloud/TikTok/Facebook/YouTube."""
    cached = resolved_audio_cache.get(music_url)
    if cached and time.time() - cached["ts"] < 300:
        return cached["data"]

    ydl_opts = get_ydl_base_opts()
    ydl_opts["format"] = "bestaudio/best"
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(music_url, download=False)
        if "entries" in info and info["entries"]:
            info = info["entries"][0]

    data = {
        "title": info.get("title") or "Nhạc nền",
        "stream_url": info.get("url"),
        "duration": float(info.get("duration") or 0),
        "http_headers": info.get("http_headers") or {},
        "is_direct_http": bool(info.get("url")) and ".m3u8" not in (info.get("url") or ""),
    }
    resolved_audio_cache[music_url] = {"ts": time.time(), "data": data}
    return data


def prepare_music_clip(
    job_id: str,
    target_duration: float,
    music_url: Optional[str] = None,
    music_upload_id: Optional[str] = None,
    start_sec: float = 0.0,
) -> Path:
    """Tải và cắt đoạn nhạc (tối ưu chỉ tải đúng đoạn cần thiết, không tải cả mix 1 tiếng)."""
    out_clip = DOWNLOAD_DIR / f"{job_id}_music_clip.m4a"
    clip_dur = max(10.0, target_duration + 3.0) if target_duration > 0 else 60.0
    safe_start = max(0.0, start_sec)

    if music_upload_id:
        matches = list(DOWNLOAD_DIR.glob(f"upload_{music_upload_id}.*"))
        if not matches:
            raise Exception("File nhạc tải lên không tồn tại hoặc đã hết hạn.")
        src_file = matches[0]
        cmd = [
            FFMPEG_PATH, "-y",
            "-ss", str(safe_start),
            "-i", str(src_file),
            "-t", str(clip_dur),
            "-vn", "-c:a", "aac", "-b:a", "192k",
            str(out_clip),
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0 or not out_clip.exists():
            raise Exception("Không thể xử lý file nhạc bạn tải lên.")
        return out_clip

    if not music_url:
        raise Exception("Chưa chọn bài nhạc hoặc link nhạc.")

    # Thử cắt trực tiếp từ stream URL trước (tiết kiệm băng thông & cực nhanh cho track dài)
    try:
        info = resolve_audio_stream(music_url)
        stream_url = info.get("stream_url")
        if stream_url and info.get("is_direct_http"):
            # Nếu bài ngắn hơn start_sec thì reset start_sec về 0
            if info["duration"] > 0 and safe_start >= info["duration"] - 2:
                safe_start = 0.0
            cmd = [
                FFMPEG_PATH, "-y",
                "-ss", str(safe_start),
                "-i", stream_url,
                "-t", str(clip_dur),
                "-vn", "-c:a", "aac", "-b:a", "192k",
                str(out_clip),
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
            if res.returncode == 0 and out_clip.exists() and out_clip.stat().st_size > 1000:
                return out_clip
    except Exception:
        pass

    # Fallback (TikTok, Facebook Reels, HLS m3u8...): dùng yt-dlp tải audio rồi cắt bằng ffmpeg
    raw_audio_tpl = str(DOWNLOAD_DIR / f"{job_id}_raw_audio.%(ext)s")
    ydl_opts = get_ydl_base_opts()
    ydl_opts["format"] = "bestaudio/best"
    ydl_opts["outtmpl"] = raw_audio_tpl
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(music_url, download=True)

    raw_matches = list(DOWNLOAD_DIR.glob(f"{job_id}_raw_audio.*"))
    if not raw_matches:
        raise Exception("Không thể tải âm thanh từ đường link nhạc này.")

    raw_audio = raw_matches[0]
    audio_info = probe_media_info(str(raw_audio))
    if audio_info["duration"] > 0 and safe_start >= audio_info["duration"] - 2:
        safe_start = 0.0

    cmd = [
        FFMPEG_PATH, "-y",
        "-ss", str(safe_start),
        "-i", str(raw_audio),
        "-t", str(clip_dur),
        "-vn", "-c:a", "aac", "-b:a", "192k",
        str(out_clip),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    raw_audio.unlink(missing_ok=True)

    if res.returncode != 0 or not out_clip.exists():
        raise Exception("Không thể trích xuất đoạn nhạc từ link đã chọn.")
    return out_clip


def mux_video_and_music(
    video_file: Path,
    music_clip: Path,
    output_file: Path,
    video_duration: float,
    music_volume: float = 1.0,
    orig_volume: float = 0.0,
    fade_out: bool = True,
):
    """Ghép video H.264 với nhạc mới (tự lặp nếu nhạc ngắn, cắt vừa video & fade out mượt)."""
    v_info = probe_media_info(str(video_file))
    dur = video_duration if video_duration > 0 else v_info["duration"]
    has_orig_audio = v_info["has_audio"] and orig_volume > 0.01

    fade_filter = ""
    if fade_out and dur > 4.0:
        fade_start = max(0.5, dur - 1.5)
        fade_filter = f",afade=t=out:st={fade_start:.2f}:d=1.5"

    if has_orig_audio:
        filter_complex = (
            f"[0:a]volume={orig_volume:.2f}[a0];"
            f"[1:a]volume={music_volume:.2f}{fade_filter}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", str(video_file),
            "-stream_loop", "-1", "-i", str(music_clip),
            "-filter_complex", filter_complex,
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(output_file),
        ]
    else:
        af = f"volume={music_volume:.2f}{fade_filter}"
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", str(video_file),
            "-stream_loop", "-1", "-i", str(music_clip),
            "-map", "0:v:0", "-map", "1:a:0",
            "-af", af,
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(output_file),
        ]

    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode != 0 or not output_file.exists():
        err = res.stderr.decode(errors="ignore")[-400:]
        raise Exception(f"Lỗi khi ghép nhạc vào video: {err}")


@app.post("/api/info")
def get_video_info(req: VideoInfoRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp link video")

    ydl_opts = get_ydl_base_opts()
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        err_msg = str(e)
        if "Private video" in err_msg or "login" in err_msg.lower():
            raise HTTPException(status_code=400, detail="Video này ở chế độ riêng tư hoặc yêu cầu đăng nhập")
        raise HTTPException(status_code=400, detail=f"Không thể đọc video: {err_msg}")

    if not info:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin video")

    formats = info.get("formats", [])
    has_2k = any((f.get("height") or 0) >= 1440 for f in formats)
    has_1080 = any(1080 <= (f.get("height") or 0) < 1440 for f in formats)
    has_720 = any(720 <= (f.get("height") or 0) < 1080 for f in formats)
    has_sd = any(360 <= (f.get("height") or 0) < 720 for f in formats)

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
        "is_best": True,
    })

    duration_sec = float(info.get("duration") or 0)
    raw_title = info.get("title") or "Video"
    clean_title = (raw_title[:65] + "...") if len(raw_title) > 65 else raw_title
    uploader = info.get("uploader") or info.get("channel") or "Creator"
    description = info.get("description") or ""
    mood_suggestion = suggest_music_mood(raw_title, description, uploader)

    return {
        "title": clean_title,
        "thumbnail": info.get("thumbnail"),
        "uploader": uploader,
        "duration": format_duration(duration_sec),
        "duration_seconds": duration_sec,
        "views": info.get("view_count"),
        "options": available_options,
        "max_resolution": "2K" if has_2k else ("1080p" if has_1080 else "HD/SD"),
        "suggested_mood": mood_suggestion,
    }


@app.get("/api/music/trending")
def get_trending_music(mood: Optional[str] = "trend", q: Optional[str] = None):
    if q and q.strip():
        query = q.strip()
        label = f"Kết quả tìm: {query}"
    else:
        preset = MOOD_PRESETS.get(mood or "trend", MOOD_PRESETS["trend"])
        query = preset["query"]
        label = preset["label"]

    try:
        tracks = search_soundcloud_tracks(query, limit=12)
        return {
            "label": label,
            "mood": mood,
            "presets": [{"id": k, "label": v["label"]} for k, v in MOOD_PRESETS.items()],
            "tracks": tracks[:8],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể tìm nhạc: {str(e)}")


@app.get("/api/music/preview")
def preview_music_track(url: str):
    """Tạo đoạn nghe thử 25 giây để người dùng nghe nhanh bài hát trên điện thoại."""
    url = url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Thiếu link nhạc")

    url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
    preview_path = DOWNLOAD_DIR / f"audprev_{url_hash}.m4a"
    if not preview_path.exists():
        try:
            temp_clip = prepare_music_clip(f"prev_{url_hash}", target_duration=22.0, music_url=url, start_sec=15.0)
            temp_clip.rename(preview_path)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Không nghe thử được bài này: {str(e)}")

    return FileResponse(path=str(preview_path), media_type="audio/mp4")


@app.post("/api/music/upload")
async def upload_music(file: UploadFile = File(...)):
    ext = Path(file.filename or "audio.mp3").suffix.lower()
    if ext not in [".mp3", ".m4a", ".wav", ".aac", ".ogg", ".flac", ".mp4"]:
        ext = ".mp3"
    music_id = uuid.uuid4().hex[:10]
    save_path = DOWNLOAD_DIR / f"upload_{music_id}{ext}"
    content = await file.read()
    if len(content) > 40 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File nhạc tối đa 40MB")
    save_path.write_bytes(content)
    return {"music_id": music_id, "filename": file.filename}


def get_or_download_base_video(job_id: str, url: str, quality: str, keep_orig_audio: bool) -> Path:
    """Tải video 2K và chuẩn hóa sang H.264 (có cache để đổi nhạc siêu nhanh trong 2 giây)."""
    cache_key = hashlib.md5(f"{url}|{quality}|{keep_orig_audio}".encode()).hexdigest()[:12]
    cached_video = DOWNLOAD_DIR / f"vcache_{cache_key}.mp4"

    if cached_video.exists() and cached_video.stat().st_size > 10000:
        jobs[job_id]["progress"] = 60
        jobs[job_id]["message"] = "Đã dùng video 2K lưu sẵn — đang ghép nhạc mới cực nhanh..."
        return cached_video

    def progress_hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            percent = int((downloaded / total * 45)) if total > 0 else 25
            speed = d.get("_speed_str") or ""
            jobs[job_id]["progress"] = max(10, min(percent, 55))
            jobs[job_id]["message"] = f"Đang tải video 2K: {jobs[job_id]['progress']}% ({speed})"
        elif d["status"] == "finished":
            jobs[job_id]["progress"] = 60
            jobs[job_id]["message"] = "Đang chuẩn hóa hình ảnh H.264 cho iPhone/Android..."

    ydl_opts = get_ydl_base_opts()
    ydl_opts["progress_hooks"] = [progress_hook]

    if keep_orig_audio:
        if quality in ("best", "1440"):
            format_str = "bestvideo[height<=1440]+bestaudio/bestvideo+bestaudio/best"
        elif quality.isdigit():
            format_str = f"bestvideo[height<={int(quality)}]+bestaudio/bestvideo+bestaudio/best"
        else:
            format_str = "bestvideo+bestaudio/best"
    else:
        if quality in ("best", "1440"):
            format_str = "bestvideo[height<=1440][vcodec^=avc1]/bestvideo[height<=1440]/bestvideo/best"
        elif quality.isdigit():
            h = int(quality)
            format_str = f"bestvideo[height<={h}][vcodec^=avc1]/bestvideo[height<={h}]/bestvideo/best"
        else:
            format_str = "bestvideo[vcodec^=avc1]/bestvideo/best"

    ydl_opts["format"] = format_str
    ydl_opts["merge_output_format"] = "mp4"
    ydl_opts["outtmpl"] = str(DOWNLOAD_DIR / f"raw_{cache_key}.%(ext)s")

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(url, download=True)

    raw_files = list(DOWNLOAD_DIR.glob(f"raw_{cache_key}.*"))
    if not raw_files:
        raise Exception("Không tìm thấy video sau khi tải xong.")

    raw_file = raw_files[0]
    convert_to_phone_friendly_h264(raw_file, keep_audio=keep_orig_audio)
    raw_file.rename(cached_video)
    return cached_video


def run_download_job(job_id: str, req: DownloadRequest):
    url = req.url.strip()
    quality = req.quality or "best"
    has_music_request = bool(req.music_url or req.music_upload_id or req.auto_pick_music)
    keep_orig_audio = (not req.no_audio) or ((req.orig_volume or 0.0) > 0.01)

    jobs[job_id]["status"] = "processing"
    jobs[job_id]["progress"] = 5
    jobs[job_id]["message"] = "Đang kết nối & chuẩn bị video 2K..."

    try:
        base_video = get_or_download_base_video(job_id, url, quality, keep_orig_audio)
        v_info = probe_media_info(str(base_video))
        video_dur = v_info["duration"]

        final_file = DOWNLOAD_DIR / f"final_{job_id}.mp4"
        chosen_music_title = req.music_title or ""

        if has_music_request:
            music_url = req.music_url
            if req.auto_pick_music and not music_url and not req.music_upload_id:
                jobs[job_id]["progress"] = 68
                jobs[job_id]["message"] = "Đang tự động tìm nhạc trend hợp với video..."
                tracks = search_soundcloud_tracks(MOOD_PRESETS["trend"]["query"], limit=8)
                if not tracks:
                    raise Exception("Không tìm được bài nhạc tự động, hãy chọn 1 bài trong danh sách.")
                music_url = tracks[0]["url"]
                chosen_music_title = tracks[0]["title"]

            jobs[job_id]["progress"] = 75
            jobs[job_id]["message"] = "Đang tải đoạn nhạc & cắt khớp độ dài video..."
            music_clip = prepare_music_clip(
                job_id=job_id,
                target_duration=video_dur,
                music_url=music_url,
                music_upload_id=req.music_upload_id,
                start_sec=req.music_start or 0.0,
            )

            jobs[job_id]["progress"] = 88
            jobs[job_id]["message"] = "Đang ghép nhạc vào video 2K (chuẩn iPhone/Zalo)..."
            mux_video_and_music(
                video_file=base_video,
                music_clip=music_clip,
                output_file=final_file,
                video_duration=video_dur,
                music_volume=req.music_volume if req.music_volume is not None else 1.0,
                orig_volume=req.orig_volume if keep_orig_audio else 0.0,
                fade_out=req.fade_out if req.fade_out is not None else True,
            )
            music_clip.unlink(missing_ok=True)
            clean_name = f"FB_2K_NhacTrend_{job_id[:6]}.mp4"
        else:
            shutil.copy2(base_video, final_file)
            clean_name = f"FB_Video_2K_{job_id[:6]}.mp4"

        jobs[job_id]["status"] = "completed"
        jobs[job_id]["progress"] = 100
        jobs[job_id]["message"] = "Hoàn tất! Bạn có thể xem trước và tải về máy."
        jobs[job_id]["file_path"] = str(final_file)
        jobs[job_id]["file_name"] = clean_name
        jobs[job_id]["file_size"] = final_file.stat().st_size
        jobs[job_id]["has_music"] = has_music_request
        jobs[job_id]["music_title"] = chosen_music_title
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["message"] = f"Lỗi: {str(e)}"


@app.post("/api/download")
def start_download(req: DownloadRequest):
    if not req.url.strip():
        raise HTTPException(status_code=400, detail="Thiếu link video")

    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {
        "status": "queued",
        "progress": 0,
        "message": "Đang xếp hàng xử lý...",
        "file_path": None,
        "file_name": None,
        "file_size": 0,
        "has_music": False,
        "music_title": "",
    }

    threading.Thread(target=run_download_job, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/progress/{job_id}")
def check_progress(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ này")
    return job


@app.get("/api/preview/{job_id}")
def preview_video(job_id: str):
    """Phát trực tiếp trong trình duyệt điện thoại (Hỗ trợ Range 206 cho iPhone Safari)."""
    job = jobs.get(job_id)
    if not job or job.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Video xem trước chưa sẵn sàng")

    file_path = Path(job["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File không tồn tại trên hệ thống")

    return FileResponse(path=str(file_path), media_type="video/mp4")


@app.get("/api/get-file/{job_id}")
def get_file(job_id: str):
    job = jobs.get(job_id)
    if not job or job.get("status") != "completed":
        raise HTTPException(status_code=404, detail="File chưa sẵn sàng hoặc đã hết hạn")

    file_path = Path(job["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File không tồn tại trên hệ thống")

    filename = job.get("file_name") or f"FB_Video_{job_id[:6]}.mp4"
    return FileResponse(path=str(file_path), filename=filename, media_type="video/mp4")


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/network-info")
def get_network_info():
    local_ip = get_local_ip()
    port = int(os.environ.get("PORT", 8000))
    return {"local_ip": local_ip, "port": port, "mobile_url": f"http://{local_ip}:{port}"}


app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    print(f"Server starting on http://0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, access_log=False)
