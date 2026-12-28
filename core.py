# -*- coding: utf-8 -*-
"""هستهٔ تایپینو: تنظیمات، مدل‌ها، ضبط، تبدیل گفتار، تایپ و دانلود مدل."""
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import traceback
import urllib.request

APP_NAME = "SedaNevis"
APP_TITLE = "تایپینو"
VERSION = "1.7.1"
SAMPLE_RATE = 16000
AUTHOR = "محمد قاسمی"
TELEGRAM = "https://t.me/ccphort"
GITHUB = "https://github.com/ccphort/cc"
MODELS_BASE_URL = "https://github.com/ccphort/cc/releases/download/models-v1/"


# ---------------------------------------------------------------- paths
def base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource(name):
    """Bundled read-only file (icon) in onedir or source run."""
    for d in (getattr(sys, "_MEIPASS", None), base_dir()):
        if d and os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    return os.path.join(base_dir(), name)


def data_dir():
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(root, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def user_models_dir():
    root = os.environ.get("LOCALAPPDATA") or data_dir()
    d = os.path.join(root, APP_NAME, "models")
    os.makedirs(d, exist_ok=True)
    return d


LOG_PATH = os.path.join(data_dir(), "log.txt")
CONFIG_PATH = os.path.join(data_dir(), "config.json")
HISTORY_PATH = os.path.join(data_dir(), "history.json")


def log(msg):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 2_000_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- config
DEFAULTS = {
    "hotkey": "f9",
    "mode": "hold",            # hold | toggle
    "model": "large-v3-turbo",
    "quality": "accurate",     # fast | balanced | accurate
    "add_space": True,
    "show_overlay": True,
    "play_sounds": True,
    "persian_punct": True,
    "keep_history": True,
    "theme": "dark",           # auto | light | dark
    "accent": "orange",        # orange | windows | blue | purple | green | pink
    "voice_commands": True,
    "digits": "persian",       # persian | english
    "overlay_pos": "bottom",   # bottom | top
    "dictionary": [],          # [{"from": "...", "to": "..."}]
    "mic": "",                 # device name, "" = Windows default
    "close_to_tray": True,
    "tray_hint_shown": False,
    "check_updates": True,
    "last_seen_version": "",
    "mt_model": "nllb-600m",
    "mt_direction": "auto",    # auto | en-fa | fa-en
    "mt_live": True,
    "live_typing": "words",    # words | sentence | off  (Telegram models only)
    "yt_folder": "",           # "" = Videos folder
    "yt_hotkey": "ctrl+alt+d",
    "yt_quality": "1080",      # best | 2160 | 1440 | 1080 | 720 | 480 | 360 | audio
    "yt_ask": True,
    "yt_cookies_browser": "auto",  # auto | off | firefox | chrome | edge | brave | opera | file
    "yt_cookies_file": "",
    "yt_proxy": "",
    "yt_recent": [],
}

# نمایش داده می‌شود در پنجرهٔ «چه چیزی تازه است» بعد از هر به‌روزرسانی
CHANGELOG = {
    "1.7.1": [
        "رفع خطای «Could not copy Chrome cookie database» در دانلودر یوتیوب",
        "کوکی مرورگر حالا «خودکار» است: اول بدون کوکی، بعد با Firefox امتحان می‌کند؛ مرورگری که با آن یوتیوب می‌بینی فرقی نمی‌کند",
        "گزینهٔ تازهٔ «فایل cookies.txt» برای وقتی که یوتیوب گیر می‌دهد",
    ],
    "1.7.0": [
        "تایپ زنده با مدل تلگرام: همان‌طور که حرف می‌زنی، کلمه‌ها همان لحظه تایپ می‌شوند",
        "اگر مدل کلمه‌ای را بعداً درست‌تر بشنود، خودش همان کلمه را اصلاح می‌کند",
        "در تنظیمات ← «تایپ زنده» می‌توانی حالت «جمله به جمله» یا خاموش را انتخاب کنی",
    ],
    "1.6.0": [
        "بخش تازهٔ «دانلودر یوتیوب»: لینک را کپی کن، Ctrl+Alt+D را بزن، کیفیت را انتخاب کن و تمام",
        "کیفیت از 4K تا 360p یا فقط صدا (MP3)؛ پوشهٔ ذخیره و کیفیت پیش‌فرض قابل تنظیم",
        "ابزارهای دانلود (yt-dlp، ffmpeg، deno) یک بار از خود برنامه نصب می‌شوند؛ همه رایگان و متن‌باز",
        "چند دانلود هم‌زمان با نوار پیشرفت، لغو، پخش و باز کردن پوشه",
    ],
    "1.5.0": [
        "مدل گفتار به متن تلگرام (TinyASR) اضافه شد: دقیق‌ترین مدل برای فارسی، چند برابر سریع‌تر و فقط حدود ۴۰ مگابایت",
        "از بخش «مدل‌ها» دکمهٔ دانلود «تلگرام فارسی» را بزن؛ بعد از نصب خودکار فعال می‌شود",
        "نسخهٔ «تلگرام فارسی + انگلیسی» هم هست که زبان را خودش تشخیص می‌دهد",
        "کلمه‌های واژه‌نامهٔ شخصی به مدل تلگرام هم داده می‌شود تا درست‌تر بنویسد",
    ],
    "1.4.0": [
        "🌐 بخش تازهٔ «مترجم»: انگلیسی به فارسی و فارسی به انگلیسی، کاملاً آفلاین",
        "🧠 دو مدل ترجمه در بخش مدل‌ها: «مترجم سریع» و «مترجم دقیق»؛ هر وقت خواستی دانلود و فعال کن",
        "🔎 تشخیص خودکار زبان و ترجمهٔ زنده همان‌طور که می‌نویسی",
        "🎙️ دکمهٔ «بگو و ترجمه کن»: حرف بزن، متنش نوشته و همان لحظه ترجمه می‌شود",
        "📋 کپی ترجمه، جابه‌جایی جهت ترجمه و حفظ پاراگراف‌ها",
    ],
    "1.3.2": [
        "🔤 فونت ایران‌سنس حالا واقعاً روی همهٔ برنامه اعمال می‌شود",
    ],
    "1.3.1": [
        "🔤 فونت برنامه شد ایران‌سنس (IRANSansX)",
    ],
    "1.3.0": [
        "✍️ اسم برنامه شد «تایپینو»",
        "➡️ متن و آیکون منوی کناری راست‌چین شد",
        "🌙 دکمهٔ کوچک روشن و تیره بالای صفحهٔ خانه؛ با یک کلیک عوض می‌شود",
    ],
    "1.2.0": [
        "🧡 رنگ‌بندی تازهٔ مشکی و نارنجی، با امکان انتخاب رنگ‌های دیگر",
        "➡️ منو و همهٔ صفحه‌ها راست‌چین شدند",
        "✨ ایموجی‌های سه‌بعدی ویندوز ۱۱ در سراسر برنامه",
        "🗣️ فرمان صوتی: بگو «نقطه»، «ویرگول»، «علامت سوال» یا «خط بعد»",
        "📚 واژه‌نامهٔ شخصی برای اسم‌ها و کلمه‌هایی که درست نوشته نمی‌شوند",
        "📊 صفحهٔ آمار: کلمات، زمان صرفه‌جویی‌شده، روزهای پیاپی و نمودار هفت روز",
        "🔎 جست‌وجو در تاریخچه و ذخیرهٔ همهٔ متن‌ها در یک فایل",
        "🔢 انتخاب ارقام فارسی یا انگلیسی، و جای پیام شناور (بالا یا پایین)",
    ],
    "1.1.1": [
        "آیکون‌های صفحهٔ تنظیمات دیگر به لبهٔ کارت نچسبیده‌اند",
        "اگر نسخهٔ جدید در یک زیرپوشه باز شود، مدل‌های پوشهٔ قبلی را هم پیدا می‌کند",
    ],
    "1.1.0": [
        "داشبورد جدید با طراحی ویندوز ۱۱، حالت روشن، تیره و هماهنگ با ویندوز",
        "صفحهٔ خانه: وضعیت زنده، ضبط آزمایشی، کلمات امروز و تاریخچهٔ متن‌ها با کپی و حذف",
        "همهٔ تنظیمات در یک جا: کلید میانبر، حالت ضبط، انتخاب میکروفون، سرعت یا دقت، صدای شروع و پایان و...",
        "بخش مدل‌ها: دانلود مدل دقیق‌تر Large-v3 از داخل برنامه، قابل توقف و ادامه",
        "بخش به‌روزرسانی: نسخهٔ جدید را خودش پیدا، دانلود و نصب می‌کند",
        "پیام شناور تازه با نمایش بلندی صدا موقع ضبط",
    ],
}

QUALITY_BEAM = {"fast": 1, "balanced": 3, "accurate": 5}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    # v1.0 kept beam_size directly
    if not cfg.get("v12_migrated"):
        cfg["theme"], cfg["accent"], cfg["v12_migrated"] = "dark", "orange", True
    if "beam_size" in cfg:
        b = cfg.pop("beam_size")
        cfg["quality"] = "fast" if b <= 1 else ("balanced" if b <= 3 else "accurate")
    return cfg


def save_config(cfg):
    try:
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_PATH)
    except Exception as e:
        log(f"save_config: {e}")


