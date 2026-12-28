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
import time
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
    starts = [int(n * f) for f in (0.3, 0.55, 0.1, 0.8)]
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


SHAZAM_URL = ("https://amp.shazam.com/discovery/v5/en-US/US/iphone/-/tag/{u1}/{u2}?sync=true&webv3=true"
              "&sampling=true&connected=&shazamapiversion=v3&sharehub=true&hubv5minorversion=v5.1&hidelb=true&video=v3")
SHAZAM_HEADERS = {"X-Shazam-Platform": "IPHONE", "X-Shazam-AppVersion": "14.1.0", "Accept": "*/*",
                  "Accept-Language": "en-US", "Content-Type": "application/json",
                  "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 5.0.2; VS980 4G Build/LRX22G)"}
_TRANSPORT = {"ok": None}      # the way of connecting that worked last


def _transports(cfg):
    """Ways to reach Shazam, best guess first: Windows/app proxy, direct, then curl (handles socks proxies)."""
    out = []
    p = (cfg.get("yt_proxy") or "").strip()
    sysp = {}
    try:
        sysp = urllib.request.getproxies()
    except Exception:
        pass
    if p.startswith("http"):
        out.append(("urllib", {"http": p, "https": p}))
    if sysp.get("https") or sysp.get("http"):
        out.append(("urllib", sysp))
    out.append(("urllib", {}))
    for cp in [p] + [v for v in (sysp.get("socks"), sysp.get("https"), sysp.get("http")) if v]:
        if cp:
            if "://" not in cp:
                cp = ("socks5h://" if cp == sysp.get("socks") else "http://") + cp
            out.append(("curl", cp.replace("socks5://", "socks5h://")))
    out.append(("curl", ""))
    seen, uniq = set(), []
    for t in out:
        k = repr(t)
        if k not in seen:
            seen.add(k)
            uniq.append(t)
    if _TRANSPORT["ok"] in uniq:
        uniq.remove(_TRANSPORT["ok"])
        uniq.insert(0, _TRANSPORT["ok"])
    return uniq


class RateLimited(Exception):
    pass


