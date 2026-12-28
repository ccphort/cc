# -*- coding: utf-8 -*-
"""صفحهٔ «آهنگ‌یاب»: شناختن آهنگ و دانلود نسخهٔ کامل."""
import os
import threading
import time
import traceback

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog
from qfluentwidgets import (FluentIcon as FIF, PushButton, PrimaryPushButton, TransparentToolButton, CardWidget,
                            SubtitleLabel, TitleLabel, BodyLabel, CaptionLabel, StrongBodyLabel, LineEdit,
                            IndeterminateProgressRing, isDarkTheme)

import core
import songid
import ytdl
from core import log
from ui import page_shell, Emoji, fa_digits
from ui_yt import rounded_pixmap

MEDIA_FILTER = ("صدا و ویدیو (*.mp3 *.m4a *.aac *.wav *.ogg *.opus *.flac *.wma *.amr *.mp4 *.mkv *.webm *.mov "
                "*.avi *.3gp *.ts *.m4v);;همهٔ فایل‌ها (*)")


class SourceButton(CardWidget):
    def __init__(self, emoji, title, sub, on_click):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(6)
        lay.addWidget(Emoji(emoji, 40), 0, Qt.AlignHCenter)
        t = StrongBodyLabel(title)
        t.setAlignment(Qt.AlignHCenter)
        s = CaptionLabel(sub)
        s.setAlignment(Qt.AlignHCenter)
        s.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(s)
        self.clicked.connect(on_click)


class ResultCard(CardWidget):
    def __init__(self, win, song, big=True):
        super().__init__()
        self.win, self.song = win, song
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        size = 120 if big else 56
        self.cover = QLabel()
        self.cover.setFixedSize(size, size)
        self.cover.setStyleSheet("background:%s;border-radius:10px" % ("#2B2B2B" if isDarkTheme() else "#EEEEEE"))
        lay.addWidget(self.cover, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        t = (SubtitleLabel if big else StrongBodyLabel)(song["title"])
        t.setWordWrap(True)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        a = BodyLabel(song["artist"])
        a.setTextInteractionFlags(Qt.TextSelectableByMouse)
        t.setAlignment(Qt.AlignRight)
        a.setAlignment(Qt.AlignRight)
        col.addWidget(t)
        col.addWidget(a)
        extra = " · ".join(x for x in (song.get("album"), song.get("year"), song.get("genre")) if x)
        if extra and big:
            e = CaptionLabel(extra)
            e.setWordWrap(True)
            e.setAlignment(Qt.AlignRight)
            col.addWidget(e)
        btns = QHBoxLayout()
        btns.setSpacing(6)
        dl = PrimaryPushButton(FIF.DOWNLOAD, "دانلود آهنگ کامل") if big else TransparentToolButton(FIF.DOWNLOAD)
        if not big:
            dl.setToolTip("دانلود آهنگ کامل (MP3)")
        dl.clicked.connect(self.download)
        btns.addWidget(dl)
        if big:
            for key, label in (("youtube", "یوتیوب"), ("spotify", "Spotify"), ("apple", "Apple Music")):
                u = song.get("links", {}).get(key)
                if u:
                    b = PushButton(label)
                    b.clicked.connect(lambda _=False, u=u: QDesktopServices.openUrl(QUrl(u)))
                    btns.addWidget(b)
        cp = TransparentToolButton(FIF.COPY)
        cp.setToolTip("کپی نام آهنگ")
        cp.clicked.connect(lambda: (QGuiApplication.clipboard().setText(song["query"]),
                                    win.toast("نام آهنگ کپی شد", "success", 1500)))
        btns.addWidget(cp)
        btns.addStretch(1)
        col.addLayout(btns)
        col.addStretch(1)
        lay.addLayout(col, 1)
        if song.get("cover"):
            threading.Thread(target=self._load_cover, args=(size,), daemon=True).start()

    def _load_cover(self, size):
        data = ytdl.fetch_bytes(self.song["cover"])
        if data:
            def ui():
                pm = QPixmap()
                if pm.loadFromData(data):
                    try:
                        self.cover.setPixmap(rounded_pixmap(pm, size, size, 10 if size > 60 else 8))
                    except RuntimeError:
                        pass
            self.win.engine.call(ui)

    def download(self):
        win = self.win
        if not ytdl.tools_ready():
            win.switchTo(win.yt_page)
            win.toast("برای دانلود، اول در همین صفحه «نصب ابزارهای دانلود» را بزن (یک بار).", "warning", 6000)
            return
        cfg = win.engine.cfg
        folder = cfg.get("song_folder") or songid.default_music_folder()
        win.yt.add("ytsearch1:" + self.song["query"], "audio",
                   {"title": f"{self.song['title']} — {self.song['artist']}"}, folder)
        win.toast("دانلود شروع شد؛ پیشرفتش در «دانلودر یوتیوب» دیده می‌شود", "success", 4000)


class LyricsHit(CardWidget):
    """A song found from the sung words (music site or YouTube)."""

    def __init__(self, win, hit, best=False):
        super().__init__()
        self.win, self.hit = win, hit
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        w, h = (96, 54) if hit["kind"] == "youtube" else (54, 54)
        self.cover = QLabel()
        self.cover.setFixedSize(w, h)
        self.cover.setStyleSheet("background:%s;border-radius:8px" % ("#2B2B2B" if isDarkTheme() else "#EEEEEE"))
        lay.addWidget(self.cover)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = StrongBodyLabel(hit["title"])
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignRight)
        src = CaptionLabel(("بهترین تطبیق · " if best else "") + hit["source"])
        src.setAlignment(Qt.AlignRight)
        col.addWidget(t)
        col.addWidget(src)
        lay.addLayout(col, 1)
        dl = PrimaryPushButton(FIF.DOWNLOAD, "دانلود") if best else PushButton(FIF.DOWNLOAD, "دانلود")
        dl.clicked.connect(self.download)
        op = TransparentToolButton(FIF.LINK)
        op.setToolTip("باز کردن صفحه")
        op.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(hit["page"])))
        lay.addWidget(dl)
        lay.addWidget(op)
        if hit.get("cover"):
            threading.Thread(target=self._load_cover, args=(w, h), daemon=True).start()

    def _load_cover(self, w, h):
        data = ytdl.fetch_bytes(self.hit["cover"])
        if data:
            def ui():
                pm = QPixmap()
                if pm.loadFromData(data):
                    try:
                        self.cover.setPixmap(rounded_pixmap(pm, w, h, 8))
                    except RuntimeError:
                        pass
            self.win.engine.call(ui)

    def download(self):
        win, hit = self.win, self.hit
        if not ytdl.tools_ready():
            win.switchTo(win.yt_page)
            win.toast("برای دانلود، اول در همین صفحه «نصب ابزارهای دانلود» را بزن (یک بار).", "warning", 6000)
            return
        folder = win.engine.cfg.get("song_folder") or songid.default_music_folder()

        def work():
            url = hit["page"]
            if hit["kind"] == "musicfa":
                try:
                    url = songid.musicfa_mp3(hit["page"]) or ""
                except Exception:
                    log(traceback.format_exc())
                    url = ""
                if not url:
                    win.engine.call(lambda: (QDesktopServices.openUrl(QUrl(hit["page"])),
                                             win.toast("لینک مستقیم پیدا نشد؛ صفحهٔ آهنگ باز شد", "warning", 4000)))
                    return
            win.engine.call(lambda: (win.yt.add(url, "audio", {"title": hit["title"]}, folder),
                                     win.toast("دانلود شروع شد؛ پیشرفتش در «دانلودر یوتیوب» دیده می‌شود",
                                               "success", 4000)))
        threading.Thread(target=work, daemon=True).start()