# ---------------------------------------------------------------- history
class History:
    MAX = 300

    def __init__(self):
        self.items = []
        try:
            with open(HISTORY_PATH, encoding="utf-8") as f:
                self.items = json.load(f)
        except Exception:
            self.items = []
        self.lock = threading.Lock()

    def add(self, text, audio_secs, proc_secs):
        item = {"text": text, "time": time.strftime("%Y-%m-%d %H:%M"),
                "audio": round(audio_secs, 1), "proc": round(proc_secs, 1)}
        with self.lock:
            self.items.insert(0, item)
            del self.items[self.MAX:]
        self.save()
        return item

    def remove(self, item):
        with self.lock:
            if item in self.items:
                self.items.remove(item)
        self.save()

    def clear(self):
        with self.lock:
            self.items = []
        self.save()

    def save(self):
        try:
            with open(HISTORY_PATH, "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=1)
        except Exception as e:
            log(f"history save: {e}")

    def words_today(self):
        today = time.strftime("%Y-%m-%d")
        return sum(len(i["text"].split()) for i in self.items if i["time"].startswith(today))


# ---------------------------------------------------------------- stats
STATS_PATH = os.path.join(data_dir(), "stats.json")
TYPING_WPM = 30   # average Persian typing speed used for "time saved"


class Stats:
    def __init__(self):
        try:
            with open(STATS_PATH, encoding="utf-8") as f:
                self.days = json.load(f)
        except Exception:
            self.days = {}
        self.lock = threading.Lock()

    def add(self, words, audio_secs):
        day = time.strftime("%Y-%m-%d")
        with self.lock:
            d = self.days.setdefault(day, {"words": 0, "audio": 0.0, "count": 0})
            d["words"] += words
            d["audio"] = round(d["audio"] + audio_secs, 1)
            d["count"] += 1
            try:
                with open(STATS_PATH, "w", encoding="utf-8") as f:
                    json.dump(self.days, f)
            except Exception as e:
                log(f"stats save: {e}")

    def total(self, key):
        return sum(d.get(key, 0) for d in self.days.values())

    def today(self, key="words"):
        return self.days.get(time.strftime("%Y-%m-%d"), {}).get(key, 0)

    def saved_minutes(self):
        return max(0.0, self.total("words") / TYPING_WPM - self.total("audio") / 60)

    def streak(self):
        import datetime
        n, day = 0, datetime.date.today()
        if day.isoformat() not in self.days:
            day -= datetime.timedelta(days=1)
        while day.isoformat() in self.days:
            n += 1
            day -= datetime.timedelta(days=1)
        return n

    def last7(self):
        import datetime
        today = datetime.date.today()
        out = []
        for i in range(6, -1, -1):
            d = today - datetime.timedelta(days=i)
            out.append((d, self.days.get(d.isoformat(), {}).get("words", 0)))
        return out


# ---------------------------------------------------------------- post-processing
VOICE_COMMANDS = [
    (("علامت سوال", "علامت سؤال"), "؟"),
    (("علامت تعجب",), "!"),
    (("دو نقطه",), ":"),
    (("نقطه ویرگول", "نقطه‌ویرگول"), "؛"),
    (("ویرگول", "کاما"), "،"),
    (("نقطه",), "."),
    (("خط بعد", "سر خط", "خط جدید"), "\n"),
]


def apply_voice_commands(t):
    import re
    for words, sym in VOICE_COMMANDS:
        for w in words:
            pat = r"\s*[،,.]?\s*(?<![\w\u200c])" + re.escape(w) + r"(?![\w\u200c])\s*[.،,]?"
            rep = "\n" if sym == "\n" else sym + " "
            t = re.sub(pat, lambda m, rep=rep: rep, t)
    t = re.sub(r" +\n", "\n", t)
    t = re.sub(r"\n +", "\n", t)
    t = re.sub(r"([.،؛؟!:])\s*([.،؛؟!:])", r"\2", t)   # keep the spoken sign over an auto one
    return t.strip(" ")


def postprocess(text, cfg):
    t = text
    for e in cfg.get("dictionary", []):
        if e.get("from") and e.get("to"):
            t = t.replace(e["from"], e["to"])
    if cfg.get("voice_commands", True):
        t = apply_voice_commands(t)
    if cfg.get("digits", "persian") == "persian":
        t = t.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    else:
        t = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    return t.strip()


def prompt_for(cfg):
    words = [e["to"] for e in cfg.get("dictionary", []) if e.get("to")][:40]
    return INITIAL_PROMPT + (" " + "، ".join(words) + "." if words else "")


# ---------------------------------------------------------------- models
MODELS = {
    "tg-fa": {
        "title": "تلگرام فارسی",
        "subtitle": "مدل گفتار به متن تلگرام (TinyASR) — دقیق‌ترین برای فارسی، خیلی سریع و فقط ۴۰ مگابایت",
        "size": "حدود ۴۰ مگابایت",
        "engine": "tinyasr",
    },
    "tg-en-fa": {
        "title": "تلگرام فارسی + انگلیسی",
        "subtitle": "همان مدل تلگرام که انگلیسی هم می‌فهمد و زبان را خودش تشخیص می‌دهد",
        "size": "حدود ۴۰ مگابایت",
        "engine": "tinyasr",
    },
    "large-v3-turbo": {
        "title": "Turbo",
        "subtitle": "سریع و دقیق — پیشنهاد برای استفادهٔ روزمره",
        "size": "حدود ۸۰۰ مگابایت",
    },
    "large-v3": {
        "title": "Large-v3",
        "subtitle": "دقیق‌ترین مدل Whisper — فارسی را کمی بهتر می‌فهمد، حدود ۳ برابر کندتر",
        "size": "حدود ۱٫۶ گیگابایت",
    },
}


# translation models (Meta NLLB-200, CTranslate2 int8) — same download system
MT_MODELS = {
    "nllb-600m": {
        "title": "مترجم سریع",
        "subtitle": "ترجمهٔ خوب و سریع، مناسب استفادهٔ روزمره",
        "size": "حدود ۶۲۰ مگابایت",
    },
    "nllb-1.3b": {
        "title": "مترجم دقیق",
        "subtitle": "ترجمهٔ روان‌تر و دقیق‌تر، حدود ۲ برابر کندتر",
        "size": "حدود ۱٫۴ گیگابایت",
    },
}
ALL_MODELS = {**MODELS, **MT_MODELS}


def model_dirs():
    # parent folder too: Windows "Extract All" often puts a new version in a subfolder
    return [os.path.join(base_dir(), "models"), user_models_dir(),
            os.path.join(os.path.dirname(base_dir()), "models")]


def model_path(name):
    for d in model_dirs():
        p = os.path.join(d, name)
        if os.path.isfile(os.path.join(p, "model.bin")) or os.path.isfile(os.path.join(p, "model.tzf")):
            return p
    return None


def is_tinyasr(name):
    return MODELS.get(name, {}).get("engine") == "tinyasr"


def installed_models():
    return [n for n in MODELS if model_path(n)] + sorted(
        n for d in model_dirs() if os.path.isdir(d) for n in os.listdir(d)
        if n not in ALL_MODELS and not n.startswith(".") and not n.startswith("nllb")
        and os.path.isfile(os.path.join(d, n, "model.bin")))


def installed_mt_models():
    return [n for n in MT_MODELS if model_path(n)]


def model_deletable(name):
    p = model_path(name)
    return bool(p) and os.path.normcase(os.path.dirname(p)) == os.path.normcase(user_models_dir())


def delete_model(name):
    if model_deletable(name):
        shutil.rmtree(model_path(name), ignore_errors=True)


# ---------------------------------------------------------------- model download
class DownloadCancelled(Exception):
    pass


class ModelDownloader:
    """Downloads a model listed in <name>.json on the models release.
    Each file (model.bin split in parts) is resumable and checked by sha256."""

    def __init__(self, name, on_progress, on_done):
        self.name = name
        self.on_progress = on_progress      # (done_bytes, total_bytes, speed_bps)
        self.on_done = on_done              # (ok: bool, message: str)
        self.cancel = threading.Event()
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel.set()

    def _open(self, url, start=0):
        req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{VERSION}"})
        if start:
            req.add_header("Range", f"bytes={start}-")
        return urllib.request.urlopen(req, timeout=60)

    def _manifest(self):
        with self._open(MODELS_BASE_URL + self.name + ".json") as r:
            return json.loads(r.read().decode("utf-8"))

    def _run(self):
        try:
            man = self._manifest()
            work = os.path.join(user_models_dir(), "." + self.name + ".partial")
            os.makedirs(work, exist_ok=True)
            pieces = []   # (local_file, url, size, sha)
            for f in man["files"]:
                for i, p in enumerate(f.get("parts") or [f]):
                    local = os.path.join(work, f"{f['path']}.{i:03d}")
                    pieces.append((local, MODELS_BASE_URL + p["name"], p["size"], p["sha256"]))
            total = sum(p[2] for p in pieces)
            self.done = sum(min(os.path.getsize(p[0]), p[2]) for p in pieces if os.path.exists(p[0]))
            self.lock = threading.Lock()
            self.t0, self.b0 = time.time(), self.done
            self.on_progress(self.done, total, 0)

            errors = []
            queue_ = list(pieces)

            def worker():
                while not self.cancel.is_set():
                    with self.lock:
                        if not queue_:
                            return
                        piece = queue_.pop(0)
                    try:
                        self._fetch(piece, total)
                    except DownloadCancelled:
                        return
                    except Exception as e:
                        log(f"download {piece[1]}: {traceback.format_exc()}")
                        errors.append(str(e))
                        self.cancel.set()
                        return

            threads = [threading.Thread(target=worker, daemon=True) for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            if errors:
                raise RuntimeError(errors[0])
            if self.cancel.is_set():
                raise DownloadCancelled()

            # assemble
            final_tmp = os.path.join(user_models_dir(), "." + self.name + ".assemble")
            shutil.rmtree(final_tmp, ignore_errors=True)
            os.makedirs(final_tmp)
            for f in man["files"]:
                n = len(f.get("parts") or [f])
                with open(os.path.join(final_tmp, f["path"]), "wb") as out:
                    for i in range(n):
                        with open(os.path.join(work, f"{f['path']}.{i:03d}"), "rb") as src:
                            shutil.copyfileobj(src, out, 8 * 1024 * 1024)
            final = os.path.join(user_models_dir(), self.name)
            shutil.rmtree(final, ignore_errors=True)
            os.replace(final_tmp, final)
            shutil.rmtree(work, ignore_errors=True)
            self.on_done(True, "")
        except DownloadCancelled:
            self.on_done(False, "cancelled")
        except Exception as e:
            log(traceback.format_exc())
            self.on_done(False, str(e))

    def _fetch(self, piece, total):
        local, url, size, sha = piece
        have = os.path.getsize(local) if os.path.exists(local) else 0
        if have > size:
            os.remove(local)
            with self.lock:
                self.done -= have
            have = 0
        for attempt in range(6):
            try:
                if have < size:
                    with self._open(url, have) as r:
                        if have and r.status != 206:      # server ignored Range
                            with self.lock:
                                self.done -= have
                            have = 0
                            mode = "wb"
                        else:
                            mode = "ab"
                        with open(local, mode) as out:
                            while True:
                                if self.cancel.is_set():
                                    raise DownloadCancelled()
                                chunk = r.read(256 * 1024)
                                if not chunk:
                                    break
                                out.write(chunk)
                                have += len(chunk)
                                with self.lock:
                                    self.done += len(chunk)
                                    dt = time.time() - self.t0
                                    speed = (self.done - self.b0) / dt if dt > 0.5 else 0
                                self.on_progress(self.done, total, speed)
                if have == size and _sha256(local) == sha:
                    return
                log(f"bad piece {local} size={have}/{size}, retrying")
                os.remove(local)
                with self.lock:
                    self.done -= have
                have = 0
            except DownloadCancelled:
                raise
            except Exception as e:
                log(f"piece retry {attempt}: {e}")
                if self.cancel.wait(min(30, 2 ** attempt)):
                    raise DownloadCancelled()
                have = os.path.getsize(local) if os.path.exists(local) else 0
        raise RuntimeError("دانلود بعد از چند بار تلاش کامل نشد")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- text cleanup
ARABIC_TO_PERSIAN = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه",
    "٤": "۴", "٥": "۵", "٦": "۶",
})


