# -*- coding: utf-8 -*-
"""دستیار صوتی تایپینو: کلید دستیار را نگه دار و بگو «کروم رو باز کن»، «هوای تهران رو سرچ کن»،
«ساعت چنده»، «تایمر پنج دقیقه»، «صدا رو کم کن»، «قفل کن» ... همه‌چیز آفلاین روی خود ویندوز اجرا می‌شود."""
import os
import re
import sys
import time
import glob
import webbrowser
import urllib.parse

# ---------------------------------------------------------------- text helpers
_PUNCT = re.compile(r"[\.،,؛;:!؟?\"'«»()\[\]{}…\-]+")


def norm(t):
    t = (t or "").replace("ي", "ی").replace("ك", "ک").replace("ة", "ه").replace("\u200c", " ").replace("ـ", "")
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "آ")
    t = _PUNCT.sub(" ", t)
    t = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    return " ".join(t.split()).strip().lower()


ONES = {"صفر": 0, "یک": 1, "یه": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "شیش": 6, "هفت": 7,
        "هشت": 8, "نه": 9, "ده": 10, "یازده": 11, "دوازده": 12, "سیزده": 13, "چهارده": 14, "پانزده": 15,
        "پونزده": 15, "شانزده": 16, "شونزده": 16, "هفده": 17, "هیفده": 17, "هجده": 18, "هیجده": 18,
        "نوزده": 19, "بیست": 20, "سی": 30, "چهل": 40, "پنجاه": 50, "شصت": 60, "هفتاد": 70, "هشتاد": 80,
        "نود": 90, "صد": 100, "نیم": 0.5}


def parse_number(words):
    """'بیست و پنج' -> 25, '10' -> 10, 'یک و نیم' -> 1.5; returns (value, used_words) or (None, 0)."""
    if not words:
        return None, 0
    if re.fullmatch(r"\d+(\.\d+)?", words[0]):
        v = float(words[0])
        if len(words) > 2 and words[1] == "و" and words[2] == "نیم":
            return v + 0.5, 3
        return v, 1
    total, used, i = 0, 0, 0
    while i < len(words):
        w = words[i]
        if w in ONES:
            total += ONES[w]
            used = i + 1
            if i + 1 < len(words) and words[i + 1] == "و" and i + 2 < len(words) and words[i + 2] in ONES:
                i += 2
                continue
        break
    return (total, used) if used else (None, 0)


# ---------------------------------------------------------------- Jalali date
def to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


J_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه"]


def fa(s):
    return str(s).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def today_text(now=None):
    t = now or time.localtime()
    jy, jm, jd = to_jalali(t.tm_year, t.tm_mon, t.tm_mday)
    return f"امروز {WEEKDAYS[t.tm_wday]} {fa(jd)} {J_MONTHS[jm - 1]} {fa(jy)}"


# ---------------------------------------------------------------- what can be opened
def _home(*p):
    return os.path.join(os.path.expanduser("~"), *p)


def _known_folder(name):
    for c in (_home(name), _home("OneDrive", name)):
        if os.path.isdir(c):
            return c
    return _home(name)