def build_songfinder(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("song", "آهنگ‌یاب", "headphone")
    intro = BodyLabel("یک فایل آهنگ یا ویدیو بده، یا بگذار صدایی که الان روی کامپیوتر پخش می‌شود را بشنود؛ "
                      "اسم آهنگ و خواننده را پیدا می‌کند و نسخهٔ کامل را با یک کلیک دانلود می‌کند. "
                      "می‌توانی فایل را روی همین صفحه بکشی و رها کنی.")
    intro.setWordWrap(True)
    lay.addWidget(intro)
    state = {"busy": False}

    row = QHBoxLayout()
    row.setSpacing(10)
    b_sys = SourceButton("desktop_computer", "صدای کامپیوتر", "آهنگی که الان در یوتیوب، اینستاگرام یا هر برنامه‌ای پخش می‌شود",
                         lambda: start("system"))
    b_file = SourceButton("file_folder", "فایل آهنگ یا ویدیو", "آهنگ، ویدیو یا ویس تلگرام", lambda: start("file"))
    b_mic = SourceButton("microphone", "میکروفون", "گوشی یا بلندگو را نزدیک میکروفون بگیر", lambda: start("mic"))
    for b in (b_sys, b_file, b_mic):
        row.addWidget(b, 1)
    lay.addLayout(row)

    lc = CardWidget()
    ll = QHBoxLayout(lc)
    ll.setContentsMargins(16, 10, 16, 10)
    ll.addWidget(Emoji("link", 26))
    link = LineEdit()
    link.setPlaceholderText("یا لینک ویدیو (یوتیوب و...) را اینجا بچسبان")
    link.setLayoutDirection(Qt.LeftToRight)
    link.setClearButtonEnabled(True)
    go = PushButton(FIF.SEARCH, "پیدا کن")
    ll.addWidget(link, 1)
    ll.addWidget(go)
    lay.addWidget(lc)

    sc = CardWidget()
    sl = QHBoxLayout(sc)
    sl.setContentsMargins(16, 10, 16, 10)
    sl.addWidget(Emoji("magnifying_glass_tilted_right", 26))
    query = LineEdit()
    query.setPlaceholderText("اسم آهنگ یا یک تکه از شعرش را بنویس (برای آهنگ‌های ایرانی عالی است)")
    query.setClearButtonEnabled(True)
    qgo = PushButton(FIF.SEARCH, "بگرد")
    sl.addWidget(query, 1)
    sl.addWidget(qgo)
    lay.addWidget(sc)

    status_row = QHBoxLayout()
    ring = IndeterminateProgressRing()
    ring.setFixedSize(26, 26)
    ring.hide()
    status = BodyLabel("")
    status.setWordWrap(True)
    status_row.addWidget(ring)
    status_row.addWidget(status, 1)
    lay.addLayout(status_row)

    result_holder = QVBoxLayout()
    lay.addLayout(result_holder)

    lay.addSpacing(6)
    lay.addWidget(StrongBodyLabel("آهنگ‌های پیدا شده"))
    hist_box = QWidget()
    hist = QVBoxLayout(hist_box)
    hist.setContentsMargins(0, 0, 0, 0)
    hist.setSpacing(8)
    lay.addWidget(hist_box)
    empty = CaptionLabel("هنوز آهنگی پیدا نشده.")
    lay.addWidget(empty)
    for s in cfg.get("song_recent", [])[:15]:
        hist.addWidget(ResultCard(win, s, big=False))
    empty.setVisible(not cfg.get("song_recent"))
    note = CaptionLabel("اول با سرویس رایگان Shazam می‌گردد؛ اگر نشناخت (مثل خیلی از آهنگ‌های ایرانی)، شعر آهنگ را "
                        "با مدل فارسی خود تایپینو روی کامپیوترت می‌نویسد و در یوتیوب و موزیکفا دنبالش می‌گردد. "
                        "اینترنت لازم است؛ فایل آهنگ‌ها در پوشهٔ Music ذخیره می‌شود.")
    note.setWordWrap(True)
    lay.addWidget(note)
    lay.addStretch(1)

    def set_busy(on, text=""):
        state["busy"] = on
        ring.setVisible(on)
        status.setText(text)
        for b in (b_sys, b_file, b_mic, go, qgo):
            b.setEnabled(not on)

    def clear_results():
        while result_holder.count():
            it = result_holder.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()

    def show_hits(hits, heard, intro_text):
        clear_results()
        head = StrongBodyLabel("\u200f" + intro_text)
        head.setWordWrap(True)
        result_holder.addWidget(head)
        if heard:
            hc = CardWidget()
            hl = QHBoxLayout(hc)
            hl.setContentsMargins(14, 8, 14, 8)
            hl.addWidget(CaptionLabel("شعری که شنیدم:"))
            he = LineEdit()
            he.setText(heard)
            he.setToolTip("اگر کلمه‌ای اشتباه است درستش کن و «دوباره بگرد» را بزن")
            again = PushButton(FIF.SYNC, "دوباره بگرد")
            again.clicked.connect(lambda: lyrics_search(he.text().strip()))
            he.returnPressed.connect(lambda: lyrics_search(he.text().strip()))
            hl.addWidget(he, 1)
            hl.addWidget(again)
            result_holder.addWidget(hc)
        if not hits:
            result_holder.addWidget(BodyLabel("چیزی پیدا نشد. اسم آهنگ یا یک خط از شعرش را در کادر جست‌وجو بنویس."))
        for i, h in enumerate(hits):
            result_holder.addWidget(LyricsHit(win, h, best=(i == 0)))

    def lyrics_search(text, heard=None, intro_text="نتیجه‌های جست‌وجو"):
        if not text or state["busy"]:
            return
        set_busy(True, "در حال جست‌وجو...")

        def work():
            try:
                hits = songid.search_by_lyrics(text, cfg, lambda m: eng.call(lambda: status.setText(m)))
                eng.call(lambda: (set_busy(False, ""), show_hits(hits, heard if heard is not None else "", intro_text)))
            except Exception as e:
                log(traceback.format_exc())
                eng.call(lambda: set_busy(False, f"جست‌وجو نشد: {e}"))
        threading.Thread(target=work, daemon=True).start()

    qgo.clicked.connect(lambda: lyrics_search(query.text().strip()))
    query.returnPressed.connect(lambda: lyrics_search(query.text().strip()))

    def show(song):
        clear_results()
        result_holder.addWidget(ResultCard(win, song, big=True))
        if state.get("audio") is not None:
            wrong = PushButton(FIF.QUESTION, "این نیست؟ از روی شعر آهنگ بگرد")
            wrong.clicked.connect(lambda: by_lyrics(state["audio"], "از روی شعر آهنگ این‌ها پیدا شد:"))
            result_holder.addWidget(wrong, 0, Qt.AlignRight)
        rec = cfg.setdefault("song_recent", [])
        rec[:] = [r for r in rec if r.get("query") != song["query"]]
        rec.insert(0, song)
        del rec[30:]
        eng.save()
        hist.insertWidget(0, ResultCard(win, song, big=False))
        empty.hide()

    def lyrics_hits(audio):
        """Sung words -> songs (runs in a worker thread)."""
        eng.call(lambda: status.setText("دارم شعر آهنگ را می‌نویسم..."))
        heard = songid.transcribe_lyrics(audio, eng.tr)
        log(f"lyrics heard: {heard}")
        if len(songid._words(heard)) < 3:
            return heard, []
        hits = songid.search_by_lyrics(heard, cfg, lambda m: eng.call(lambda: status.setText(m)))
        return heard, hits

    def by_lyrics(audio, intro_text):
        if state["busy"]:
            return
        set_busy(True, "دارم شعر آهنگ را می‌نویسم...")

        def work():
            try:
                heard, hits = lyrics_hits(audio)
                eng.call(lambda: (set_busy(False, ""), show_hits(hits, heard, intro_text)))
            except Exception as e:
                log(traceback.format_exc())
                eng.call(lambda: set_busy(False, str(e)))
        threading.Thread(target=work, daemon=True).start()

    def run(get_audio, what):
        def work():
            try:
                audio = get_audio()
                state["audio"] = audio
                eng.call(lambda: status.setText("در حال شناسایی آهنگ..."))
                song = None
                net_err = None
                try:
                    song = songid.recognize(audio, cfg, lambda i, n: eng.call(
                        lambda: status.setText(fa_digits(f"در حال شناسایی آهنگ... (تلاش {i} از {n})") if n > 1
                                               else "در حال شناسایی آهنگ...")))
                except Exception as e:
                    net_err = e
                    log(f"shazam failed: {e!r}")
                if song:
                    def ui():
                        set_busy(False, "")
                        show(song)
                        win.tray.showMessage("آهنگ پیدا شد 🎵", f"{song['title']} — {song['artist']}")
                    eng.call(ui)
                    return
                # Shazam doesn't know it (common for Persian songs): search by the sung words
                heard, hits = lyrics_hits(audio)
                intro_text = ("شزم این آهنگ را نشناخت؛ از روی شعرش این‌ها پیدا شد:" if hits else
                              "شزم این آهنگ را نشناخت و از روی شعرش هم چیزی پیدا نشد.")
                if net_err is not None and not hits:
                    intro_text = str(net_err)
                eng.call(lambda: (set_busy(False, ""), show_hits(hits, heard, intro_text)))
            except Exception as e:
                log(traceback.format_exc())
                msg = str(e) or "خطا"
                eng.call(lambda: set_busy(False, msg))
        threading.Thread(target=work, daemon=True).start()

    def start(kind, path=None):
        if state["busy"]:
            return
        if kind == "file":
            if not path:
                path, _ = QFileDialog.getOpenFileName(win, "فایل آهنگ یا ویدیو", cfg.get("song_last_dir") or
                                                      os.path.expanduser("~"), MEDIA_FILTER)
            if not path:
                return
            cfg["song_last_dir"] = os.path.dirname(path)
            eng.save()
            set_busy(True, "در حال خواندن فایل: " + os.path.basename(path))
            run(lambda: songid.load_file(path), "file")
        elif kind == "system":
            set_busy(True, "دارم به صدای کامپیوتر گوش می‌دهم... (۱۵ ثانیه) آهنگ باید در حال پخش باشد")
            run(lambda: songid.record_system(15), "system")
        elif kind == "mic":
            if eng.state == "recording":
                return
            set_busy(True, "دارم با میکروفون گوش می‌دهم... (۱۵ ثانیه)")
            run(lambda: songid.record_mic(15, cfg.get("mic", "")), "mic")
        elif kind == "link":
            url = link.text().strip()
            if not url.startswith("http"):
                win.toast("لینک درست نیست", "warning", 2000)
                return
            set_busy(True, "در حال گرفتن صدای لینک...")
            run(lambda: songid.audio_from_link(url, cfg), "link")

    go.clicked.connect(lambda: start("link"))
    link.returnPressed.connect(lambda: start("link"))

    # drag & drop a file on the page
    inner = area.widget()
    inner.setAcceptDrops(True)

    def drag_enter(e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def drop(e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            start("file", urls[0])
    inner.dragEnterEvent = drag_enter
    inner.dropEvent = drop
    win.song_start = start
    win.song_show = show
    win.song_show_hits = show_hits
    return area