def clean_text(text, persian_punct=True):
    t = text.strip().translate(ARABIC_TO_PERSIAN)
    if persian_punct:
        t = t.replace(" ,", "،").replace(",", "،").replace("?", "؟").replace(";", "؛")
    while "  " in t:
        t = t.replace("  ", " ")
    return t


INITIAL_PROMPT = "سلام. این یک متن فارسی است، با نقطه‌گذاری درست و نیم‌فاصله."


class TinyASR:
    """Telegram's TinyASR (github.com/dkaraush/tinyasr, GPL-3) through its C API (tinyasr.dll)."""

    def __init__(self, folder, threads=4):
        import ctypes as C
        self.C = C
        lib = resource("tinyasr.dll" if os.name == "nt" else "libtinyasr.so")
        L = self.L = C.CDLL(lib)
        vp, cp, sz, u32 = C.c_void_p, C.c_char_p, C.c_size_t, C.c_uint32
        fp = C.POINTER(C.c_float)
        for fn, res, args in (
                ("tinyasr_load_file", vp, [cp, cp, cp, sz]),
                ("tinyasr_set_threads", None, [vp, u32]),
                ("tinyasr_lang_count", u32, [vp]),
                ("tinyasr_lang", cp, [vp, u32]),
                ("tinyasr_file_new", vp, [vp, cp, u32, cp, sz]),
                ("tinyasr_file_set_context", None, [vp, cp, cp, cp, C.c_float]),
                ("tinyasr_file_push", None, [vp, fp, sz]),
                ("tinyasr_file_finish", None, [vp]),
                ("tinyasr_file_next", cp, [vp]),
                ("tinyasr_file_free", None, [vp]),
                ("tinyasr_free", None, [vp]),
                ("tinyasr_session_new", vp, [vp, cp, vp, u32, C.c_int, cp, sz]),
                ("tinyasr_session_push", cp, [vp, fp, sz]),
                ("tinyasr_session_finish", cp, [vp]),
                ("tinyasr_session_set_context", None, [vp, cp, cp, cp, C.c_float]),
                ("tinyasr_session_free", None, [vp]),
                ("tinylid_load", vp, [cp, sz]),
                ("tinylid_free", None, [vp]),
                ("tinylid_detect", C.c_int32, [vp, fp, sz, cp, cp, sz, fp])):
            f = getattr(L, fn)
            f.restype, f.argtypes = res, args
        err = C.create_string_buffer(512)
        enc = lambda p: p.encode("utf-8")   # Rust side reads paths as UTF-8
        self.m = L.tinyasr_load_file(enc(os.path.join(folder, "model.tzf")),
                                     enc(os.path.join(folder, "silero_vad.onnx")), err, 512)
        if not self.m:
            raise RuntimeError("tinyasr: " + err.value.decode("utf-8", "replace"))
        L.tinyasr_set_threads(self.m, threads)
        self.langs = [L.tinyasr_lang(self.m, i).decode() for i in range(L.tinyasr_lang_count(self.m))]
        self.lid = None
        lid = os.path.join(folder, "tinylid.bin")
        if len(self.langs) > 1 and os.path.isfile(lid):
            with open(lid, "rb") as f:
                d = f.read()
            self.lid = L.tinylid_load(d, len(d))

    def close(self):
        if self.lid:
            self.L.tinylid_free(self.lid)
        self.L.tinyasr_free(self.m)
        self.m = self.lid = None

    def _ptr(self, a):
        return a.ctypes.data_as(self.C.POINTER(self.C.c_float))

    def detect(self, audio):
        if not self.lid:
            return self.langs[0]
        out, p = self.C.create_string_buffer(32), self.C.c_float()
        r = self.L.tinylid_detect(self.lid, self._ptr(audio), len(audio), ",".join(self.langs).encode(),
                                  out, 32, self.C.byref(p))
        return out.value.decode() if r == 1 else self.langs[0]

    def transcribe(self, audio, lang=None, beam=4, context=""):
        import numpy as np
        audio = np.ascontiguousarray(audio, dtype=np.float32)
        if lang not in self.langs:
            lang = self.detect(audio) if lang is None else self.langs[0]
        err = self.C.create_string_buffer(512)
        f = self.L.tinyasr_file_new(self.m, lang.encode(), beam, err, 512)
        if not f:
            raise RuntimeError("tinyasr: " + err.value.decode("utf-8", "replace"))
        words = []

        def drain():
            while True:
                r = self.L.tinyasr_file_next(f)
                if r is None:
                    return
                words.extend(json.loads(r.decode("utf-8")))
        try:
            if context:
                self.L.tinyasr_file_set_context(f, None, context.encode("utf-8"), None, 0.0)
            step = SAMPLE_RATE * 5
            for i in range(0, len(audio), step):
                ch = audio[i:i + step]
                self.L.tinyasr_file_push(f, self._ptr(ch), len(ch))
                drain()
            self.L.tinyasr_file_finish(f)
            drain()
        finally:
            self.L.tinyasr_file_free(f)
        out = ""
        for w in words:
            t = w.get("text", "")
            if t.strip() == "":
                t = " "
            out += t if (w.get("join") or not out) else " " + t
        return " ".join(out.split()), lang


