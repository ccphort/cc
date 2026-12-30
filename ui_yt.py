# -*- coding: utf-8 -*-
"""صفحهٔ «دانلودر یوتیوب» و پنجرهٔ کوچک انتخاب کیفیت."""
import os
import threading
import time
import traceback

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPixmap, QDesktopServices, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog, QSystemTrayIcon,
                               QFrame)
from qfluentwidgets import (FluentIcon as FIF, SettingCardGroup, SettingCard, SwitchButton, ComboBox,
                            PushButton, PrimaryPushButton, TransparentToolButton, CardWidget, SubtitleLabel,
                            BodyLabel, CaptionLabel, StrongBodyLabel, ProgressBar, LineEdit, isDarkTheme,
                            IndeterminateProgressRing)

import core
import ytdl
from core import log
from ui import page_shell, Emoji, emo, fmt_bytes, fa_digits, key_label

MAX_PARALLEL = 2
COOKIE_BROWSERS = {"auto": "خودکار (پیشنهادی)", "off": "خاموش", "firefox": "Firefox", "chrome": "Chrome",
                   "edge": "Edge", "brave": "Brave", "opera": "Opera", "file": "فایل cookies.txt"}
DEFAULT_Q = {"best": "بهترین کیفیت موجود", "2160": "4K (2160p)", "1440": "2K (1440p)",
             "1080": "1080p (Full HD)", "720": "720p (HD)", "480": "480p", "360": "360p",
             "audio": "فقط صدا (MP3)"}


