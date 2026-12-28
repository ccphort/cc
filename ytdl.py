# -*- coding: utf-8 -*-
"""دانلودر یوتیوب تایپینو — موتور: yt-dlp (+ ffmpeg و deno)، همه رایگان و متن‌باز.

ابزارها داخل برنامه نصب می‌شوند (در %LOCALAPPDATA%\\SedaNevis\\tools) و در خود برنامه بسته‌بندی نشده‌اند.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import urllib.request
import zipfile

import core
from core import log

TOOLS = [
    # (key, title, url, kind)
    ("yt-dlp", "yt-dlp (موتور دانلود)",
     "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe", "exe"),
    ("ffmpeg", "ffmpeg (یکی‌کردن تصویر و صدا)",
     "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip",
     "ffmpeg-zip"),
    ("deno", "deno (لازم برای یوتیوب)",
     "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip", "deno-zip"),
]

QUALITIES = ["2160", "1440", "1080", "720", "480", "360", "audio"]
QUALITY_TEXT = {"2160": "4K (2160p)", "1440": "2K (1440p)", "1080": "1080p (Full HD)", "720": "720p (HD)",
                "480": "480p", "360": "360p", "240": "240p", "144": "144p", "audio": "فقط صدا (MP3)",
                "best": "بهترین کیفیت موجود"}

YT_RE = re.compile(r"(https?://)?(www\.|m\.|music\.)?(youtube\.com/(watch\?[^\s]*v=|shorts/|live/|embed/)|"
                   r"youtu\.be/)[A-Za-z0-9_\-]{6,}[^\s]*", re.I)

NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def tools_dir():
    root = os.environ.get("LOCALAPPDATA") or core.data_dir()
    d = os.path.join(root, core.APP_NAME, "tools")
    os.makedirs(d, exist_ok=True)
    return d


def ytdlp_path():
    return os.path.join(tools_dir(), "yt-dlp.exe" if os.name == "nt" else "yt-dlp")


def ffmpeg_dir():
    return os.path.join(tools_dir(), "ffmpeg")


def deno_path():
    return os.path.join(tools_dir(), "deno.exe" if os.name == "nt" else "deno")


def tool_ok(key):
    if key == "yt-dlp":
        return os.path.isfile(ytdlp_path())
    if key == "ffmpeg":
        return os.path.isfile(os.path.join(ffmpeg_dir(), "ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    if key == "deno":
        return os.path.isfile(deno_path())
    return False


def tools_ready():
    return all(tool_ok(k) for k, *_ in TOOLS)


def find_url(text):
    m = YT_RE.search(text or "")
    if not m:
        return None
    u = m.group(0)
    return u if u.lower().startswith("http") else "https://" + u


def default_folder():
    home = os.path.expanduser("~")
    for d in (os.path.join(home, "Videos"), os.path.join(home, "Downloads"), home):
        if os.path.isdir(d):
            return d
    return home


def _open(url, start=0):
    req = urllib.request.Request(url, headers={"User-Agent": f"{core.APP_NAME}/{core.VERSION}"})
    if start:
        req.add_header("Range", f"bytes={start}-")
    return urllib.request.urlopen(req, timeout=60)


class ToolsInstaller:
    """Downloads the missing tools (resumable), unpacks them. on_progress(done, total, speed, title)."""

    def __init__(self, on_progress, on_done, force=()):
        self.on_progress, self.on_done = on_progress, on_done
        self.force = set(force)
        self.cancel = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.cancel.set()

    def _run(self):
        try:
            todo = [t for t in TOOLS if t[0] in self.force or not tool_ok(t[0])]
            sizes = []
            for key, title, url, kind in todo:
                try:
                    r = urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={
                        "User-Agent": f"{core.APP_NAME}/{core.VERSION}"}), timeout=30)
                    sizes.append(int(r.headers.get("Content-Length") or 0))
                except Exception:
                    sizes.append(0)
            total = sum(sizes)
            done_before = 0
            t0 = time.time()
            for (key, title, url, kind), size in zip(todo, sizes):
                part = os.path.join(tools_dir(), "." + key + ".partial")
                have = os.path.getsize(part) if os.path.exists(part) else 0
                if size and have > size:
                    os.remove(part)
                    have = 0
                for attempt in range(6):
                    try:
                        if not size or have < size:
                            with _open(url, have) as r:
                                mode = "ab" if (have and r.status == 206) else "wb"
                                if mode == "wb":
                                    have = 0
                                if not size:
                                    size = have + int(r.headers.get("Content-Length") or 0)
                                    total += size
                                with open(part, mode) as out:
                                    while True:
                                        if self.cancel.is_set():
                                            raise core.DownloadCancelled()
                                        chunk = r.read(256 * 1024)
                                        if not chunk:
                                            break
                                        out.write(chunk)
                                        have += len(chunk)
                                        dt = time.time() - t0
                                        self.on_progress(done_before + have, max(total, done_before + have),
                                                         (done_before + have) / dt if dt > 0.5 else 0, title)
                        if not size or have >= size:
                            break
                    except core.DownloadCancelled:
                        raise
                    except Exception as e:
                        log(f"tool {key} retry {attempt}: {e}")
                        if self.cancel.wait(min(30, 2 ** attempt)):
                            raise core.DownloadCancelled()
                        have = os.path.getsize(part) if os.path.exists(part) else 0
                else:
                    raise RuntimeError(f"{title} دانلود نشد")
                self._install(key, kind, part)
                done_before += size or have
            self.on_done(True, "")
        except core.DownloadCancelled:
            self.on_done(False, "cancelled")
        except Exception as e:
            log(traceback.format_exc())
            self.on_done(False, str(e))

    def _install(self, key, kind, part):
        if kind == "exe":
            os.replace(part, ytdlp_path())
            return
        with zipfile.ZipFile(part) as z:
            if kind == "deno-zip":
                name = next(n for n in z.namelist() if n.lower().endswith(("deno.exe", "/deno")) or n == "deno")
                with z.open(name) as src, open(deno_path() + ".tmp", "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(deno_path() + ".tmp", deno_path())
            else:   # ffmpeg shared build: <root>/bin/*.exe + *.dll
                tmp = ffmpeg_dir() + ".tmp"
                shutil.rmtree(tmp, ignore_errors=True)
                os.makedirs(tmp)
                for n in z.namelist():
                    base = os.path.basename(n)
                    if "/bin/" in n and base and not base.lower().startswith("ffplay"):
                        with z.open(n) as src, open(os.path.join(tmp, base), "wb") as dst:
                            shutil.copyfileobj(src, dst)
                shutil.rmtree(ffmpeg_dir(), ignore_errors=True)
                os.replace(tmp, ffmpeg_dir())
        os.remove(part)


# ---------------------------------------------------------------- yt-dlp runner
def _base_args(cfg):
    a = [ytdlp_path(), "--no-playlist", "--no-warnings", "--encoding", "utf-8",
         "--ffmpeg-location", ffmpeg_dir(), "--js-runtimes", "deno:" + deno_path()]
    if cfg.get("yt_proxy"):
        a += ["--proxy", cfg["yt_proxy"]]
    if cfg.get("yt_cookies_browser"):
        a += ["--cookies-from-browser", cfg["yt_cookies_browser"]]
    return a


def _env():
    e = dict(os.environ)
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONUTF8"] = "1"
    return e


def _clean_err(text):
    lines = [l for l in (text or "").splitlines() if "ERROR" in l] or (text or "").strip().splitlines()[-3:]
    msg = " ".join(lines)[-400:]
    low = msg.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return "یوتیوب گفت «ثابت کن ربات نیستی». فیلترشکن را عوض کن یا در تنظیمات دانلودر، کوکی مرورگر را روشن کن."
    if "private video" in low:
        return "این ویدیو خصوصی است."
    if "unavailable" in low:
        return "این ویدیو در دسترس نیست."
    if "unable to download" in low or "timed out" in low or "connection" in low or "urlopen" in low:
        return "اتصال به یوتیوب برقرار نشد؛ فیلترشکن را چک کن."
    return msg or "خطای ناشناخته"


def probe(url, cfg):
    """Video info: dict(title, duration, uploader, thumbnail, qualities=[(key, label, approx_bytes)])."""
    p = subprocess.run(_base_args(cfg) + ["-J", url], capture_output=True, env=_env(),
                       creationflags=NO_WINDOW, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(_clean_err(p.stderr.decode("utf-8", "replace")))
    info = json.loads(p.stdout.decode("utf-8", "replace"))
    fmts = info.get("formats") or []
    audio_best = max([f.get("filesize") or f.get("filesize_approx") or 0 for f in fmts
                      if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")] or [0])
    heights = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        size = f.get("filesize") or f.get("filesize_approx") or 0
        for std in (2160, 1440, 1080, 720, 480, 360, 240, 144):
            if h >= std * 0.9:
                key = str(std)
                heights[key] = max(heights.get(key, 0), size + (audio_best if f.get("acodec") == "none" else 0))
                break
    q = [(k, QUALITY_TEXT[k], heights[k]) for k in sorted(heights, key=int, reverse=True)]
    q.append(("audio", QUALITY_TEXT["audio"], audio_best))
    return {"title": info.get("title") or url, "duration": info.get("duration") or 0,
            "uploader": info.get("uploader") or info.get("channel") or "",
            "thumbnail": info.get("thumbnail") or "", "id": info.get("id") or "", "qualities": q,
            "url": info.get("webpage_url") or url}


def fetch_bytes(url, timeout=20):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
                                    timeout=timeout) as r:
            return r.read()
    except Exception:
        return b""


PROG_RE = re.compile(r"^\[P\]\s*([\d.]+)%\|([^|]*)\|([^|]*)\|(.*)$")


class Download:
    """One download job. Callbacks run on a worker thread:
    on_progress(percent, speed_text, eta_text, stage) and on_done(ok, path_or_error)."""

    def __init__(self, url, quality, folder, cfg, on_progress, on_done):
        self.url, self.quality, self.folder, self.cfg = url, quality, folder, cfg
        self.on_progress, self.on_done = on_progress, on_done
        self.proc = None
        self.cancelled = False
        self.path = ""

    def args(self):
        a = _base_args(self.cfg) + ["--newline", "--progress", "--no-mtime", "--windows-filenames",
                                    "--progress-template",
                                    "download:[P]%(progress._percent_str)s|%(progress._speed_str)s|"
                                    "%(progress._eta_str)s|%(info.format_id)s",
                                    "--print", "post_process:[M]",
                                    "--print", "after_move:[F]%(filepath)s",
                                    "-P", self.folder, "-o", "%(title).150B.%(ext)s"]
        q = self.quality
        if q == "audio":
            a += ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
        else:
            res = "" if q == "best" else f"res:{q},"
            a += ["-f", "bv*+ba/b", "-S", f"{res}vcodec:avc1,acodec:m4a", "--merge-output-format", "mp4"]
        if self.cfg.get("yt_embed", True):
            a += ["--embed-metadata"]
        return a + [self.url]

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self):
        self.cancelled = True
        try:
            if self.proc and self.proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                                   capture_output=True, creationflags=NO_WINDOW)
                else:
                    self.proc.kill()
        except Exception:
            log(traceback.format_exc())

    def _run(self):
        os.makedirs(self.folder, exist_ok=True)
        tail = []
        stage_n = 0
        last_fid = None
        try:
            self.proc = subprocess.Popen(self.args(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         env=_env(), creationflags=NO_WINDOW)
            for raw in self.proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                m = PROG_RE.match(line)
                if m:
                    pct = float(m.group(1))
                    fid = m.group(4).strip()
                    if fid != last_fid:
                        last_fid = fid
                        stage_n += 1
                    if self.quality == "audio":
                        stage = "دانلود صدا"
                    else:
                        stage = "دانلود صدا" if stage_n >= 2 else "دانلود تصویر"
                    self.on_progress(pct, m.group(2).strip(), m.group(3).strip(), stage)
                    continue
                if line.startswith("[F]"):
                    self.path = line[3:].strip()
                    continue
                if line.startswith("[M]"):
                    self.on_progress(100.0, "", "", "ساختن MP3" if self.quality == "audio" else "آماده‌سازی فایل")
                    continue
                tail = (tail + [line])[-15:]
            rc = self.proc.wait()
            if self.cancelled:
                self.on_done(False, "cancelled")
            elif rc == 0:
                self.on_done(True, self.path)
            else:
                log("yt-dlp failed:\n" + "\n".join(tail))
                self.on_done(False, _clean_err("\n".join(tail)))
        except Exception as e:
            log(traceback.format_exc())
            self.on_done(False, "cancelled" if self.cancelled else str(e))


def update_ytdlp(done):
    """Run yt-dlp -U in a thread; done(ok, message)."""
    def work():
        try:
            p = subprocess.run([ytdlp_path(), "-U"], capture_output=True, env=_env(),
                               creationflags=NO_WINDOW, timeout=300)
            out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
            log("yt-dlp -U: " + out[-500:])
            done(p.returncode == 0, "به‌روز است" if "up to date" in out.lower() else "به‌روز شد")
        except Exception as e:
            done(False, str(e))
    threading.Thread(target=work, daemon=True).start()


def ytdlp_version():
    try:
        p = subprocess.run([ytdlp_path(), "--version"], capture_output=True, creationflags=NO_WINDOW, timeout=30)
        return p.stdout.decode().strip()
    except Exception:
        return ""