APPS = [   # (spoken names, target)
    (("کروم", "گوگل کروم", "chrome"), "chrome"),
    (("اج", "مایکروسافت اج", "edge"), "msedge"),
    (("فایرفاکس", "firefox"), "firefox"),
    (("نوت پد", "نوتپد", "دفترچه یادداشت", "notepad"), "notepad"),
    (("ماشین حساب", "حسابگر", "calculator"), "calc"),
    (("پینت", "paint"), "mspaint"),
    (("تنظیمات ویندوز", "تنظیمات", "ستینگ", "settings"), "ms-settings:"),
    (("وای فای", "اینترنت", "شبکه"), "ms-settings:network-wifi"),
    (("بلوتوث",), "ms-settings:bluetooth"),
    (("تسک منیجر", "تسک منجر", "مدیریت وظایف", "task manager"), "taskmgr"),
    (("ترمینال", "سی ام دی", "cmd", "خط فرمان"), "cmd"),
    (("کنترل پنل", "control panel"), "control"),
    (("فایل اکسپلورر", "اکسپلورر", "فایل ها", "مای کامپیوتر", "این کامپیوتر", "explorer"), "explorer"),
    (("دانلودها", "دانلود ها", "پوشه دانلود", "downloads"), "@Downloads"),
    (("اسناد", "داکیومنت ها", "documents"), "@Documents"),
    (("عکس ها", "تصاویر", "پیکچرز", "pictures"), "@Pictures"),
    (("آهنگ ها", "موزیک ها", "موسیقی", "music"), "@Music"),
    (("ویدیو ها", "فیلم ها", "videos"), "@Videos"),
    (("دسکتاپ", "desktop"), "@Desktop"),
    (("ورد", "word"), "winword"),
    (("اکسل", "excel"), "excel"),
    (("پاورپوینت", "powerpoint"), "powerpnt"),
    (("تلگرام", "telegram"), "tg://"),
    (("اسپاتیفای", "spotify"), "spotify:"),
    (("فروشگاه", "مایکروسافت استور", "store"), "ms-windows-store:"),
    (("دوربین", "camera"), "microsoft.windows.camera:"),
    (("تقویم", "calendar"), "outlookcal:"),
    (("نقشه", "نقشه ها", "maps"), "bingmaps:"),
]
SITES = [
    (("یوتیوب", "youtube"), "https://www.youtube.com"),
    (("گوگل", "google"), "https://www.google.com"),
    (("جیمیل", "ایمیل", "gmail"), "https://mail.google.com"),
    (("اینستاگرام", "اینستا", "instagram"), "https://www.instagram.com"),
    (("گیت هاب", "گیتهاب", "github"), "https://github.com"),
    (("آپارات", "aparat"), "https://www.aparat.com"),
    (("دیجی کالا", "دیجیکالا"), "https://www.digikala.com"),
    (("ویکی پدیا", "ویکیپدیا", "wikipedia"), "https://fa.wikipedia.org"),
    (("چت جی پی تی", "چت جیپیتی", "chatgpt"), "https://chatgpt.com"),
    (("ایکس", "توییتر", "twitter"), "https://x.com"),
    (("واتساپ", "whatsapp"), "https://web.whatsapp.com"),
    (("ترجمه گوگل", "گوگل ترنسلیت", "گوگل ترنسلیت"), "https://translate.google.com"),
]
TRANSLIT = {"فتوشاپ": "photoshop", "ایلاستریتور": "illustrator", "پریمیر": "premiere", "افتر افکت": "after effects",
            "وی اس کد": "visual studio code", "ویژوال استودیو": "visual studio", "اندروید استودیو": "android studio",
            "ال دی پلیر": "ldplayer", "وی ال سی": "vlc", "کی ام پلیر": "kmplayer", "پات پلیر": "potplayer",
            "وین رار": "winrar", "سون زیپ": "7-zip", "دیسکورد": "discord", "استیم": "steam", "زوم": "zoom",
            "اسکایپ": "skype", "آفیس": "office", "اوپرا": "opera", "بریو": "brave", "انی دسک": "anydesk",
            "بلندر": "blender", "یونیتی": "unity", "اوبی اس": "obs", "آیدی ام": "internet download manager"}