def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return fa_digits(f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")


def rounded_pixmap(pm, w, h, r=10):
    pm = pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, w, h, r, r)
    p.setClipPath(path)
    p.drawPixmap((w - pm.width()) // 2, (h - pm.height()) // 2, pm)
    p.end()
    return out


# ================================================================ manager
class YtManager:
    """Owns the jobs; lives on the main window (win.yt)."""

    def __init__(self, win):
        self.win = win
        self.eng = win.engine
        self.jobs = []          # dicts: url, title, quality, card, dl, state
        self.picker = None

    @property
    def cfg(self):
        return self.eng.cfg

    def folder(self):
        f = self.cfg.get("yt_folder") or ytdl.default_folder()
        return f

    def notify(self, title, text, error=False):
        tray = getattr(self.win, "tray", None)
        if tray:
            tray.showMessage(title, text, QSystemTrayIcon.Warning if error else QSystemTrayIcon.Information, 5000)
        if self.win.isVisible():
            self.win.toast(text, "error" if error else "info", 4000)

    # ---------- entry points
    def from_clipboard(self):
        text = QGuiApplication.clipboard().text()
        url = ytdl.find_url(text)
        if not url:
            self.notify("دانلودر یوتیوب", "لینک یوتیوب در کلیپ‌بورد نیست؛ اول لینک ویدیو را کپی کن.", True)
            return
        self.request(url)

    def request(self, url):
        if not ytdl.tools_ready():
            self.win.show_window()
            self.win.switchTo(self.win.yt_page)
            self.win.toast("اول از همین صفحه «نصب ابزارهای دانلود» را بزن (یک بار برای همیشه).", "warning", 6000)
            return
        if any(j["url"] == url and j["state"] in ("queued", "running") for j in self.jobs):
            self.notify("دانلودر یوتیوب", "این ویدیو همین حالا در حال دانلود است.")
            return
        if self.cfg.get("yt_ask", True):
            if self.picker:
                self.picker.close()
            self.picker = Picker(self, url)
            self.picker.show_centered()
        else:
            self.add(url, self.cfg.get("yt_quality", "1080"), None)

    # ---------- jobs
    def add(self, url, quality, info, folder=None, group="yt", extra=None):
        job = {"url": url, "quality": quality, "title": (info or {}).get("title") or url,
               "state": "queued", "dl": None, "path": "", "info": info, "folder": folder or self.folder(),
               "group": group, "id": f"job{time.time_ns()}", "progress": 0, "status": "",
               "thumb": (info or {}).get("thumbnail") or (extra or {}).get("thumb", ""),
               "subtitle": (extra or {}).get("subtitle", ""), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.jobs.append(job)
        self._status(job)
        if group == "yt":
            self.notify("دانلود شروع شد", f"{job['title']} — {DEFAULT_Q.get(quality, quality)}")
        if not info and group == "yt":
            threading.Thread(target=self._fill_title, args=(job,), daemon=True).start()
        self.render(group)
        self.pump()
        return job

    # ---------- collection views (one per group: yt = downloader page, song = song finder)
    views = {}

    def register_view(self, group, view):
        self.views[group] = view
        self.render(group)

    def recent_key(self, group):
        return "yt_recent" if group == "yt" else "song_downloads"

    def items(self, group):
        out = []
        for j in self.jobs:
            if j["group"] != group or j["state"] == "done":
                continue
            acts = []
            if j["state"] in ("queued", "running"):
                acts.append((FIF.CLOSE, "لغو دانلود", lambda j=j: self.cancel(j), False))
            else:
                acts.append((FIF.SYNC, "دوباره", lambda j=j: self.retry(j), True))
                acts.append((FIF.DELETE, "پاک کردن از فهرست", lambda j=j: self.drop_job(j), False))
            out.append({"key": j["id"], "title": j["title"], "subtitle": j.get("subtitle", ""),
                        "time": j["time"], "thumb": j.get("thumb", ""), "thumb_ratio": "wide" if group == "yt" else "square",
                        "emoji": "musical_note" if j["quality"] == "audio" else "film_frames",
                        "state": j["state"], "progress": j.get("progress", 0), "status": j.get("status", ""),
                        "actions": acts})
        for r in self.cfg.get(self.recent_key(group), []):
            path = r.get("path", "")
            exists = bool(path) and os.path.exists(path)
            acts = []
            if exists:
                acts.append((FIF.PLAY, "پخش", lambda p=path: QDesktopServices.openUrl(QUrl.fromLocalFile(p)), "main"))
                acts.append((FIF.FOLDER, "نمایش در پوشه", lambda p=path: open_in_folder(p), False))
            acts.append((FIF.DELETE, "پاک کردن از فهرست (فایل پاک نمی‌شود)",
                         lambda r=r, g=group: self.forget(g, r), False))
            q = DEFAULT_Q.get(r.get("quality"), r.get("quality", ""))
            sub = r.get("subtitle") or q
            out.append({"key": "r" + (r.get("time", "") + r.get("title", "")), "title": r.get("title", ""),
                        "subtitle": fa_digits(f"{sub}  ·  {r.get('time', '')[:16]}") + ("" if exists else "  ·  فایل پیدا نشد"),
                        "time": r.get("time", ""), "thumb": r.get("thumb", ""),
                        "thumb_ratio": "wide" if group == "yt" else "square",
                        "emoji": "musical_note" if r.get("quality") == "audio" else "film_frames",
                        "state": "done", "actions": acts,
                        "open": (lambda p=path: QDesktopServices.openUrl(QUrl.fromLocalFile(p))) if exists else None})
        return out

    def render(self, group):
        v = self.views.get(group)
        if v is not None:
            v.set_items(self.items(group))

    def _status(self, job, pct=None, speed="", eta="", stage=""):
        q = DEFAULT_Q.get(job["quality"], job["quality"])
        st = job["state"]
        if st == "running" and pct is not None:
            s = f"{stage}  ·  {pct:.0f}٪"
            if speed and "N/A" not in speed:
                s += f"  ·  {speed.replace('MiB/s', ' مگ/ثانیه').replace('KiB/s', ' کیلو/ثانیه')}"
            if eta and eta not in ("NA", "N/A", "Unknown"):
                s += f"  ·  {eta} مانده"
            job["status"] = fa_digits(s)
            job["progress"] = int(pct * 10)
        else:
            job["status"] = {"queued": f"در صف  ·  {q}", "running": f"شروع دانلود  ·  {q}", "cancelled": "لغو شد",
                             "error": "دانلود نشد: " + job.get("error", "")}.get(st, "")

    def drop_job(self, job):
        if job in self.jobs:
            self.jobs.remove(job)
        self.render(job["group"])

    def forget(self, group, r):
        rec = self.cfg.get(self.recent_key(group), [])
        if r in rec:
            rec.remove(r)
            self.eng.save()
        self.render(group)

    def _fill_title(self, job):
        try:
            info = ytdl.probe(job["url"], self.cfg)
            job["title"] = info["title"]
            job["thumb"] = job.get("thumb") or info.get("thumbnail", "")
            self.eng.call(lambda: self.render(job["group"]))
        except Exception:
            pass

    def pump(self):
        running = sum(1 for j in self.jobs if j["state"] == "running")
        for j in self.jobs:
            if running >= MAX_PARALLEL:
                break
            if j["state"] == "queued":
                self.start(j)
                running += 1

    def start(self, job):
        job["state"] = "running"
        self._status(job)

        def prog(pct, speed, eta, stage):
            def ui():
                if job["state"] != "running":
                    return
                self._status(job, pct, speed, eta, stage)
                v = self.views.get(job["group"])
                if v is not None:
                    v.update_item(job["id"])
            self.eng.call(ui)

        def done(ok, msg):
            def ui():
                if ok:
                    job["state"], job["path"] = "done", msg
                    self.remember(job)
                    self.notify("دانلود تمام شد ✓", job["title"])
                elif msg == "cancelled":
                    job["state"] = "cancelled"
                else:
                    job["state"], job["error"] = "error", msg
                    self.notify("دانلود نشد", msg, True)
                self._status(job)
                self.render(job["group"])
                self.pump()
            self.eng.call(ui)

        job["dl"] = ytdl.Download(job["url"], job["quality"], job["folder"], dict(self.cfg), prog, done)
        job["dl"].start()
        self.render(job["group"])

    def cancel(self, job):
        if job["state"] == "queued":
            job["state"] = "cancelled"
            self._status(job)
            self.render(job["group"])
        elif job["dl"]:
            job["dl"].cancel()

    def retry(self, job):
        job["state"] = "queued"
        job["progress"] = 0
        self._status(job)
        self.render(job["group"])
        self.pump()

    def remember(self, job):
        rec = self.cfg.setdefault(self.recent_key(job["group"]), [])
        rec.insert(0, {"title": job["title"], "path": job["path"], "quality": job["quality"],
                       "url": job["url"], "thumb": job.get("thumb", ""), "subtitle": job.get("subtitle", ""),
                       "time": time.strftime("%Y-%m-%d %H:%M:%S")})
        del rec[200:]
        if job in self.jobs:
            self.jobs.remove(job)
        self.eng.save()


def open_in_folder(p):
    if p and os.path.exists(p) and os.name == "nt":
        import subprocess
        subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p) if p else os.path.expanduser("~")))