class TinyStream:
    """Live recognition session: push() / finish() return a list of events
    ({"type": "commit"|"partial"|"eou", ...}, see tinyasr.h)."""

    def __init__(self, tiny, lang, beam=4, context=""):
        self.t = tiny
        err = tiny.C.create_string_buffer(512)
        if lang not in tiny.langs:
            lang = tiny.langs[0]
        self.lang = lang
        self.s = tiny.L.tinyasr_session_new(tiny.m, lang.encode(), None, beam, 0, err, 512)
        if not self.s:
            raise RuntimeError("tinyasr: " + err.value.decode("utf-8", "replace"))
        if context:
            tiny.L.tinyasr_session_set_context(self.s, None, context.encode("utf-8"), None, 0.0)

    @staticmethod
    def _ev(r):
        return json.loads(r.decode("utf-8")) if r else []

    def push(self, audio):
        import numpy as np
        a = np.ascontiguousarray(audio, dtype=np.float32)
        return self._ev(self.t.L.tinyasr_session_push(self.s, self.t._ptr(a), len(a)))

    def finish(self):
        return self._ev(self.t.L.tinyasr_session_finish(self.s))

    def close(self):
        if self.s:
            self.t.L.tinyasr_session_free(self.s)
            self.s = None


def join_words(words):
    out = ""
    for w in words:
        t = w.get("text", "")
        if not t.strip():
            continue
        out += t if (w.get("join") or not out) else " " + t
    return out