def _post_one(kind, arg, url, body):
    import json
    import urllib.error
    if kind == "urllib":
        opener = urllib.request.build_opener(urllib.request.ProxyHandler(arg))
        req = urllib.request.Request(url, data=body, headers=SHAZAM_HEADERS, method="POST")
        try:
            with opener.open(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimited()
            raise
    cmd = ["curl", "-sS", "--max-time", "25", "-w", "\n%{http_code}", "-X", "POST", url, "--data-binary", "@-"]
    for k, v in SHAZAM_HEADERS.items():
        cmd += ["-H", f"{k}: {v}"]
    if arg:
        cmd += ["--proxy", arg]
    p = subprocess.run(cmd, input=body, capture_output=True, timeout=40,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0:
        raise OSError(p.stderr.decode("utf-8", "replace").strip()[:200] or f"curl exit {p.returncode}")
    out, _, code = p.stdout.decode("utf-8", "replace").rpartition("\n")
    if code.strip() == "429":
        raise RateLimited()
    if not code.strip().startswith("2"):
        raise OSError(f"HTTP {code.strip()}")
    return json.loads(out)


def shazam_post(payload, cfg):
    """Send one signature to Shazam, trying each way of connecting until one answers."""
    import json
    import uuid
    url = SHAZAM_URL.format(u1=str(uuid.uuid4()).upper(), u2=str(uuid.uuid4()).upper())
    body = json.dumps(payload).encode()
    errors = []
    for t in _transports(cfg):
        try:
            r = _post_one(t[0], t[1], url, body)
            if _TRANSPORT["ok"] != t:
                log(f"shazam transport ok: {t[0]} {t[1] if t[0] == 'curl' else list(t[1].values())[:1]}")
            _TRANSPORT["ok"] = t
            return r
        except RateLimited:
            _TRANSPORT["ok"] = t          # the connection works; Shazam only asks us to slow down
            raise
        except Exception as e:
            errors.append(f"{t[0]}:{e!r}"[:160])
    log("shazam: all transports failed: " + " | ".join(errors))
    raise ConnectionError(errors[-1] if errors else "no transport")


def recognize(audio, cfg, progress=None):
    """Returns a song dict, or None when nothing matched. Raises on network errors."""
    n = len(audio)
    if n < SR * 3:
        raise ValueError("صدا خیلی کوتاه است؛ دست‌کم ۵ ثانیه لازم است")
    proxy = proxy_for(cfg)
    wins = _windows(n)
    last_err = None

    async def run():
        nonlocal last_err
        from shazamio_core import Recognizer
        rec = Recognizer(segment_duration_seconds=SEG)
        t_end = time.time() + 75          # never keep the user waiting much more than a minute

        async def ask(chunk):
            if time.time() > t_end:
                raise TimeoutError("time budget")
            sig = await rec.recognize_bytes(value=_wav_bytes(chunk), options=None)
            payload = {"timezone": sig.timezone, "signature": {"uri": sig.signature.uri,
                                                               "samplems": sig.signature.samples},
                       "timestamp": sig.timestamp, "context": {}, "geolocation": {}}
            await asyncio.sleep(1.5)        # be gentle: rapid-fire requests get rate-limited (HTTP 429)
            for wait in (4, 10, None):
                try:
                    return await asyncio.get_running_loop().run_in_executor(None, shazam_post, payload, cfg)
                except RateLimited:
                    if wait is None or time.time() + wait > t_end:
                        raise
                    log(f"shazam rate-limited, waiting {wait}s")
                    await asyncio.sleep(wait)
        for i, s in enumerate(wins):
            if progress:
                progress(i + 1, len(wins))
            chunk = audio[s:s + SEG * SR] if len(wins) > 1 else audio[:SEG * 2 * SR]
            try:
                r = await ask(chunk)
            except Exception as e:
                if time.time() > t_end:
                    return None
                last_err = e
                log(f"shazam try {i}: {e!r}")
                if isinstance(e, (RateLimited, ConnectionError)):
                    return None       # no point hammering it
                continue
            if r.get("track"):
                return r["track"]
        # Instagram/TikTok edits are often sped up or slowed down: undo the speed change and try again
        import numpy as np
        base = audio[wins[0]:wins[0] + SEG * SR] if len(wins) > 1 else audio[:SEG * 2 * SR]
        variants = (0.8, 1.25, 0.75, 1.2, 0.85, 1.1)   # 'slowed + reverb' and sped-up edits are everywhere on reels
        for k, f in enumerate(variants):
            if progress:
                progress(len(wins) + k + 1, len(wins) + len(variants))
            n2 = int(len(base) * f)          # slowing a sped-up clip by f restores the original
            if n2 < SR * 4:
                continue
            chunk = np.interp(np.linspace(0, len(base) - 1, n2), np.arange(len(base)), base).astype("float32")
            try:
                r = await ask(chunk[:SEG * SR])
            except Exception as e:
                if time.time() > t_end:
                    return None
                last_err = e
                if isinstance(e, (RateLimited, ConnectionError)):
                    return None
                continue
            if r.get("track"):
                r["track"]["_speed"] = f
                return r["track"]
        return None

    loop = asyncio.new_event_loop()
    try:
        track = loop.run_until_complete(run())
    finally:
        loop.close()
    if track:
        song = _parse(track)
        sp = track.get("_speed")
        if sp:
            song["note"] = "نسخهٔ " + ("تند‌شده (Speed up)" if sp > 1 else "کُندشده (Slowed)") + " این آهنگ بود"
        return song
    if isinstance(last_err, RateLimited):
        raise RuntimeError("شزم چند دقیقه‌ای درخواست‌ها را محدود کرده (تعداد زیاد در زمان کم)؛ کمی بعد دوباره امتحان کن.")
    if last_err is not None:
        raise RuntimeError("اتصال به سرویس شناسایی (Shazam) برقرار نشد؛ اگر فیلترشکن روشن است، حالت آن را "
                           "روی «پروکسی سیستم» یا «تونل/TUN» بگذار، یا آدرس پروکسی را در تنظیمات دانلودر بنویس.")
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


def link_info(url, cfg):
    """Metadata of a video/reel link (YouTube, Instagram, TikTok, SoundCloud...). The song is often named here."""
    import json
    import ytdl
    if not ytdl.tools_ready():
        return {}
    for cookie in ytdl.cookie_attempts(cfg):
        p = subprocess.run(ytdl._base_args(cfg, cookie) + ["-J", url], capture_output=True, env=ytdl._env(),
                           creationflags=ytdl.NO_WINDOW, timeout=120)
        if p.returncode == 0:
            try:
                return json.loads(p.stdout.decode("utf-8", "replace"))
            except Exception:
                return {}
        if not ytdl._retryable(p.stderr.decode("utf-8", "replace")):
            break
    return {}


def song_from_info(info):
    """A song dict when the platform names the music (TikTok sound, YouTube 'Music in this video', ...)."""
    track = (info.get("track") or "").strip()
    artist = (info.get("artist") or ", ".join(info.get("artists") or []) or "").strip()
    if not track or track.lower().startswith("original sound") or "صدای اصلی" in track:
        return None
    q = f"{artist} - {track}".strip(" -")
    return {"title": track, "artist": artist or info.get("uploader", ""), "cover": info.get("thumbnail", ""),
            "album": info.get("album", ""), "year": str(info.get("release_year") or ""), "genre": "",
            "shazam": "", "query": q, "note": "اسم آهنگ از خود " + (info.get("extractor_key") or "لینک") + " خوانده شد",
            "links": {"youtube": "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)}}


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


# ================================================================ lyrics search (for Persian songs Shazam doesn't know)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_lyrics_tr = {"tr": None, "name": None}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fa,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace"), r.geturl()


def lyrics_model_names():
    """Models to try for sung words, in order: Telegram Persian (best on Persian songs), Telegram English+Persian,
    then Whisper (any language, e.g. English songs)."""
    inst = core.installed_models()
    order = [n for n in ("tg-fa", "tg-en-fa", "large-v3", "large-v3-turbo") if n in inst]
    order += [n for n in inst if n not in order and not core.is_tinyasr(n)]
    return order


def lyrics_model_name():
    names = lyrics_model_names()
    return names[0] if names else None


_lyrics_trs = {}


def _lyrics_with(name, a, engine_tr):
    if engine_tr is not None and engine_tr.name == name:
        tr = engine_tr
    else:
        if name not in _lyrics_trs:
            if len(_lyrics_trs) >= 2:          # keep memory in check
                _lyrics_trs.clear()
            t = core.Transcriber()
            t.load(name)
            _lyrics_trs[name] = t
        tr = _lyrics_trs[name]
    if tr.tiny:
        return core.clean_text(tr.transcribe(a, beam_size=5) or "", True)
    with tr.lock:
        segs, _ = tr.model.transcribe(a, language=None, task="transcribe", beam_size=5, vad_filter=False,
                                      condition_on_previous_text=False, without_timestamps=True,
                                      no_speech_threshold=0.9)
        text = " ".join(s.text for s in segs)
    return core.clean_text(text, True)


_HALLU = ("موسیقی", "موزیک", "زیرنویس", "ادامه دارد", "music", "Music")


def transcribe_lyrics(audio, engine_tr=None):
    """The sung words of a clip (Persian, English, ...). Tries the next model when one hears nothing."""
    import numpy as np
    names = lyrics_model_names()
    if not names:
        raise RuntimeError("برای جست‌وجو با شعر آهنگ، یک مدل گفتار (از صفحهٔ «مدل‌ها») لازم است")
    start = int(len(audio) * 0.25) if len(audio) > SR * 90 else 0     # skip long intros
    a = audio[start: start + SR * 60].astype("float32")
    peak = float(np.max(np.abs(a))) if len(a) else 0
    if peak > 0:
        a = a / peak * 0.9
    best = ""
    for name in names[:3]:
        try:
            text = _lyrics_with(name, a, engine_tr)
        except Exception as e:
            log(f"lyrics with {name} failed: {e!r}")
            continue
        log(f"lyrics [{name}]: {text}")
        if text.strip(" .") in _HALLU:
            text = ""
        if len(_words(text)) > len(_words(best)):
            best = text
        if len(_words(best)) >= 6:
            break
    return best


_STOP = set("و در به از که را با این آن یه یک تو من ما رو هم ای اون این‌ها دیگه چی ها می".split())


def _words(text, fold=True):
    t = core.clean_text(text or "", True).replace("\u200c", "")
    if fold:
        t = t.replace("آ", "ا")
    return [w for w in re.findall(r"\w+", t) if len(w) > 1]


def _queries(text):
    w = _words(text, fold=False)
    if not w:
        return []
    qs = [" ".join(w[:9])]
    step = 5
    for i in range(0, max(1, len(w) - step + 1), 4):
        q = " ".join(w[i:i + step])
        if q not in qs:
            qs.append(q)
    return qs[:5]


def search_musicfa(query):
    page, _ = _get("https://music-fa.com/search/" + urllib.parse.quote(query))
    out = []
    for m in re.finditer(r'<article class="mf_pst"(.*?)</article>', page, re.S):
        a = m.group(1)
        t = re.search(r'<h2><a title="([^"]*)"[^>]*href="([^"]+)"', a)
        if not t:
            continue
        cover = re.search(r"data-cover='([^']+)'", a)
        paras = " ".join(re.sub(r"<.*?>", " ", p) for p in re.findall(r"<p>(.*?)</p>", a, re.S))
        title = html_unescape(t.group(1)).replace("دانلود آهنگ", "").replace("دانلود", "").strip()
        out.append({"title": title, "page": t.group(2), "cover": cover.group(1) if cover else "",
                    "source": "موزیکفا", "text": html_unescape(paras), "kind": "musicfa"})
    return out


def search_soundcloud(query, cfg, n=5):
    """SoundCloud: where many remixes, covers and AI-made songs live."""
    import json
    import ytdl
    if not ytdl.tools_ready():
        return []
    p = subprocess.run(ytdl._base_args(cfg) + ["--flat-playlist", "-J", f"scsearch{n}:{query}"],
                       capture_output=True, env=ytdl._env(), creationflags=ytdl.NO_WINDOW, timeout=90)
    if p.returncode != 0:
        return []
    out = []
    for e in (json.loads(p.stdout.decode("utf-8", "replace")).get("entries") or []):
        page = e.get("webpage_url") or e.get("url")
        if not page:
            continue
        thumbs = e.get("thumbnails") or []
        out.append({"title": e.get("title") or "", "page": page, "cover": thumbs[-1]["url"] if thumbs else "",
                    "source": "ساوندکلاد" + (f" · {e['uploader']}" if e.get("uploader") else ""),
                    "text": (e.get("description") or "") + " " + (e.get("uploader") or ""), "kind": "soundcloud"})
    return out


def search_youtube(query, cfg, n=5):
    import json
    import ytdl
    if not ytdl.tools_ready():
        return []
    for cookie in ytdl.cookie_attempts(cfg):
        p = subprocess.run(ytdl._base_args(cfg, cookie) + ["--flat-playlist", "-J", f"ytsearch{n}:{query}"],
                           capture_output=True, env=ytdl._env(), creationflags=ytdl.NO_WINDOW, timeout=90)
        if p.returncode == 0:
            break
    else:
        return []
    out = []
    for e in (json.loads(p.stdout.decode("utf-8", "replace")).get("entries") or []):
        vid = e.get("id")
        if not vid:
            continue
        thumbs = e.get("thumbnails") or []
        out.append({"title": e.get("title") or "", "page": f"https://www.youtube.com/watch?v={vid}",
                    "cover": thumbs[-1]["url"] if thumbs else f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                    "source": "یوتیوب", "text": (e.get("description") or "") + " " + (e.get("channel") or ""),
                    "kind": "youtube", "duration": e.get("duration") or 0})
    return out


def html_unescape(s):
    import html
    return " ".join(html.unescape(s or "").split())


def _flat(text):
    """Letters only, no spaces/ZWNJ, unified letters: lets 'تبدار' match 'تب دارو'."""
    t = core.clean_text(text or "", True).replace("آ", "ا").replace("ة", "ه").replace("أ", "ا")
    return "".join(re.findall(r"\w", t)).lower()


def _fuzzy(heard, cand):
    """Characters of `heard` found in `cand` as runs of 5+ letters, scaled to about one point per word."""
    if not heard or not cand:
        return 0.0
    import difflib
    sm = difflib.SequenceMatcher(None, heard, cand, autojunk=False)
    got = sum(b.size for b in sm.get_matching_blocks() if b.size >= 5)
    return round(got / 5.0, 2)


def search_by_lyrics(text, cfg, progress=None):
    """Songs whose title/lyrics match `text` (sung words or a name), best first."""
    qs = _queries(text)
    if not qs:
        return []
    found = {}
    qwords = set(_words(text)) - _STOP

    heard_flat = _flat(text)

    def add(items, bonus):
        for it in items:
            key = it["page"]
            hay = set(_words(it["title"] + " " + it["text"]))
            # word overlap + how much of the sung text appears in the title/snippet (spacing/ASR-error tolerant)
            score = len(qwords & hay) + bonus + _fuzzy(heard_flat, _flat(it["title"] + " " + it["text"][:600]))
            if key in found:
                found[key]["score"] += 1
            else:
                it["score"] = score
                found[key] = it

    for i, q in enumerate(qs):
        if progress:
            progress(f"جست‌وجو در سایت‌های آهنگ... ({i + 1} از {len(qs)})")
        try:
            add(search_musicfa(q)[:8], 0.5 if i == 0 else 0)
        except Exception as e:
            log(f"musicfa search failed: {e!r}")
    if progress:
        progress("جست‌وجو در یوتیوب...")
    yt = []
    try:
        yt = search_youtube(qs[0], cfg)
    except Exception as e:
        log(f"youtube search failed: {e!r}")
    for rank, it in enumerate(yt):
        # YouTube searches descriptions, where uploaders paste the full lyrics: trust its order
        add([it], max(0.0, 3.0 - rank))
    if progress:
        progress("جست‌وجو در ساوندکلاد (ریمیکس‌ها و آهنگ‌های تازه)...")
    try:
        for rank, it in enumerate(search_soundcloud(qs[0], cfg)):
            add([it], max(0.0, 1.5 - 0.5 * rank))
    except Exception as e:
        log(f"soundcloud search failed: {e!r}")
    if yt:
        try:   # look the YouTube hit up on the Persian site too (direct MP3)
            name = " ".join(_words(re.split(r"[|(\[#]", yt[0]["title"])[0], fold=False)[:6])
            if name:
                add(search_musicfa(name)[:4], 0)
        except Exception as e:
            log(f"musicfa follow-up failed: {e!r}")
        top = set(_words(yt[0]["title"])) - _STOP
        for it in found.values():
            if it["kind"] == "musicfa" and len(top & set(_words(it["title"]))) >= 2:
                it["score"] += 3      # the same song on a Persian music site (direct MP3)
    res = sorted(found.values(), key=lambda r: -r["score"])
    return [r for r in res if r["score"] > 0][:8] or res[:5]


def musicfa_mp3(page_url):
    """Direct MP3 link (320 if there) from a music-fa song page."""
    page, _ = _get(page_url)
    links = sorted(set(re.findall(r"https?://[^\"' <>]+?\.mp3", page)))
    if not links:
        return None
    best = [l for l in links if "320" in l] or links
    return best[0].replace(" ", "%20")


# ================================================================ verification: does a candidate really contain the clip?
def _flux(x, hop=320, n=1024):
    """Spectral-flux onset envelope (20 ms frames) — the song's 'rhythm fingerprint', robust to noise/volume."""
    import numpy as np
    if len(x) < n * 2:
        return np.zeros(1, dtype="float32")
    frames = np.lib.stride_tricks.sliding_window_view(x.astype("float32"), n)[::hop] * np.hanning(n).astype("float32")
    S = np.log1p(np.abs(np.fft.rfft(frames, axis=1))[:, 2:200] * 10)
    d = np.maximum(0, np.diff(S, axis=0)).sum(1)
    d = d - np.convolve(d, np.ones(25) / 25, "same")
    return ((d - d.mean()) / (d.std() + 1e-9)).astype("float32")


def _xcorr(a, B, fB, N):
    import numpy as np
    c = np.fft.irfft(fB * np.conj(np.fft.rfft(a, N)), N)[: len(B) - len(a) + 1] / len(a)
    i = int(c.argmax())
    return float(c[i]), i


def verify_audio(clip, cand):
    """(score, offset_seconds, speed): ~0.8-1.0 when the clip is part of the candidate, <0.5 when not.
    Reels are often 'slowed + reverb' or sped up, so every playback speed from 0.70x to 1.40x is tried."""
    import numpy as np
    B = _flux(cand)
    clip = clip[: SR * 40]
    if len(B) < 100:
        return (0.0, 0.0, 1.0)
    N = 1 << (len(B) + int(len(clip) * 1.45 / 320) + 2).bit_length()
    fB = np.fft.rfft(B, N)

    def at(sp):
        c0 = clip if sp == 1.0 else np.interp(np.linspace(0, len(clip) - 1, int(len(clip) * sp)),
                                              np.arange(len(clip)), clip).astype("float32")
        A = _flux(c0)
        if len(A) < 50 or len(A) >= len(B):
            return (0.0, 0)
        return _xcorr(A, B, fB, N)

    best = (0.0, 0, 1.0)
    for sp in [round(x, 3) for x in np.arange(0.70, 1.401, 0.025)]:
        sc, i = at(sp)
        if sc > best[0]:
            best = (sc, i, sp)
    for sp in (best[2] - 0.0125, best[2] - 0.006, best[2] + 0.006, best[2] + 0.0125):    # fine-tune the speed
        sc, i = at(round(sp, 4))
        if sc > best[0]:
            best = (sc, i, round(sp, 4))
    return (float(min(1.0, best[0])), best[1] * 320 / SR, best[2])


VERIFIED = 0.7


def candidate_audio(hit, cfg):
    """Download a search result's audio to a temp file and decode it."""
    import ytdl
    tmp = tempfile.mkdtemp(prefix="typino-verify-")
    try:
        if hit["kind"] == "musicfa":
            page, _ = _get(hit["page"])
            links = sorted(set(re.findall(r"https?://[^\"' <>]+?\.mp3", page)))
            if not links:
                return None
            small = [l for l in links if "128" in l] or links
            hit["mp3"] = ([l for l in links if "320" in l] or links)[0].replace(" ", "%20")
            url = small[0].replace(" ", "%20")
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            path = os.path.join(tmp, "a.mp3")
            with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
                f.write(r.read(25 * 1024 * 1024))
        else:
            if not ytdl.tools_ready():
                return None
            args = ytdl._base_args(cfg) + ["-f", "ba[filesize<25M]/ba/b", "-o", os.path.join(tmp, "a.%(ext)s"),
                                           "--no-part", hit["page"]]
            subprocess.run(args, capture_output=True, env=ytdl._env(), creationflags=ytdl.NO_WINDOW, timeout=120)
            files = [os.path.join(tmp, f) for f in os.listdir(tmp)]
            if not files:
                return None
            path = files[0]
        return load_file(path)
    except Exception as e:
        log(f"candidate audio failed {hit.get('page')}: {e!r}")
        return None
    finally:
        try:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass


def verify_hits(clip, hits, cfg, progress=None, top=5):
    """Listen to the top results and compare them with the clip, like a person would. Verified ones go first."""
    from concurrent.futures import ThreadPoolExecutor
    cands = hits[:top]
    done = [0]

    def one(h):
        a = candidate_audio(h, cfg)
        if a is not None and len(a) > SR * 10:
            h["verify"], h["offset"], h["speed"] = verify_audio(clip, a)
        else:
            h["verify"] = None
        done[0] += 1
        if progress:
            progress(done[0], len(cands))
        return h

    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, cands))
    for h in cands:
        log(f"verify {h.get('verify')} @{h.get('offset')} x{h.get('speed')}: {h['source']} {h['title']}")
    ok = sorted([h for h in cands if (h.get("verify") or 0) >= VERIFIED], key=lambda h: -h["verify"])
    rest = [h for h in hits if h not in ok]
    return ok + rest
