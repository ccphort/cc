# -*- coding: utf-8 -*-
"""مبدل فایل تایپینو: عکس، صدا، ویدیو و PDF را به هم تبدیل می‌کند؛ همه آفلاین و رایگان.
موتورها: Pillow (+ pillow-heif برای HEIC)، pypdfium2 و pypdf برای PDF، ffmpeg برای صدا و ویدیو،
و مدل گفتار تایپینو برای «متن» و «زیرنویس SRT» از صدا و ویدیو. فایل اصلی هیچ‌وقت دست نمی‌خورد."""
import os
import re
import subprocess
import sys
import time

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico", ".heic", ".heif", ".avif", ".jfif"}
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac", ".wma", ".amr", ".oga"}
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv", ".3gp", ".ts", ".m4v", ".mpg", ".mpeg"}
PDF_EXT = {".pdf"}

# target key -> (label, kinds it applies to)
TARGETS = {
    "jpg": ("JPG", {"image", "pdf"}), "png": ("PNG", {"image", "pdf"}), "webp": ("WEBP", {"image"}),
    "ico": ("ICO (آیکون)", {"image"}), "bmp": ("BMP", {"image"}), "tiff": ("TIFF", {"image"}),
    "pdf": ("PDF", {"image"}), "pdf_one": ("همه در یک PDF", {"image", "pdf"}),
    "mp3": ("MP3", {"audio", "video"}), "m4a": ("M4A", {"audio", "video"}), "wav": ("WAV", {"audio", "video"}),
    "ogg": ("OGG", {"audio", "video"}), "flac": ("FLAC", {"audio", "video"}),
    "mp4": ("MP4", {"video"}), "mkv": ("MKV", {"video"}), "webm": ("WEBM", {"video"}), "gif": ("GIF متحرک", {"video"}),
    "mp4_small": ("MP4 کم‌حجم (فشرده)", {"video"}),
    "txt": ("متن (TXT)", {"audio", "video", "pdf"}), "srt": ("زیرنویس (SRT)", {"audio", "video"}),
}
TARGET_ORDER = ["jpg", "png", "webp", "ico", "bmp", "tiff", "pdf", "pdf_one", "mp3", "m4a", "wav", "ogg", "flac",
                "mp4", "mp4_small", "mkv", "webm", "gif", "txt", "srt"]


class Cancelled(Exception):
    pass


def kind_of(path):
    e = os.path.splitext(path)[1].lower()
    if e in IMAGE_EXT:
        return "image"
    if e in AUDIO_EXT:
        return "audio"
    if e in VIDEO_EXT:
        return "video"
    if e in PDF_EXT:
        return "pdf"
    return None


def targets_for(paths):
    """Targets that fit every given file (in display order)."""
    kinds = {kind_of(p) for p in paths} - {None}
    if not kinds:
        return []
    return [t for t in TARGET_ORDER if kinds <= TARGETS[t][1]]


def needs_ffmpeg(paths, target):
    return any(kind_of(p) in ("audio", "video") for p in paths)


def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"


def out_path(src, ext, folder=None, suffix=""):
    folder = folder or os.path.dirname(src)
    name = os.path.splitext(os.path.basename(src))[0] + suffix
    return unique_path(os.path.join(folder, name + "." + ext))


# ---------------------------------------------------------------- images
def _open_image(path):
    from PIL import Image
    if os.path.splitext(path)[1].lower() in (".heic", ".heif", ".avif"):
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except Exception:
            pass
    im = Image.open(path)
    try:
        from PIL import ImageOps
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    return im