class LiveTyper:
    """Types recognized words at the cursor while the user is still talking.
    Only its own text is ever corrected (backspaced), never anything that was there before."""

    def __init__(self, cfg, words_mode=True):
        self.cfg = cfg
        self.words_mode = words_mode
        self.typed = ""          # text typed for the open sentence
        self.sentences = []      # finished sentences (for history)
        self.lock = threading.Lock()

    def _fmt(self, text):
        t = clean_text(text, self.cfg.get("persian_punct", True))
        return postprocess(t, self.cfg)

    def _write(self, text):
        import keyboard
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                keyboard.send("shift+enter")
            if part:
                keyboard.write(part, delay=0, restore_state_after=False, exact=True)

    def _back(self, n):
        import keyboard
        for _ in range(n):
            keyboard.send("backspace")

    def _apply(self, target):
        p = 0
        n = min(len(self.typed), len(target))
        while p < n and self.typed[p] == target[p]:
            p += 1
        back = len(self.typed) - p
        if back and os.environ.get("TYPINO_DEBUG_LIVE"):
            log(f"live fix -{back}: {self.typed[p:]!r} -> {target[p:]!r}")
        if back:
            self._back(back)
        if target[p:]:
            self._write(target[p:])
        self.typed = target

    _PUNCT = set(".،,؟?!؛;: ")

    def _match(self, target):
        """Index in self.typed where `target` ends, ignoring punctuation; None if typed doesn't start with it."""
        norm_t = "".join(c for c in target if c not in self._PUNCT)
        acc = ""
        for i, c in enumerate(self.typed):
            if c not in self._PUNCT:
                acc += c
            if acc == norm_t:
                j = i + 1
                while j < len(self.typed) and self.typed[j] in self._PUNCT:
                    j += 1
                return j
            if not norm_t.startswith(acc):
                return None
        return len(self.typed) if acc == norm_t else None

    def handle(self, events):
        with self.lock:
            for e in events:
                if e.get("type") == "commit":
                    text = self._fmt(join_words(e.get("words") or []))
                    if not text:
                        continue
                    target = text + " "
                    cut = self._match(target)
                    if cut is not None:
                        # already on screen (maybe with a different comma or dot): keep it, no flicker
                        self.sentences.append(self.typed[:cut].strip())
                        self.typed = self.typed[cut:].lstrip(" ")
                    else:
                        self._apply(target)
                        self.sentences.append(text)
                        self.typed = ""
                elif e.get("type") == "partial" and self.words_mode:
                    words = (e.get("open") or []) + (e.get("tail") or [])
                    if len(words) < 2:
                        continue
                    target = self._fmt(join_words(words[:-1]))
                    if not target:
                        continue
                    target += " "
                    nt = "".join(c for c in target if c not in self._PUNCT)
                    ny = "".join(c for c in self.typed if c not in self._PUNCT)
                    if ny.startswith(nt):
                        continue            # nothing new (only a comma/dot changed)
                    if nt.startswith(ny):
                        # same words plus new ones: append only the new part
                        acc, k = "", 0
                        while k < len(target) and acc != ny:
                            if target[k] not in self._PUNCT:
                                acc += target[k]
                            k += 1
                        while k < len(target) and target[k] in self._PUNCT and target[k] != " ":
                            k += 1
                        extra = target[k:]
                        if extra and self.typed and not self.typed.endswith(" ") and not extra.startswith(" "):
                            extra = " " + extra
                        if (not self.typed or self.typed.endswith(" ")) and extra.startswith(" "):
                            extra = extra.lstrip(" ")
                        if extra:
                            self._write(extra)
                            self.typed += extra
                        continue
                    self._apply(target)

    def text(self):
        return " ".join(self.sentences).strip()