# ================================================================ quick picker
class Picker(QWidget):
    """Small always-on-top window: video info + quality + download."""

    def __init__(self, mgr, url, autoload=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.mgr, self.url, self.info = mgr, url, None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedWidth(460)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        self.card = QFrame()
        self.card.setObjectName("pickerCard")
        dark = isDarkTheme()
        self.card.setStyleSheet(
            "#pickerCard{background:%s;border:1px solid %s;border-radius:14px}"
            % (("#1E1E1E", "#3A3A3A") if dark else ("#FFFFFF", "#DADADA")))
        outer.addWidget(self.card)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(Emoji("clapper_board", 28))
        t = StrongBodyLabel("دانلود از یوتیوب")
        head.addWidget(t)
        head.addStretch(1)
        x = TransparentToolButton(FIF.CLOSE)
        x.clicked.connect(self.close)
        head.addWidget(x)
        lay.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.thumb = QLabel()
        self.thumb.setFixedSize(160, 90)
        self.thumb.setStyleSheet("background:%s;border-radius:10px" % ("#2B2B2B" if dark else "#EEEEEE"))
        row.addWidget(self.thumb)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.title = BodyLabel("در حال گرفتن اطلاعات ویدیو...")
        self.title.setWordWrap(True)
        self.meta = CaptionLabel("")
        col.addWidget(self.title)
        col.addWidget(self.meta)
        col.addStretch(1)
        row.addLayout(col, 1)
        lay.addLayout(row)
        self.ring = IndeterminateProgressRing()
        self.ring.setFixedSize(28, 28)
        lay.addWidget(self.ring, 0, Qt.AlignHCenter)
        qrow = QHBoxLayout()
        qrow.addWidget(BodyLabel("کیفیت:"))
        self.combo = ComboBox()
        self.combo.setMinimumWidth(250)
        self.combo.setEnabled(False)
        qrow.addWidget(self.combo, 1)
        self.size_lbl = CaptionLabel("")
        self.size_lbl.setMinimumWidth(90)
        qrow.addWidget(self.size_lbl)
        lay.addLayout(qrow)
        frow = QHBoxLayout()
        self.folder_lbl = CaptionLabel("")
        self.folder_lbl.setWordWrap(True)
        fb = PushButton(FIF.FOLDER, "تغییر پوشه")
        fb.clicked.connect(self.pick_folder)
        frow.addWidget(self.folder_lbl, 1)
        frow.addWidget(fb)
        lay.addLayout(frow)
        brow = QHBoxLayout()
        brow.addStretch(1)
        cancel = PushButton("لغو")
        cancel.clicked.connect(self.close)
        self.go = PrimaryPushButton(FIF.DOWNLOAD, "دانلود")
        self.go.setEnabled(False)
        self.go.clicked.connect(self.download)
        brow.addWidget(cancel)
        brow.addWidget(self.go)
        lay.addLayout(brow)
        self.keys = []
        self.update_folder()
        if autoload:
            threading.Thread(target=self.load, daemon=True).start()

    def update_folder(self):
        self.folder_lbl.setText("ذخیره در: \u202A" + self.mgr.folder() + "\u202C")

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "پوشهٔ ذخیرهٔ ویدیوها", self.mgr.folder())
        if d:
            self.mgr.cfg["yt_folder"] = os.path.normpath(d)
            self.mgr.eng.save()
            self.update_folder()
            if hasattr(self.mgr.win, "yt_folder_btn"):
                self.mgr.win.yt_folder_btn.setText(self.mgr.folder())

    def show_centered(self):
        self.adjustSize()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2 - 80)
        self.show()
        self.raise_()
        self.activateWindow()
        if os.name == "nt":     # take focus from the browser so Enter/Esc work right away
            try:
                import ctypes
                u = ctypes.windll.user32
                k = ctypes.windll.kernel32
                hwnd = int(self.winId())
                fg = u.GetForegroundWindow()
                t1 = u.GetWindowThreadProcessId(fg, None)
                t2 = k.GetCurrentThreadId()
                if t1 != t2:
                    u.AttachThreadInput(t1, t2, True)
                u.BringWindowToTop(hwnd)
                u.SetForegroundWindow(hwnd)
                if t1 != t2:
                    u.AttachThreadInput(t1, t2, False)
            except Exception:
                log(traceback.format_exc())

    def load(self):
        try:
            info = ytdl.probe(self.url, self.mgr.cfg)
            thumb = ytdl.fetch_bytes(info["thumbnail"]) if info.get("thumbnail") else b""
            self.mgr.eng.call(lambda: self.loaded(info, thumb))
        except Exception as e:
            log(traceback.format_exc())
            msg = str(e)
            self.mgr.eng.call(lambda: self.failed(msg))

    def loaded(self, info, thumb):
        if not self.isVisible():
            return
        self.info = info
        self.ring.hide()
        self.title.setText(info["title"])
        self.meta.setText(" · ".join(x for x in (info.get("uploader"), fmt_dur(info.get("duration"))) if x))
        if thumb:
            pm = QPixmap()
            if pm.loadFromData(thumb):
                self.thumb.setPixmap(rounded_pixmap(pm, 160, 90))
        self.keys = []
        self.sizes = []
        want = self.mgr.cfg.get("yt_quality", "1080")
        sel = 0
        for key, label, size in info["qualities"]:
            self.keys.append(key)
            self.sizes.append(size)
            self.combo.addItem(label)
        order = [k for k in ytdl.QUALITIES]
        if want == "best":
            sel = 0
        elif want in self.keys:
            sel = self.keys.index(want)
        else:   # highest available not above the wanted one
            for i, k in enumerate(self.keys):
                if k != "audio" and want != "audio" and int(k) <= int(want or 1080):
                    sel = i
                    break
            else:
                sel = len(self.keys) - 1 if want == "audio" else 0
        self.combo.currentIndexChanged.connect(self.show_size)
        self.combo.setCurrentIndex(sel)
        self.show_size(sel)
        self.combo.setEnabled(True)
        self.go.setEnabled(True)
        self.go.setFocus()
        self.adjustSize()

    def show_size(self, i):
        size = self.sizes[i] if 0 <= i < len(self.sizes) else 0
        self.size_lbl.setText(fa_digits(f"حدود {fmt_bytes(size)}") if size else "")

    def failed(self, msg):
        if not self.isVisible():
            return
        self.ring.hide()
        self.title.setText("اطلاعات ویدیو گرفته نشد")
        self.meta.setText(msg)
        self.meta.setWordWrap(True)
        self.adjustSize()

    def download(self):
        if not self.info:
            return
        q = self.keys[self.combo.currentIndex()]
        self.mgr.add(self.info.get("url") or self.url, q, self.info)
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.go.isEnabled():
            self.download()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.mgr.picker is self:
            self.mgr.picker = None
        super().closeEvent(e)