def _resize(im, scale):
    if scale and scale != 100:
        w, h = im.size
        from PIL import Image
        im = im.resize((max(1, w * scale // 100), max(1, h * scale // 100)), Image.LANCZOS)
    return im


def _flatten(im):
    from PIL import Image
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def convert_image(src, target, dst, scale=100, quality=88):
    im = _resize(_open_image(src), scale)
    if target == "jpg":
        _flatten(im).save(dst, "JPEG", quality=quality, optimize=True, progressive=True)
    elif target == "png":
        (im if im.mode in ("RGB", "RGBA", "L", "LA", "P") else im.convert("RGBA")).save(dst, "PNG", optimize=True)
    elif target == "webp":
        im.convert("RGBA" if "A" in im.mode else "RGB").save(dst, "WEBP", quality=quality, method=5)
    elif target == "ico":
        im.convert("RGBA").save(dst, "ICO", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    elif target == "bmp":
        _flatten(im).save(dst, "BMP")
    elif target == "tiff":
        im.save(dst, "TIFF", compression="tiff_lzw")
    elif target == "pdf":
        _flatten(im).save(dst, "PDF", resolution=150)
    return dst


def images_to_pdf(srcs, dst, scale=100):
    pages = [_flatten(_resize(_open_image(s), scale)) for s in srcs]
    pages[0].save(dst, "PDF", resolution=150, save_all=True, append_images=pages[1:])
    return dst


# ---------------------------------------------------------------- pdf
def pdf_to_images(src, target, folder, scale=100, quality=88, progress=None, cancel=None):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(src)
    n = len(doc)
    base = os.path.splitext(os.path.basename(src))[0]
    sub = unique_path(os.path.join(folder, base + " - صفحه‌ها"))
    os.makedirs(sub, exist_ok=True)
    zoom = 2.0 * (scale / 100)          # 144 dpi at 100%
    for i in range(n):
        if cancel and cancel():
            raise Cancelled()
        img = doc[i].render(scale=zoom).to_pil()
        p = os.path.join(sub, f"{base} - {i + 1:03d}.{ 'jpg' if target == 'jpg' else 'png'}")
        if target == "jpg":
            img.convert("RGB").save(p, "JPEG", quality=quality)
        else:
            img.save(p, "PNG")
        if progress:
            progress((i + 1) / n)
    doc.close()
    return sub


def pdf_text(src, dst):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(src)
    parts = []
    for i in range(len(doc)):
        tp = doc[i].get_textpage()
        parts.append(tp.get_text_range())
        tp.close()
    doc.close()
    with open(dst, "w", encoding="utf-8-sig") as f:
        f.write("\n\n".join(p.strip() for p in parts))
    return dst


def merge_pdfs(srcs, dst):
    from pypdf import PdfWriter
    w = PdfWriter()
    for s in srcs:
        w.append(s)
    with open(dst, "wb") as f:
        w.write(f)
    w.close()
    return dst


# ---------------------------------------------------------------- ffmpeg
def ffmpeg_exe():
    import ytdl
    return os.path.join(ytdl.ffmpeg_dir(), "ffmpeg.exe" if os.name == "nt" else "ffmpeg")


def ffmpeg_ok():
    return os.path.isfile(ffmpeg_exe())


def _popen_kw():
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000      # CREATE_NO_WINDOW
    return kw


def duration(src):
    try:
        p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", src], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", **_popen_kw())
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", p.stderr)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


AV_ARGS = {
    "mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-vn", "-c:a", "aac", "-b:a", "192k"],
    "wav": ["-vn", "-c:a", "pcm_s16le"],
    "ogg": ["-vn", "-c:a", "libvorbis", "-q:a", "5"],
    "flac": ["-vn", "-c:a", "flac"],
    "mp4": ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart"],
    "mp4_small": ["-c:v", "libx264", "-preset", "medium", "-crf", "28", "-vf", "scale='min(1280,iw)':-2",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart"],
    "mkv": ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "33", "-b:v", "0", "-row-mt", "1", "-c:a", "libopus", "-b:a", "128k"],
    "gif": ["-vf", "fps=10,scale='if(gt(iw,ih),min(480,iw),-2)':'if(gt(iw,ih),-2,min(480,ih))':flags=lanczos,"
            "split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
            "-an"],
}


def convert_av(src, target, dst, progress=None, cancel=None):
    total = duration(src) or 0
    cmd = [ffmpeg_exe(), "-hide_banner", "-y", "-i", src] + AV_ARGS[target] + ["-progress", "pipe:1", "-nostats", dst]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", **_popen_kw())
    err_tail = []
    import threading

    def read_err():
        for line in p.stderr:
            err_tail.append(line)
            del err_tail[:-15]
    threading.Thread(target=read_err, daemon=True).start()
    for line in p.stdout:
        if cancel and cancel():
            p.kill()
            p.wait()
            try:
                os.remove(dst)
            except Exception:
                pass
            raise Cancelled()
        if line.startswith("out_time_ms=") and total and progress:
            try:
                progress(min(0.999, int(line.split("=")[1]) / 1e6 / total))
            except ValueError:
                pass
    p.wait()
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + "".join(err_tail[-3:]).strip()[-300:])
    return dst


def decode_16k(src):
    """Any audio/video -> float32 mono 16 kHz numpy array (through ffmpeg)."""
    import numpy as np
    p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "-"], capture_output=True, **_popen_kw())
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError("صدای فایل خوانده نشد")
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