class Transcriber:
    def __init__(self):
        self.model = None
        self.tiny = None
        self.name = None
        self.lock = threading.Lock()

    def load(self, name):
        path = model_path(name)
        if not path:
            raise FileNotFoundError(name)
        threads = max(4, (os.cpu_count() or 8) // 2)
        with self.lock:
            self.model = None
            if self.tiny:
                self.tiny.close()
                self.tiny = None
            if is_tinyasr(name) or os.path.isfile(os.path.join(path, "model.tzf")):
                self.tiny = TinyASR(path, threads)
            else:
                from faster_whisper import WhisperModel
                self.model = WhisperModel(path, device="cpu", compute_type="int8",
                                          cpu_threads=threads, num_workers=1)
            self.name = name
        log(f"model loaded: {name} threads={threads}")

    def stream(self, beam_size=4, prompt=None, language="fa"):
        """A live session (TinyASR models only), or None."""
        if not self.tiny:
            return None
        ctx = (prompt or "")[len(INITIAL_PROMPT):].strip(" .") if (prompt or "").startswith(INITIAL_PROMPT) else ""
        return TinyStream(self.tiny, language, max(1, min(beam_size, 8)), ctx)

    def transcribe(self, audio, beam_size=5, persian_punct=True, prompt=None, language="fa"):
        if self.tiny:
            ctx = (prompt or "")[len(INITIAL_PROMPT):].strip(" .") if (prompt or "").startswith(INITIAL_PROMPT) else ""
            with self.lock:
                text, lang = self.tiny.transcribe(audio, language, max(1, min(beam_size, 8)), ctx)
            return clean_text(text, persian_punct) if lang == "fa" else text
        if language != "fa":
            prompt = prompt if prompt is not None else ("Hello. This is a clear English sentence."
                                                        if language == "en" else None)
        with self.lock:
            segments, _info = self.model.transcribe(
                audio, language=language, task="transcribe", beam_size=beam_size,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 500},
                initial_prompt=(prompt or INITIAL_PROMPT) if language == "fa" else prompt,
                condition_on_previous_text=False,
                without_timestamps=True)
            text = " ".join(s.text for s in segments)
            return clean_text(text, persian_punct) if language == "fa" else " ".join(text.split())


# ---------------------------------------------------------------- text translation
import re as _re

NLLB_LANG = {"fa": "pes_Arab", "en": "eng_Latn"}
_FA_CHARS = _re.compile(r"[\u0600-\u06FF]")


def detect_lang(text):
    fa = len(_FA_CHARS.findall(text))
    lat = len(_re.findall(r"[A-Za-z]", text))
    return "fa" if fa >= lat else "en"