def _start_menu_items():
    dirs = [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")]
    out = []
    for d in dirs:
        if d and os.path.isdir(d):
            for f in glob.glob(os.path.join(d, "**", "*.lnk"), recursive=True):
                out.append((norm(os.path.splitext(os.path.basename(f))[0]), f))
    return out


def find_app(name):
    """Spoken app name -> something os.startfile can open, or None."""
    n = norm(name)
    for names, target in APPS + SITES:
        if n in [norm(x) for x in names]:
            if target.startswith("@"):
                return _known_folder(target[1:])
            return target
    latin = norm(TRANSLIT.get(n, n))
    items = _start_menu_items()
    for key in (latin, n):
        if not key:
            continue
        exact = [f for k, f in items if k == key]
        if exact:
            return exact[0]
        part = sorted([(len(k), f) for k, f in items if key in k and "uninstall" not in k and "حذف" not in k])
        if part:
            return part[0][1]
    return None


# ---------------------------------------------------------------- commands
OPEN_TAIL = re.compile(r"^(?:لطفا\s+)?(.+?)\s+(?:رو|را|و)?\s*(?:باز\s*کن|بازکن|اجرا\s*کن|بیار\s*بالا|بیار|باز\s*بشه)(?:\s+لطفا)?$")
OPEN_HEAD = re.compile(r"^(?:لطفا\s+)?(?:باز\s*کن|اجرا\s*کن|برو\s*به|برو\s*تو)\s+(.+)$")
SEARCH_TAIL = re.compile(r"^(?:تو\s+|در\s+)?(?:گوگل\s+)?(.+?)\s+(?:رو|را|و)?\s*(?:سرچ|جستجو|جست\s*و\s*جو|گوگل)\s*(?:کن|بکن)(?:\s+تو\s+گوگل)?$")
SEARCH_HEAD = re.compile(r"^(?:سرچ|جستجو|جست\s*و\s*جو|گوگل)\s*(?:کن|بکن)?\s+(.+)$")
YT_SEARCH = re.compile(r"^(?:تو\s+|در\s+)?یوتیوب\s+(.+?)\s+(?:رو|را|و)?\s*(?:سرچ|جستجو|پیدا|پخش)\s*(?:کن|بکن)$|^(.+?)\s+(?:رو|را|و)?\s*(?:تو|در)\s+یوتیوب\s+(?:سرچ|جستجو|پیدا|پخش)\s*(?:کن|بکن)$")
TIMER = re.compile(r"(?:تایمر|زمان\s*سنج|یادم\s*بنداز|بیدارم\s*کن)")


class Result:
    def __init__(self, ok, text, action=None, data=None):
        self.ok, self.text, self.action, self.data = ok, text, action, data

    def __repr__(self):
        return f"Result({self.ok}, {self.text!r}, {self.action!r}, {self.data!r})"


def parse(text):
    """Turn a spoken command into a Result describing what to do (nothing is executed here)."""
    t = norm(text)
    if not t:
        return Result(False, "چیزی نشنیدم")
    words = t.split()

    # time and date
    if re.search(r"ساعت\s*(?:چنده|چند\s*است|چند\s*هست|رو\s*بگو)", t) or t in ("ساعت", "ساعت چند"):
        now = time.localtime()
        return Result(True, f"ساعت {fa(time.strftime('%H:%M', now))}", "say")
    if re.search(r"(?:امروز\s*چندمه|امروز\s*چه\s*روزیه|تاریخ\s*امروز|تاریخ\s*(?:چنده|رو\s*بگو)|^تاریخ$|چندم\s*(?:ماهه|هست))", t):
        return Result(True, today_text(), "say")

    # timer: «تایمر پنج دقیقه»، «ده دقیقه دیگه یادم بنداز»، «یک و نیم ساعت تایمر بذار»
    if TIMER.search(t):
        secs = 0
        for i, w in enumerate(words):
            if w in ("دقیقه", "ثانیه", "ساعت"):
                j = i - 1
                while j >= 0 and (words[j] in ONES or words[j] == "و" or re.fullmatch(r"\d+(\.\d+)?", words[j])):
                    j -= 1
                v, used = parse_number(words[j + 1:i])
                if v:
                    secs += v * {"ثانیه": 1, "دقیقه": 60, "ساعت": 3600}[w]
        if secs <= 0:
            return Result(False, "بگو چند دقیقه؛ مثلاً «تایمر پنج دقیقه»")
        m = re.search(r"(?:برای|واسه)\s+(.+)$", t)
        label = m.group(1) if m else ""
        return Result(True, f"تایمر {_dur(secs)} شروع شد", "timer", {"secs": int(secs), "label": label})

    # media and volume
    if re.search(r"صدا\s*(?:رو|را)?\s*(?:زیاد|بلند|بیشتر)", t) or t in ("بلندتر", "صدا بالا"):
        return Result(True, "صدا زیاد شد", "keys", ["volume up"] * 5)
    if re.search(r"صدا\s*(?:رو|را)?\s*(?:کم|آروم|آرام|کمتر)", t) or t in ("آرومتر", "آروم تر", "صدا پایین"):
        return Result(True, "صدا کم شد", "keys", ["volume down"] * 5)
    if re.search(r"(?:صدا\s*(?:رو|را)?\s*(?:قطع|ببند|بی\s*صدا)|بی\s*صدا\s*کن|میوت)", t):
        return Result(True, "صدا قطع/وصل شد", "keys", ["volume mute"])
    if re.search(r"(?:آهنگ|ترک|موزیک)\s*(?:بعدی|بعد)|^بعدی$", t):
        return Result(True, "آهنگ بعدی", "keys", ["next track"])
    if re.search(r"(?:آهنگ|ترک|موزیک)\s*(?:قبلی|قبل)|^قبلی$", t):
        return Result(True, "آهنگ قبلی", "keys", ["previous track"])
    if re.search(r"(?:مکث|توقف|استپ|پاز|پلی|ادامه\s*بده|پخش\s*کن)$", t) and len(words) <= 3:
        return Result(True, "پخش/مکث", "keys", ["play/pause media"])

    # system
    if re.search(r"(?:قفل\s*کن|کامپیوتر\s*(?:رو|را)?\s*قفل|لاک\s*کن)", t):
        return Result(True, "کامپیوتر قفل شد", "lock")
    if re.search(r"(?:اسکرین\s*شات|عکس\s*از\s*صفحه|اسکرینشات|اسکرین)", t):
        return Result(True, "یک کادر دور جایی که می‌خواهی بکش", "open", "ms-screenclip:")
    if re.search(r"(?:همه\s*(?:پنجره|برنامه)\s*ها\s*(?:رو|را)?\s*کوچیک|دسکتاپ\s*(?:رو|را)?\s*نشون|برو\s*دسکتاپ)", t):
        return Result(True, "دسکتاپ", "keys", ["windows+d"])

    # youtube search before generic search/open
    m = YT_SEARCH.match(t)
    if m:
        q = (m.group(1) or m.group(2) or "").strip()
        if q:
            return Result(True, f"یوتیوب: {q}", "url",
                          "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q))
    m = SEARCH_TAIL.match(t) or SEARCH_HEAD.match(t)
    if m:
        q = m.group(1).strip()
        return Result(True, f"جست‌وجو: {q}", "url", "https://www.google.com/search?q=" + urllib.parse.quote(q))
    m = OPEN_TAIL.match(t) or OPEN_HEAD.match(t)
    if m:
        name = m.group(1).strip()
        name = re.sub(r"^(?:برنامه|اپ|سایت|پوشه|فولدر)\s+", "", name)
        target = find_app(name)
        if target:
            return Result(True, f"باز شد: {name}", "url" if target.startswith("http") else "open", target)
        return Result(False, f"«{name}» را روی این کامپیوتر پیدا نکردم", "suggest",
                      "https://www.google.com/search?q=" + urllib.parse.quote(name))
    # a bare app or site name («کروم»، «یوتیوب»)
    if len(words) <= 3:
        target = find_app(t)
        if target:
            return Result(True, f"باز شد: {t}", "url" if target.startswith("http") else "open", target)
    return Result(False, f"این را نفهمیدم: «{text.strip()}»", "suggest",
                  "https://www.google.com/search?q=" + urllib.parse.quote(text.strip()))


def _dur(secs):
    secs = int(secs)
    h, m, s = secs // 3600, secs % 3600 // 60, secs % 60
    parts = []
    if h:
        parts.append(f"{fa(h)} ساعت")
    if m:
        parts.append(f"{fa(m)} دقیقه")
    if s:
        parts.append(f"{fa(s)} ثانیه")
    return " و ".join(parts) or "۰ ثانیه"


def execute(r):
    """Run a parsed command on Windows. Timers are handled by the UI (they need a clock)."""
    try:
        if r.action == "open":
            if sys.platform == "win32":
                os.startfile(r.data)
            else:
                webbrowser.open(r.data)
        elif r.action == "url":
            webbrowser.open(r.data)
        elif r.action == "keys":
            import keyboard
            for k in r.data:
                keyboard.send(k)
                time.sleep(0.03)
        elif r.action == "lock" and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.LockWorkStation()
        return True
    except Exception as e:
        r.ok, r.text = False, f"اجرا نشد: {e}"
        return False


EXAMPLES = ["کروم رو باز کن", "دانلودها رو باز کن", "هوای تهران رو سرچ کن", "تو یوتیوب آهنگ شادمهر رو پیدا کن",
            "ساعت چنده", "امروز چندمه", "تایمر ده دقیقه", "صدا رو کم کن", "آهنگ بعدی", "اسکرین شات", "قفل کن"]
