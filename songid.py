# -*- coding: utf-8 -*-
"""آهنگ‌یاب تایپینو: شناختن آهنگ از فایل صوتی/ویدیویی، صدای کامپیوتر، میکروفون یا لینک.

شناسایی با سرویس رایگان Shazam (کتابخانهٔ متن‌باز shazamio)؛ دانلود نسخهٔ کامل با دانلودر خود تایپینو (yt-dlp).
"""
import asyncio
import io
import os
import re
import subprocess
import tempfile
import traceback
import urllib.parse
import urllib.request
import wave

import core
from core import log

SR = 16000
SEG = 12          # seconds per recognition try


def proxy_for(cfg):
    """aiohttp needs an explicit http proxy: the downloader's proxy setting, else Windows' system proxy."""
    p = (cfg.get("yt_proxy") or "").strip()
    if p.startswith("http"):
        return p
    try:
        sysp = urllib.request.getproxies()
        p = sysp.get("https") or sysp.get("http") or ""
        if p and not p.startswith("http"):
            p = "http://" + p
        return p if p.startswith("http") else None
    except Exception:
        return None


def load_file(path):
    """Any audio or video file -> float32 mono 16 kHz (PyAV, bundled with the app)."""
    from faster_whisper import decode_audio
    return decode_audio(path, sampling_rate=SR)


def _wav_bytes(audio):
    import numpy as np
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)
    return buf.getvalue()


def _windows(n):
    """Start offsets (in samples) to try: the whole clip if short, else spread over the audio."""
    seg = SEG * SR
    if n <= seg * 1.6:
        return [0]
    starts = [int(n * f) for f in (0.3, 0.5, 0.1, 0.7, 0.0, 0.85)]
    out = []
    for s in starts:
        s = max(0, min(s, n - seg))
        if all(abs(s - o) > seg // 2 for o in out):
            out.append(s)
    return out


def _parse(track):
    sections = track.get("sections") or []
    meta = {}
    for sec in sections:
        for m in sec.get("metadata") or []:
            meta[m.get("title", "")] = m.get("text", "")
    links = {}
    for opt in (track.get("hub") or {}).get("options") or []:
        for a in opt.get("actions") or []:
            u = a.get("uri") or ""
            if u.startswith("http") and "apple" in u and "apple" not in links:
                links["apple"] = u
    for prov in (track.get("hub") or {}).get("providers") or []:
        for a in prov.get("actions") or []:
            u = a.get("uri") or ""
            name = (prov.get("type") or "").lower()
            if u.startswith("spotify:search:"):
                u = "https://open.spotify.com/search/" + urllib.parse.quote(urllib.parse.unquote(u.split(":", 2)[2]))
            if u.startswith("http") and name and name not in links:
                links[name] = u
    title = track.get("title") or ""
    artist = track.get("subtitle") or ""
    q = f"{artist} - {title}".strip(" -")
    links["youtube"] = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
    return {
        "title": title, "artist": artist,
        "cover": (track.get("images") or {}).get("coverarthq") or (track.get("images") or {}).get("coverart") or "",
        "album": meta.get("Album", ""), "year": meta.get("Released", ""), "label": meta.get("Label", ""),
        "genre": ((track.get("genres") or {}).get("primary") or ""),
        "shazam": track.get("url") or "", "links": links, "query": q,
    }


def recognize(audio, cfg, progress=None):
    """Returns a song dict, or None when nothing matched. Raises on network errors."""
    from shazamio import Shazam
    n = len(audio)
    if n < SR * 3:
        raise ValueError("صدا خیلی کوتاه است؛ دست‌کم ۵ ثانیه لازم است")
    proxy = proxy_for(cfg)
    wins = _windows(n)
    last_err = None

    async def run():
        nonlocal last_err
        shazam = Shazam(language="en-US", endpoint_country="US")
        for i, s in enumerate(wins):
            if progress:
                progress(i + 1, len(wins))
            chunk = audio[s:s + SEG * SR] if len(wins) > 1 else audio[:SEG * 2 * SR]
            try:
                r = await shazam.recognize(_wav_bytes(chunk), proxy=proxy)
            except Exception as e:
                last_err = e
                log(f"shazam try {i}: {e!r}")
                continue
            if r.get("track"):
                return r["track"]
        return None

    loop = asyncio.new_event_loop()
    try:
        track = loop.run_until_complete(run())
    finally:
        loop.close()
    if track:
        return _parse(track)
    if last_err is not None:
        raise RuntimeError("اتصال به سرویس شناسایی برقرار نشد؛ اینترنت یا فیلترشکن را چک کن")
    return None


# ---------------------------------------------------------------- capture
def record_system(seconds=12):
    """Record what is playing on the PC (WASAPI loopback of the default speakers)."""
    import numpy as np
    import soundcard as sc
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    rate = 48000
    with mic.recorder(samplerate=rate, channels=2) as rec:
        data = rec.record(numframes=int(rate * seconds))
    mono = data.mean(axis=1).astype("float32")
    m = int(len(mono) * SR / rate)
    return np.interp(np.linspace(0, len(mono) - 1, m), np.arange(len(mono)), mono).astype("float32")


def record_mic(seconds=12, mic_name=""):
    import time
    rec = core.Recorder()
    rec.start(mic_name)
    time.sleep(seconds)
    return rec.stop()


def audio_from_link(url, cfg):
    """A 45-second piece of a video/song link (YouTube etc.) via the downloader's yt-dlp."""
    import ytdl
    if not ytdl.tools_ready():
        raise RuntimeError("برای لینک، اول از بخش «دانلودر یوتیوب» ابزارهای دانلود را نصب کن")
    start = 0
    m = re.search(r"[?&#]t=(\d+)", url)
    if m:
        start = int(m.group(1))
    tmp = tempfile.mkdtemp(prefix="typino-song-")
    out = os.path.join(tmp, "clip.%(ext)s")
    args = ytdl._base_args(cfg) + ["-f", "ba/b", "--download-sections", f"*{start}-{start + 45}",
                                   "-o", out, url]
    p = subprocess.run(args, capture_output=True, env=ytdl._env(), creationflags=ytdl.NO_WINDOW, timeout=180)
    files = [os.path.join(tmp, f) for f in os.listdir(tmp)]
    if p.returncode != 0 or not files:
        raise RuntimeError(ytdl._clean_err(p.stderr.decode("utf-8", "replace") + p.stdout.decode("utf-8", "replace")))
    try:
        return load_file(files[0])
    finally:
        for f in files:
            try:
                os.remove(f)
            except Exception:
                pass


def default_music_folder():
    home = os.path.expanduser("~")
    for d in (os.path.join(home, "Music"), os.path.join(home, "Downloads"), home):
        if os.path.isdir(d):
            return d
    return home