def _split_sentences(par):
    parts = _re.split(r"(?<=[.!?؟!…])\s+", par.strip())
    out = []
    for p in parts:
        while len(p) > 400:              # very long sentence: cut at a comma or space
            cut = max(p.rfind("،", 0, 400), p.rfind(",", 0, 400), p.rfind(" ", 0, 400))
            cut = cut if cut > 100 else 400
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:]
        if p.strip():
            out.append(p.strip())
    return out


_ZW = "\u200c"


def _fix_fa(t):
    t = t.replace("ي", "ی").replace("ك", "ک").replace(" ،", "،").replace(" ؟", "؟")
    # half-spaces (نیم‌فاصله) that the model writes as plain spaces
    t = _re.sub(r"(^|[\s«(])(ن?می) (?=[\u0622-\u06CC])", r"\1\2" + _ZW, t)
    t = _re.sub(r"(?<=[\u0622-\u06CC]) (ها|های|هایی|هایم|هایت|هایش|تر|ترین|ای)(?=$|[\s.،؟!:؛»)])", _ZW + r"\1", t)
    t = t.replace("به روز", "به" + _ZW + "روز")
    t = _re.sub(r"\s+([.!:؛])", r"\1", t)
    return t.replace("?", "؟").replace(",", "،") if _FA_CHARS.search(t) else t


class TextTranslator:
    """Offline EN<->FA translation with NLLB-200 on CTranslate2."""

    def __init__(self):
        self.tr = None
        self.sp = None
        self.name = None
        self.lock = threading.Lock()

    def load(self, name):
        path = model_path(name)
        if not path:
            raise FileNotFoundError(name)
        self.load_path(path)
        self.name = name

    def load_path(self, path):
        import ctranslate2
        import sentencepiece as spm
        threads = max(4, (os.cpu_count() or 8) // 2)
        with self.lock:
            self.tr = None
            self.sp = spm.SentencePieceProcessor(model_file=os.path.join(path, "sentencepiece.bpe.model"))
            self.tr = ctranslate2.Translator(path, device="cpu", compute_type="int8", intra_threads=threads)
        log(f"mt model loaded: {path}")

    def translate(self, text, src=None, tgt=None, beam=4):
        text = (text or "").strip()
        if not text:
            return ""
        src = src or detect_lang(text)
        tgt = tgt or ("en" if src == "fa" else "fa")
        # keep the paragraph layout; translate sentence by sentence in one batch
        pars = text.split("\n")
        jobs = []
        for pi, par in enumerate(pars):
            for sent in _split_sentences(par):
                jobs.append((pi, sent))
        if not jobs:
            return ""
        with self.lock:
            batch = [[NLLB_LANG[src]] + self.sp.encode(s, out_type=str) + ["</s>"] for _, s in jobs]
            res = self.tr.translate_batch(batch, target_prefix=[[NLLB_LANG[tgt]]] * len(batch),
                                          beam_size=beam, max_decoding_length=512,
                                          repetition_penalty=1.1, no_repeat_ngram_size=4,
                                          max_batch_size=16)
            outs = [self.sp.decode([t for t in r.hypotheses[0] if t != NLLB_LANG[tgt]]) for r in res]
        joined = [[] for _ in pars]
        for (pi, sent), o in zip(jobs, outs):
            o = o.strip()
            end = sent.rstrip()[-1:]
            if o and end in ".!?؟" and o[-1] not in ".!?؟…":
                o += {"?": "؟", "؟": "?"}.get(end, end) if (end in "?؟") else end
            joined[pi].append(o)
        result = "\n".join(" ".join(x) for x in joined)
        return _fix_fa(result) if tgt == "fa" else result


# ---------------------------------------------------------------- microphones
def list_microphones():
    """Input devices on the default host API (avoids MME/WASAPI duplicates)."""
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        default_in = sd.default.device[0]
        api = devs[default_in]["hostapi"] if default_in is not None and default_in >= 0 else 0
        names = []
        for d in devs:
            if d["max_input_channels"] > 0 and d["hostapi"] == api and d["name"] not in names:
                names.append(d["name"])
        return names
    except Exception as e:
        log(f"list_microphones: {e}")
        return []


def _device_index(name):
    if not name:
        return None
    try:
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            if d["name"] == name and d["max_input_channels"] > 0:
                return i
    except Exception:
        pass
    return None


class Recorder:
    def __init__(self):
        self.frames = []
        self.stream = None
        self.recording = False
        self.rate = SAMPLE_RATE
        self.level = 0.0

    def start(self, mic_name=""):
        import sounddevice as sd
        import numpy as np
        self.frames = []
        self.taken = 0
        self.recording = True
        dev = _device_index(mic_name)

        def cb(indata, _frames, _time, _status):
            if self.recording:
                self.frames.append(indata.copy())
                self.level = float(np.sqrt(np.mean(indata ** 2)))

        try:
            self.rate = SAMPLE_RATE
            self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                         callback=cb, device=dev)
        except Exception:
            info = sd.query_devices(dev, "input")
            self.rate = int(info["default_samplerate"])
            self.stream = sd.InputStream(samplerate=self.rate, channels=1, dtype="float32",
                                         callback=cb, device=dev)
        self.stream.start()

    def take_new(self):
        """Audio recorded since the last call, at 16 kHz (for live recognition)."""
        import numpy as np
        n = len(self.frames)
        if n <= self.taken:
            return np.zeros(0, dtype="float32")
        audio = np.concatenate(self.frames[self.taken:n])[:, 0]
        self.taken = n
        if self.rate != SAMPLE_RATE:
            m = int(len(audio) * SAMPLE_RATE / self.rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, m),
                              np.arange(len(audio)), audio).astype("float32")
        return audio

    def stop(self):
        import numpy as np
        self.recording = False
        self.level = 0.0
        try:
            if self.stream:
                self.stream.stop()
                self.stream.close()
        finally:
            self.stream = None
        if not self.frames:
            return np.zeros(0, dtype="float32")
        audio = np.concatenate(self.frames)[:, 0]
        if self.rate != SAMPLE_RATE:
            n = int(len(audio) * SAMPLE_RATE / self.rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, n),
                              np.arange(len(audio)), audio).astype("float32")
        return audio