# ================================================================ job card
# ================================================================ page
def build_downloader(win):
    eng = win.engine
    cfg = eng.cfg
    win.yt = YtManager(win)
    area, lay = page_shell("yt", "دانلودر یوتیوب", "clapper_board")
    def intro_text(k):
        return (f"لینک ویدیوی یوتیوب را کپی کن و کلید {key_label(k)} را بزن؛ "
                "کیفیت را انتخاب می‌کنی و فایل در پوشه‌ای که تعیین کرده‌ای ذخیره می‌شود. "
                "موتور دانلود yt-dlp است؛ رایگان و متن‌باز.")
    import ui_theme
    hero = ui_theme.page_hero(area, lay, "دانلودر یوتیوب", intro_text(cfg.get("yt_hotkey", "ctrl+alt+d")),
                              "clapper_board", "film_frames")
    win.yt_intro = hero.sub

    # ---- tools card
    tc = CardWidget()
    tl = QVBoxLayout(tc)
    tl.setContentsMargins(20, 16, 20, 16)
    top = QHBoxLayout()
    top.addWidget(Emoji("package", 40))
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(SubtitleLabel("ابزارهای دانلود"))
    tools_status = CaptionLabel("")
    tools_status.setWordWrap(True)
    col.addWidget(tools_status)
    top.addLayout(col, 1)
    install_btn = PrimaryPushButton(FIF.DOWNLOAD, "نصب ابزارهای دانلود")
    stop_btn = PushButton(FIF.PAUSE, "توقف")
    upd_btn = PushButton(FIF.SYNC, "به‌روزرسانی yt-dlp")
    upd_btn.setToolTip("یوتیوب گاهی تغییر می‌کند؛ اگر دانلود خطا داد این دکمه را بزن")
    for b in (install_btn, stop_btn, upd_btn):
        top.addWidget(b, 0, Qt.AlignVCenter)
    tl.addLayout(top)
    bar = ProgressBar()
    bar.setRange(0, 1000)
    bar_text = CaptionLabel("")
    tl.addWidget(bar)
    tl.addWidget(bar_text)
    lay.addWidget(tc)
    state = {"inst": None}

    def refresh_tools():
        ok = ytdl.tools_ready()
        busy = state["inst"] is not None
        missing = [t[1] for t in ytdl.TOOLS if not ytdl.tool_ok(t[0])]
        if ok:
            v = ytdl.ytdlp_version() if os.name == "nt" else ""
            tools_status.setText("✓ نصب شده و آماده" + (f"  ·  yt-dlp {v}" if v else ""))
        elif busy:
            tools_status.setText("در حال دانلود ابزارها (حدود ۱۶۵ مگابایت، فقط یک بار)...")
        else:
            tools_status.setText("نصب نشده — حدود ۱۶۵ مگابایت، فقط یک بار: " + "، ".join(missing))
        install_btn.setVisible(not ok and not busy)
        stop_btn.setVisible(busy)
        upd_btn.setVisible(ok and not busy)
        bar.setVisible(busy)
        bar_text.setVisible(busy)
    win.yt_refresh_tools = refresh_tools

    def install():
        def prog(done, total, speed, title):
            def ui():
                bar.setValue(int(1000 * done / max(total, 1)))
                s = f"{title}  ·  {fmt_bytes(done)} از {fmt_bytes(total)}"
                if speed > 0:
                    s += f"  ·  {speed / 1024:.0f} کیلوبایت بر ثانیه"
                bar_text.setText(fa_digits(s))
            eng.call(ui)

        def done(ok, msg):
            def ui():
                state["inst"] = None
                if ok:
                    win.toast("ابزارهای دانلود نصب شد؛ حالا لینک را کپی کن و کلید میانبر را بزن", "success", 5000)
                elif msg == "cancelled":
                    win.toast("متوقف شد؛ دفعهٔ بعد از همان‌جا ادامه می‌دهد", "info", 3000)
                else:
                    win.toast("دانلود ابزارها نشد: اینترنت یا فیلترشکن را چک کن و دوباره بزن", "error", 7000)
                refresh_tools()
            eng.call(ui)

        state["inst"] = ytdl.ToolsInstaller(prog, done)
        bar.setValue(0)
        bar_text.setText("در حال اتصال...")
        state["inst"].start()
        refresh_tools()

    def stop():
        if state["inst"]:
            state["inst"].stop()

    def update():
        upd_btn.setEnabled(False)
        upd_btn.setText("در حال بررسی...")

        def done(ok, msg):
            def ui():
                upd_btn.setEnabled(True)
                upd_btn.setText("به‌روزرسانی yt-dlp")
                win.toast(f"yt-dlp {msg}" if ok else "به‌روزرسانی yt-dlp نشد: " + msg,
                          "success" if ok else "error", 4000)
                refresh_tools()
            eng.call(ui)
        ytdl.update_ytdlp(done)

    install_btn.clicked.connect(install)
    stop_btn.clicked.connect(stop)
    upd_btn.clicked.connect(update)
    refresh_tools()

    # ---- manual link
    mc = CardWidget()
    ml = QHBoxLayout(mc)
    ml.setContentsMargins(16, 12, 16, 12)
    link = LineEdit()
    link.setPlaceholderText("لینک ویدیوی یوتیوب را اینجا بچسبان")
    link.setClearButtonEnabled(True)
    link.setLayoutDirection(Qt.LeftToRight)
    go = PrimaryPushButton(FIF.DOWNLOAD, "دانلود")

    def manual():
        url = ytdl.find_url(link.text())
        if not url:
            win.toast("این لینک یوتیوب نیست", "warning", 2500)
            return
        link.clear()
        win.yt.request(url)
    go.clicked.connect(manual)
    link.returnPressed.connect(manual)
    ml.addWidget(link, 1)
    ml.addWidget(go)
    lay.addWidget(mc)

    # ---- downloads
    from ui_collection import CollectionView
    lay.addSpacing(4)
    dv = CollectionView(cfg, eng.save, "yt", "دانلودها", "inbox_tray", search=True,
                        empty_text="هنوز چیزی دانلود نشده.", caller=eng.call, grid_w=230, default_mode="grid")
    lay.addWidget(dv)
    win.yt.register_view("yt", dv)

    # ---- settings
    g = SettingCardGroup("تنظیمات دانلودر")

    def card(icon, title, content, widget):
        c = SettingCard(emo(icon), title, content)
        c.iconLabel.setFixedSize(24, 24)
        c.hBoxLayout.setContentsMargins(16, 0, 16, 0)
        c.hBoxLayout.addWidget(widget, 0, Qt.AlignVCenter)
        c.hBoxLayout.addSpacing(16)
        g.addSettingCard(c)
        return c

    win.yt_folder_btn = PushButton(FIF.FOLDER, win.yt.folder())
    win.yt_folder_btn.setMaximumWidth(360)

    def pick_folder():
        d = QFileDialog.getExistingDirectory(win, "پوشهٔ ذخیرهٔ ویدیوها", win.yt.folder())
        if d:
            cfg["yt_folder"] = os.path.normpath(d)
            eng.save()
            win.yt_folder_btn.setText(win.yt.folder())
    win.yt_folder_btn.clicked.connect(pick_folder)
    card("file_folder", "پوشهٔ ذخیره", "ویدیوها و آهنگ‌ها اینجا ذخیره می‌شوند", win.yt_folder_btn)

    hk = PushButton(key_label(cfg.get("yt_hotkey", "ctrl+alt+d")))
    hk.setMinimumWidth(160)

    def change_hk():
        hk.setText("کلیدها را با هم بزن...")
        hk.setEnabled(False)

        def done(name):
            hk.setText(key_label(name))
            hk.setEnabled(True)
            intro.setText(intro_text(name))
            win.toast(f"کلید دانلود: {key_label(name)}", "success", 2500)
        eng.capture_yt_hotkey(done)
    hk.clicked.connect(change_hk)
    card("keyboard", "کلید میانبر دانلود", "مثلاً Ctrl+Alt+D (روی دکمه بزن و کلیدها را با هم فشار بده)", hk)

    qc = ComboBox()
    qkeys = list(DEFAULT_Q)
    qc.addItems([DEFAULT_Q[k] for k in qkeys])
    cur = cfg.get("yt_quality", "1080")
    qc.setCurrentIndex(qkeys.index(cur) if cur in qkeys else 3)
    qc.setMinimumWidth(220)

    def set_q(i):
        cfg["yt_quality"] = qkeys[i]
        eng.save()
    qc.currentIndexChanged.connect(set_q)
    card("sparkles", "کیفیت پیش‌فرض", "اگر این کیفیت نبود، بهترین کیفیت پایین‌تر انتخاب می‌شود", qc)

    ask = SwitchButton()
    ask.setOnText("روشن")
    ask.setOffText("خاموش")
    ask.setChecked(bool(cfg.get("yt_ask", True)))

    def set_ask(v):
        cfg["yt_ask"] = bool(v)
        eng.save()
    ask.checkedChanged.connect(set_ask)
    card("bullseye", "هر بار کیفیت را بپرس", "خاموش باشد، بی‌سؤال با کیفیت پیش‌فرض دانلود می‌کند", ask)

    if cfg.get("yt_cookies_browser", "auto") in ("",) + ytdl.CHROMIUM and not cfg.get("yt_cookie_migrated"):
        cfg["yt_cookies_browser"] = "auto"      # Chrome/Edge cookies can't be read (v1.6.0 default was off)
        cfg["yt_cookie_migrated"] = True
        eng.save()
    ck = ComboBox()
    ckeys = list(COOKIE_BROWSERS)
    ck.addItems([COOKIE_BROWSERS[k] for k in ckeys])
    cc = cfg.get("yt_cookies_browser", "auto")
    ck.setCurrentIndex(ckeys.index(cc) if cc in ckeys else 0)
    ck.setMinimumWidth(190)

    def set_ck(i):
        k = ckeys[i]
        if k == "file":
            f, _ = QFileDialog.getOpenFileName(win, "فایل cookies.txt", os.path.expanduser("~"),
                                               "Cookies (*.txt);;All files (*)")
            if not f:
                ck.setCurrentIndex(ckeys.index(cfg.get("yt_cookies_browser", "auto"))
                                   if cfg.get("yt_cookies_browser", "auto") in ckeys else 0)
                return
            cfg["yt_cookies_file"] = os.path.normpath(f)
        cfg["yt_cookies_browser"] = k
        eng.save()
        if k in ytdl.CHROMIUM:
            win.toast("Chrome و Edge کوکی‌ها را قفل و رمزگذاری می‌کنند و معمولاً خوانده نمی‌شوند؛ "
                      "اگر نشد، خودش بدون کوکی یا با Firefox امتحان می‌کند.", "warning", 7000)
    ck.currentIndexChanged.connect(set_ck)
    card("cookie", "کوکی مرورگر", "فقط برای خطای «ثابت کن ربات نیستی». «خودکار» اول بدون کوکی و بعد با Firefox "
         "امتحان می‌کند؛ مرورگری که با آن یوتیوب می‌بینی مهم نیست", ck)

    px = LineEdit()
    px.setPlaceholderText("خالی = تنظیم ویندوز")
    px.setText(cfg.get("yt_proxy", ""))
    px.setLayoutDirection(Qt.LeftToRight)
    px.setMinimumWidth(240)

    def set_px():
        cfg["yt_proxy"] = px.text().strip()
        eng.save()
    px.editingFinished.connect(set_px)
    card("globe_with_meridians", "پراکسی (اختیاری)", "مثلاً http://127.0.0.1:10809 برای v2rayN یا socks5://127.0.0.1:1080",
         px)
    lay.addWidget(g)

    lay.addStretch(1)
    return area