# ---------------------------------------------------------------- speech -> text / subtitles
def split_speech(audio, sr=16000, max_len=24.0, min_len=1.0):
    """Cut long audio at quiet moments into pieces of at most max_len seconds: [(start, end), ...] in seconds."""
    import numpy as np
    hop = int(sr * 0.05)
    n = len(audio) // hop
    if n == 0:
        return []
    frames = audio[: n * hop].reshape(n, hop)
    energy = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    thr = max(np.percentile(energy, 20) * 2.5, 0.006)
    voiced = energy > thr
    segs, i = [], 0
    while i < n:
        while i < n and not voiced[i]:
            i += 1
        if i >= n:
            break
        start = i
        last_voice = i
        quiet = 0
        while i < n:
            if voiced[i]:
                last_voice, quiet = i, 0
            else:
                quiet += 1
            dur = (i - start) * 0.05
            if quiet >= 12 or (dur >= max_len * 0.6 and quiet >= 4) or dur >= max_len:
                break
            i += 1
        end = last_voice + 1
        if (end - start) * 0.05 >= 0.3:
            segs.append((max(0.0, start * 0.05 - 0.15), min(len(audio) / sr, end * 0.05 + 0.2)))
        i = max(i, end) + 1
    # glue tiny pieces to their neighbour
    out = []
    for s, e in segs:
        if out and (e - s < min_len or s - out[-1][1] < 0.25) and e - out[-1][0] <= max_len:
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return out


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def wrap_line(text, width=42):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    if len(lines) > 2:
        half = (len(words) + 1) // 2
        lines = [" ".join(words[:half]), " ".join(words[half:])]
    return "\n".join(lines)


def transcribe_file(src, dst, fmt, transcribe, progress=None, cancel=None, sr=16000):
    """transcribe(audio_np) -> text. Writes TXT or SRT; returns dst."""
    audio = decode_16k(src)
    segs = split_speech(audio, sr)
    entries = []
    for k, (s, e) in enumerate(segs):
        if cancel and cancel():
            raise Cancelled()
        text = (transcribe(audio[int(s * sr):int(e * sr)]) or "").strip()
        if text:
            entries.append((s, e, text))
        if progress:
            progress((k + 1) / max(1, len(segs)))
    if fmt == "srt":
        with open(dst, "w", encoding="utf-8-sig") as f:
            for i, (s, e, t) in enumerate(entries, 1):
                f.write(f"{i}\n{srt_time(s)} --> {srt_time(e)}\n{wrap_line(t)}\n\n")
    else:
        paras, cur, last_end = [], [], 0.0
        for s, e, t in entries:
            if cur and s - last_end > 2.0:
                paras.append(" ".join(cur))
                cur = []
            cur.append(t)
            last_end = e
        if cur:
            paras.append(" ".join(cur))
        with open(dst, "w", encoding="utf-8-sig") as f:
            f.write("\n\n".join(paras) + "\n")
    return dst


# ---------------------------------------------------------------- one job
def run_job(paths, target, folder=None, scale=100, quality=88, transcribe=None, on_file=None, cancel=None):
    """Convert files one by one. on_file(index, state, value) with state in progress|done|error.
    Returns list of output paths (or folders)."""
    outs = []
    if target == "pdf_one":
        try:
            first = paths[0]
            dst = out_path(first, "pdf", folder, " - همه" if len(paths) > 1 else "")
            if all(kind_of(p) == "pdf" for p in paths):
                merge_pdfs(paths, dst)
            elif all(kind_of(p) == "image" for p in paths):
                images_to_pdf(paths, dst, scale)
            else:
                raise RuntimeError("برای یکی کردن، همه باید عکس یا همه PDF باشند")
            for i in range(len(paths)):
                on_file and on_file(i, "done", dst)
            return [dst]
        except Exception as e:
            for i in range(len(paths)):
                on_file and on_file(i, "error", str(e))
            return []
    for i, src in enumerate(paths):
        if cancel and cancel():
            break
        k = kind_of(src)
        prog = (lambda v, i=i: on_file and on_file(i, "progress", v))
        try:
            if k == "image":
                ext = {"tiff": "tif"}.get(target, target)
                dst = convert_image(src, target, out_path(src, ext, folder), scale, quality)
            elif k == "pdf" and target in ("jpg", "png"):
                dst = pdf_to_images(src, target, folder or os.path.dirname(src), scale, quality, prog, cancel)
            elif k == "pdf" and target == "txt":
                dst = pdf_text(src, out_path(src, "txt", folder))
            elif k in ("audio", "video") and target in ("txt", "srt"):
                if not transcribe:
                    raise RuntimeError("اول یک مدل گفتار نصب و بارگذاری کن")
                dst = transcribe_file(src, out_path(src, target, folder), target, transcribe, prog, cancel)
            elif k in ("audio", "video"):
                ext = "mp4" if target == "mp4_small" else target
                suffix = " - کم‌حجم" if target == "mp4_small" else ""
                if os.path.splitext(src)[1].lower() == "." + ext and not suffix:
                    suffix = " - تبدیل‌شده"
                dst = convert_av(src, target, out_path(src, ext, folder, suffix), prog, cancel)
            else:
                raise RuntimeError("این تبدیل برای این نوع فایل نیست")
            outs.append(dst)
            on_file and on_file(i, "done", dst)
        except Cancelled:
            on_file and on_file(i, "error", "لغو شد")
            break
        except Exception as e:
            on_file and on_file(i, "error", str(e)[:200])
    return outs