# ---------------------------------------------------------------- typing / sounds / autostart
def type_text(text):
    import keyboard
    import pyperclip
    old = None
    try:
        old = pyperclip.paste()
    except Exception:
        pass
    pyperclip.copy(text)
    time.sleep(0.05)
    keyboard.send("ctrl+v")
    time.sleep(0.35)
    if old is not None:
        try:
            pyperclip.copy(old)
        except Exception:
            pass


def beep(kind):
    def run():
        try:
            import winsound
            if kind == "start":
                winsound.Beep(880, 70)
            elif kind == "stop":
                winsound.Beep(660, 70)
            else:
                winsound.Beep(330, 150)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except Exception:
        return False


def set_autostart(on):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --tray')
            else:
                winreg.DeleteValue(k, APP_NAME)
    except Exception as e:
        log(f"autostart: {e}")


# ---------------------------------------------------------------- app updates
RELEASES_API = "https://api.github.com/repos/ccphort/cc/releases/latest"


def _ver(tag):
    out = []
    for p in tag.lstrip("vV").split("."):
        n = "".join(ch for ch in p if ch.isdigit())
        out.append(int(n) if n else 0)
    return tuple(out + [0] * (3 - len(out)))


def check_update():
    """Returns dict(version, notes, url, size, name) when a newer release exists, else None."""
    req = urllib.request.Request(RELEASES_API, headers={
        "User-Agent": f"{APP_NAME}/{VERSION}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.loads(r.read().decode("utf-8"))
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    for a in rel.get("assets", []):
        if a["name"].endswith("-update-no-model.zip"):
            return {"version": tag.lstrip("vV"), "notes": rel.get("body") or "",
                    "url": a["browser_download_url"], "size": a["size"], "name": a["name"]}
    return None


class UpdateDownloader(ModelDownloader):
    """Resumable download of the update zip; on_done(ok, path_or_error)."""

    def __init__(self, info, on_progress, on_done):
        super().__init__("update", on_progress, on_done)
        self.info = info

    def _run(self):
        try:
            d = os.path.join(user_models_dir(), "..", "update")
            d = os.path.abspath(d)
            os.makedirs(d, exist_ok=True)
            for old in os.listdir(d):
                if old != self.info["name"]:
                    try:
                        os.remove(os.path.join(d, old))
                    except Exception:
                        pass
            local = os.path.join(d, self.info["name"])
            size = self.info["size"]
            self.done = os.path.getsize(local) if os.path.exists(local) else 0
            self.lock = threading.Lock()
            self.t0, self.b0 = time.time(), self.done
            self._fetch_plain(local, self.info["url"], size)
            self.on_done(True, local)
        except DownloadCancelled:
            self.on_done(False, "cancelled")
        except Exception as e:
            log(traceback.format_exc())
            self.on_done(False, str(e))

    def _fetch_plain(self, local, url, size):
        for attempt in range(8):
            have = os.path.getsize(local) if os.path.exists(local) else 0
            if have > size:
                os.remove(local)
                have = 0
            self.done = have
            if have == size:
                import zipfile
                if zipfile.is_zipfile(local):
                    return
                os.remove(local)
                continue
            try:
                with self._open(url, have) as r:
                    mode = "ab" if (have and r.status == 206) else "wb"
                    if mode == "wb":
                        self.done = 0
                    with open(local, mode) as out:
                        while True:
                            if self.cancel.is_set():
                                raise DownloadCancelled()
                            chunk = r.read(256 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                            self.done += len(chunk)
                            dt = time.time() - self.t0
                            speed = (self.done - self.b0) / dt if dt > 0.5 else 0
                            self.on_progress(self.done, size, speed)
            except DownloadCancelled:
                raise
            except Exception as e:
                log(f"update retry {attempt}: {e}")
                if self.cancel.wait(min(30, 2 ** attempt)):
                    raise DownloadCancelled()
        raise RuntimeError("دانلود به‌روزرسانی کامل نشد")


def apply_update(zip_path):
    """Start a hidden PowerShell that waits for this app to exit, unpacks the zip over the
    install folder and starts the app again. The caller must quit right after."""
    import subprocess
    import tempfile
    target = base_dir()
    exe = sys.executable if getattr(sys, "frozen", False) else ""
    ps1 = os.path.join(tempfile.gettempdir(), "SedaNevis-update.ps1")
    logf = os.path.join(data_dir(), "update-log.txt")
    script = f"""$ErrorActionPreference = 'Stop'
$log = '{logf}'
try {{
  Wait-Process -Id {os.getpid()} -Timeout 60 -ErrorAction SilentlyContinue
  Start-Sleep -Milliseconds 800
  Expand-Archive -LiteralPath '{zip_path}' -DestinationPath '{target}' -Force
  Remove-Item -LiteralPath '{zip_path}' -Force -ErrorAction SilentlyContinue
  "$(Get-Date) updated OK" | Out-File -Append -Encoding utf8 $log
}} catch {{
  "$(Get-Date) update FAILED: $_" | Out-File -Append -Encoding utf8 $log
}}
$new = Join-Path '{target}' 'Typino.exe'
if (Test-Path $new) {{ Start-Process -FilePath $new }} elseif ('{exe}' -ne '') {{ Start-Process -FilePath '{exe}' }}
"""
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(script)
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-WindowStyle", "Hidden", "-File", ps1],
                     creationflags=flags, close_fds=True)
    log(f"update started from {zip_path}")
