# -*- coding: utf-8 -*-
"""صفحه‌های «مبدل فایل» و «دستیار صوتی» و بخش «میانبرهای صوتی» واژه‌نامه."""
import os
import sys
import threading
import time
import traceback

from PySide6.QtCore import Qt, QTimer, QUrl, QRectF
from PySide6.QtGui import QDesktopServices, QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog, QFrame

from qfluentwidgets import (CardWidget, SimpleCardWidget, BodyLabel, CaptionLabel, StrongBodyLabel, SubtitleLabel,
                            PrimaryPushButton, PushButton, TransparentToolButton, ComboBox, ProgressBar, LineEdit,
                            PlainTextEdit, FluentIcon as FIF, isDarkTheme, themeColor)

import core
import convert
import assistant
import ui_theme as T
from core import log
from ui import page_shell, Emoji, fa_digits, fmt_bytes

KIND_EMOJI = {"image": "artist_palette", "audio": "musical_note", "video": "film_frames", "pdf": "memo"}
KIND_COLOR = {"image": "#F2558E", "audio": "#7C6CF2", "video": "#3B8BF5", "pdf": "#FF8A3D"}
SCALES = {100: "اندازهٔ اصلی", 75: "۷۵٪", 50: "نصف (۵۰٪)", 25: "یک‌چهارم (۲۵٪)"}
QUALITIES = {92: "بالا", 82: "متوسط (کم‌حجم‌تر)", 65: "کم (خیلی کم‌حجم)"}


class DropZone(QFrame):
    """A big dashed box: drop files here or click to choose."""

    def __init__(self, on_files, parent=None):
        super().__init__(parent)
        self.on_files = on_files
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        self.setCursor(Qt.PointingHandCursor)
        self.hot = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(6)
        lay.addStretch(1)
        ic = QLabel()
        ic.setPixmap(T.emoji_pm("inbox_tray", 54))
        ic.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic)
        t = StrongBodyLabel("فایل‌ها را اینجا بکش و رها کن")
        t.setAlignment(Qt.AlignCenter)
        t.setFont(T.font(12, True))
        lay.addWidget(t)
        c = CaptionLabel("یا کلیک کن و انتخاب کن · عکس، صدا، ویدیو و PDF · چند فایل با هم")
        c.setAlignment(Qt.AlignCenter)
        c.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
        lay.addWidget(c)
        lay.addStretch(1)

    def mouseReleaseEvent(self, e):
        paths, _ = QFileDialog.getOpenFileNames(self, "انتخاب فایل‌ها", os.path.expanduser("~"),
                                                "همهٔ فایل‌های قابل تبدیل (*.jpg *.jpeg *.png *.webp *.bmp *.gif *.tif *.tiff "
                                                "*.ico *.heic *.heif *.avif *.jfif *.mp3 *.m4a *.aac *.wav *.ogg *.opus "
                                                "*.flac *.wma *.amr *.mp4 *.mkv *.webm *.mov *.avi *.wmv *.flv *.3gp *.ts "
                                                "*.m4v *.mpg *.mpeg *.pdf);;همهٔ فایل‌ها (*)")
        if paths:
            self.on_files(paths)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self.hot = True
            self.update()
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.hot = False
        self.update()

    def dropEvent(self, e):
        self.hot = False
        self.update()
        paths = []
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if os.path.isdir(p):
                for root, _d, files in os.walk(p):
                    paths += [os.path.join(root, f) for f in files]
            elif p:
                paths.append(p)
        if paths:
            self.on_files(paths)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        acc = QColor(themeColor())
        bg = QColor(acc)
        bg.setAlpha((40 if self.hot else 18) if isDarkTheme() else (34 if self.hot else 14))
        p.setBrush(bg)
        pen = QPen(acc, 2, Qt.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 18, 18)


class FileRow(SimpleCardWidget):
    def __init__(self, path, on_remove):
        super().__init__()
        self.path = path
        k = convert.kind_of(path) or "pdf"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 10, 9)
        lay.setSpacing(10)
        lay.addWidget(T.IconTile(KIND_EMOJI.get(k, "file_folder"), KIND_COLOR.get(k, T.VIOLET), 38))
        col = QVBoxLayout()
        col.setSpacing(3)
        name = BodyLabel(os.path.basename(path))
        name.setFont(T.font(10, True))
        try:
            n = os.path.getsize(path)
            size = fmt_bytes(n) if n >= 1024 ** 2 else f"{max(1, n // 1024)} کیلوبایت"
        except OSError:
            size = ""
        self.status = CaptionLabel(fa_digits(size))
        self.status.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
        self.bar = ProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        col.addWidget(name)
        col.addWidget(self.status)
        col.addWidget(self.bar)
        lay.addLayout(col, 1)
        self.open_btn = TransparentToolButton(FIF.FOLDER)
        self.open_btn.setToolTip("نشان دادن در پوشه")
        self.open_btn.hide()
        self.rm = TransparentToolButton(FIF.CLOSE)
        self.rm.setToolTip("حذف از فهرست")
        self.rm.clicked.connect(lambda: on_remove(self))
        lay.addWidget(self.open_btn)
        lay.addWidget(self.rm)
        self.out = None

    def set_state(self, state, value):
        if state == "progress":
            self.bar.show()
            self.bar.setValue(int(value * 1000))
            self.status.setText(fa_digits(f"در حال تبدیل... {int(value * 100)}٪"))
        elif state == "start":
            self.bar.show()
            self.bar.setValue(0)
            self.status.setText("در حال تبدیل...")
        elif state == "done":
            self.bar.hide()
            self.out = value
            self.status.setText("✓ آماده: " + os.path.basename(value))
            self.status.setTextColor(QColor("#2EA043"), QColor("#4CC46A"))
            self.open_btn.show()
            try:
                self.open_btn.clicked.disconnect()
            except Exception:
                pass
            self.open_btn.clicked.connect(lambda: reveal(self.out))
        elif state == "error":
            self.bar.hide()
            self.status.setText("✕ " + str(value))
            self.status.setTextColor(QColor("#D13438"), QColor("#FF6B6B"))


def reveal(path):
    if not path:
        return
    try:
        if sys.platform == "win32":
            import subprocess
            if os.path.isdir(path):
                os.startfile(path)
            else:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path if os.path.isdir(path) else os.path.dirname(path)))
    except Exception:
        log(traceback.format_exc())


# ================================================================ converter page
def build_converter(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("convert", "مبدل فایل", "package")
    T.page_hero(area, lay, "مبدل فایل",
                "HEIC به JPG، ویدیو به MP3 یا GIF، کم‌حجم کردن ویدیو، چند عکس در یک PDF، صفحه‌های PDF به عکس، "
                "و متن یا زیرنویس SRT از صدا و ویدیو. همه آفلاین؛ فایل اصلی دست نمی‌خورد.", "package", "sparkles")
    st = {"rows": [], "busy": False, "cancel": False, "folder": cfg.get("convert_folder", "")}

    # tools banner (ffmpeg, shared with the downloaders)
    tb = SimpleCardWidget()
    tbl = QHBoxLayout(tb)
    tbl.setContentsMargins(16, 12, 16, 12)
    tbl.addWidget(T.IconTile("package", "#FF8A3D", 40))
    tb_text = BodyLabel("برای تبدیل صدا و ویدیو، ابزار ffmpeg یک بار نصب می‌شود (همان ابزار دانلودر؛ رایگان و متن‌باز).")
    tb_text.setWordWrap(True)
    tbl.addWidget(tb_text, 1)
    tb_btn = PrimaryPushButton(FIF.DOWNLOAD, "نصب ابزار")
    tbl.addWidget(tb_btn)
    tb_bar = ProgressBar()
    tb_bar.setRange(0, 1000)
    tb_bar.setFixedWidth(160)
    tb_bar.hide()
    tbl.addWidget(tb_bar)
    tb.setVisible(False)
    lay.addWidget(tb)

    def install_tools():
        import ytdl

        def prog(done, total, speed, title):
            eng.call(lambda: (tb_bar.setValue(int(1000 * done / max(total, 1))),
                              tb_text.setText(fa_digits(f"در حال نصب: {title}  ·  {done * 100 // max(total, 1)}٪"))))

        def done(ok, msg):
            def ui():
                tb_bar.hide()
                tb_btn.setEnabled(True)
                if ok:
                    tb.hide()
                    win.toast("ابزار نصب شد؛ حالا تبدیل کن", "success", 3000)
                else:
                    tb_text.setText("نصب نشد؛ اینترنت یا فیلترشکن را چک کن و دوباره بزن.")
                if hasattr(win, "yt_refresh_tools"):
                    win.yt_refresh_tools()
            eng.call(ui)
        tb_btn.setEnabled(False)
        tb_bar.setValue(0)
        tb_bar.show()
        st["tools"] = ytdl.ToolsInstaller(prog, done)
        st["tools"].start()
    tb_btn.clicked.connect(install_tools)

    # drop zone
    lay.addWidget(DropZone(lambda paths: add_files(paths)))

    # options
    opt = SimpleCardWidget()
    T.shadow(opt, 24, 14, 4)
    ol = QVBoxLayout(opt)
    ol.setContentsMargins(18, 14, 18, 14)
    ol.setSpacing(10)
    r1 = QHBoxLayout()
    r1.setSpacing(10)
    r1.addWidget(StrongBodyLabel("تبدیل به"))
    target_box = ComboBox()
    target_box.setMinimumWidth(210)
    r1.addWidget(target_box)
    r1.addSpacing(12)
    scale_lbl = BodyLabel("اندازه")
    scale_box = ComboBox()
    for k, v in SCALES.items():
        scale_box.addItem(v, userData=k)
    q_lbl = BodyLabel("کیفیت")
    q_box = ComboBox()
    for k, v in QUALITIES.items():
        q_box.addItem(v, userData=k)
    for w in (scale_lbl, scale_box, q_lbl, q_box):
        r1.addWidget(w)
    r1.addStretch(1)
    ol.addLayout(r1)
    r2 = QHBoxLayout()
    r2.setSpacing(10)
    r2.addWidget(BodyLabel("ذخیره در"))
    folder_box = ComboBox()
    folder_box.addItem("کنار فایل اصلی", userData="")
    folder_box.addItem("پوشهٔ دلخواه...", userData="pick")
    folder_box.setMinimumWidth(210)
    r2.addWidget(folder_box)
    folder_lbl = CaptionLabel("")
    r2.addWidget(folder_lbl)
    r2.addStretch(1)
    clear_btn = PushButton(FIF.DELETE, "خالی کردن فهرست")
    go_btn = PrimaryPushButton(FIF.SYNC, "تبدیل کن")
    cancel_btn = PushButton(FIF.CLOSE, "لغو")
    cancel_btn.hide()
    r2.addWidget(clear_btn)
    r2.addWidget(cancel_btn)
    r2.addWidget(go_btn)
    ol.addLayout(r2)
    hint = CaptionLabel("")
    hint.setWordWrap(True)
    hint.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
    ol.addWidget(hint)
    lay.addWidget(opt)

    # list
    list_head = QHBoxLayout()
    lh = SubtitleLabel("فایل‌ها")
    list_head.addWidget(lh)
    count_lbl = CaptionLabel("")
    list_head.addWidget(count_lbl, 0, Qt.AlignBottom)
    list_head.addStretch(1)
    lay.addLayout(list_head)
    box = QVBoxLayout()
    box.setSpacing(8)
    lay.addLayout(box)
    empty = CaptionLabel("هنوز فایلی اضافه نشده.")
    empty.setTextColor(QColor(140, 135, 160), QColor(160, 155, 180))
    lay.addWidget(empty)
    lay.addStretch(1)

    def sync():
        paths = [r.path for r in st["rows"]]
        targets = convert.targets_for(paths)
        cur = target_box.currentData()
        target_box.blockSignals(True)
        target_box.clear()
        for t in targets:
            target_box.addItem(convert.TARGETS[t][0], userData=t)
        if cur in targets:
            target_box.setCurrentIndex(targets.index(cur))
        target_box.blockSignals(False)
        t = target_box.currentData()
        kinds = {convert.kind_of(p) for p in paths}
        img = bool(kinds & {"image", "pdf"}) and t in ("jpg", "png", "webp", "pdf", "pdf_one", "bmp", "tiff", "ico")
        for w in (scale_lbl, scale_box):
            w.setVisible(img)
        for w in (q_lbl, q_box):
            w.setVisible(img and t in ("jpg", "webp"))
        empty.setVisible(not paths)
        count_lbl.setText(fa_digits(f"({len(paths)})") if paths else "")
        go_btn.setEnabled(bool(targets) and not st["busy"])
        if paths and not targets:
            hint.setText("این فایل‌ها نوع مشترکی ندارند؛ عکس‌ها، صداها و ویدیوها و PDFها را جدا تبدیل کن.")
        elif t in ("txt", "srt") and kinds & {"audio", "video"}:
            hint.setText("متن و زیرنویس با مدل گفتار فعال تایپینو ساخته می‌شود؛ فارسی با مدل تلگرام بهترین است. "
                         "زیرنویس SRT را کنار ویدیو با همان اسم بگذار تا پخش‌کننده خودش نشانش دهد.")
        elif t == "pdf_one":
            hint.setText("همهٔ فایل‌ها به ترتیب فهرست در یک PDF جمع می‌شوند.")
        elif t == "mp4_small":
            hint.setText("ویدیو تا ۷۲۰p/۱۲۸۰ پیکسل و با فشرده‌سازی بیشتر ذخیره می‌شود؛ مناسب تلگرام و واتساپ.")
        elif t == "gif":
            hint.setText("گیف کوتاه‌تر از ۱۵ ثانیه بهتر است؛ گیف‌های طولانی خیلی حجیم می‌شوند.")
        else:
            hint.setText("")
        if paths and convert.needs_ffmpeg(paths, t) and not convert.ffmpeg_ok():
            tb.setVisible(True)

    def add_files(paths):
        known = {r.path for r in st["rows"]}
        added = 0
        for p in paths:
            if p in known or not convert.kind_of(p):
                continue
            row = FileRow(p, remove_row)
            st["rows"].append(row)
            box.addWidget(row)
            known.add(p)
            added += 1
        skipped = len(paths) - added
        if skipped and not added:
            win.toast("این فایل‌ها قابل تبدیل نیستند (یا قبلاً اضافه شده‌اند)", "warning", 2500)
        sync()

    def remove_row(row):
        if st["busy"]:
            return
        st["rows"].remove(row)
        row.hide()
        row.deleteLater()
        sync()

    def clear():
        if st["busy"]:
            return
        for r in st["rows"]:
            r.hide()
            r.deleteLater()
        st["rows"].clear()
        sync()

    def folder_changed(_i):
        if folder_box.currentData() == "pick":
            d = QFileDialog.getExistingDirectory(win, "پوشهٔ ذخیره", st["folder"] or os.path.expanduser("~"))
            if d:
                st["folder"] = d
                cfg["convert_folder"] = d
                eng.save()
                folder_lbl.setText(d)
            else:
                folder_box.setCurrentIndex(0)
                folder_lbl.setText("")
        else:
            folder_lbl.setText("")

    def transcriber():
        if eng.state not in ("ready",) or not (eng.tr.tiny or eng.tr.model):
            return None

        def tr(audio):
            text = eng.tr.transcribe(audio, core.QUALITY_BEAM.get(cfg.get("quality"), 5),
                                     cfg.get("persian_punct", True), core.prompt_for(cfg))
            if cfg.get("filler_removal", True):
                text = core.remove_fillers(text)
            if cfg.get("digits", "persian") == "persian":
                text = text.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
            return text
        return tr

    def go():
        rows = [r for r in st["rows"]]
        if not rows or st["busy"]:
            return
        t = target_box.currentData()
        paths = [r.path for r in rows]
        if convert.needs_ffmpeg(paths, t) and not convert.ffmpeg_ok():
            tb.setVisible(True)
            win.toast("اول ابزار ffmpeg را نصب کن (دکمهٔ «نصب ابزار» بالای صفحه)", "warning", 4000)
            return
        tr = None
        if t in ("txt", "srt") and any(convert.kind_of(p) in ("audio", "video") for p in paths):
            tr = transcriber()
            if not tr:
                win.toast("مدل گفتار آماده نیست؛ از صفحهٔ مدل‌ها یکی نصب کن و صبر کن آماده شود", "warning", 4000)
                return
        folder = st["folder"] if folder_box.currentData() == "pick" and st["folder"] else None
        scale = scale_box.currentData() if scale_box.isVisible() else 100
        quality = q_box.currentData() if q_box.isVisible() else 88
        st["busy"], st["cancel"] = True, False
        go_btn.setEnabled(False)
        cancel_btn.show()
        clear_btn.setEnabled(False)
        for r in rows:
            r.set_state("start", 0)
        t0 = time.time()

        def on_file(i, state, value):
            eng.call(lambda: rows[i].set_state(state, value))

        def work():
            outs = []
            try:
                outs = convert.run_job(paths, t, folder, scale, quality, tr, on_file, lambda: st["cancel"])
            except Exception:
                log(traceback.format_exc())

            def done():
                st["busy"] = False
                cancel_btn.hide()
                clear_btn.setEnabled(True)
                sync()
                ok = len(outs)
                log(f"convert {t}: {ok}/{len(paths)} in {time.time() - t0:.1f}s")
                if ok:
                    win.toast(fa_digits(f"{ok} فایل آماده شد"), "success", 3000)
                    cfg.setdefault("convert_recent", []).append({"target": t, "count": ok,
                                                                 "time": time.strftime("%Y-%m-%d %H:%M")})
                    cfg["convert_recent"] = cfg["convert_recent"][-30:]
                    eng.save()
                elif not st["cancel"]:
                    win.toast("تبدیل نشد؛ خطای هر فایل زیر اسمش نوشته شده", "error", 4000)
            eng.call(done)

        threading.Thread(target=work, daemon=True).start()

    def cancel():
        st["cancel"] = True
        cancel_btn.setEnabled(False)
        QTimer.singleShot(1500, lambda: cancel_btn.setEnabled(True))

    target_box.currentIndexChanged.connect(lambda _i: sync())
    folder_box.currentIndexChanged.connect(folder_changed)
    clear_btn.clicked.connect(clear)
    go_btn.clicked.connect(go)
    cancel_btn.clicked.connect(cancel)
    sync()
    win.convert_add_files = add_files
    return area


# ================================================================ assistant page
ASSIST_KEYS = {"f10": "F10", "f8": "F8", "f11": "F11", "f12": "F12", "pause": "Pause", "scroll lock": "Scroll Lock",
               "insert": "Insert", "right ctrl": "Ctrl سمت راست", "": "خاموش"}


def build_assistant(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("assistant", "دستیار صوتی", "robot")
    def assist_text(kk):
        head = (f"کلید {ASSIST_KEYS.get(kk, kk)} را نگه دار و بگو چه کار کنم" if kk else
                "کلید دستیار خاموش است (از کادر زیر روشنش کن)؛ با دکمهٔ امتحان هم می‌شود دستور داد")
        return (head + ": برنامه و سایت باز کنم، در گوگل و یوتیوب بگردم، ساعت و تاریخ شمسی بگویم، "
                "تایمر بگذارم، صدا و آهنگ را کنترل کنم یا اسکرین‌شات بگیرم.")
    hero = T.page_hero(area, lay, "دستیار صوتی", assist_text(cfg.get("assistant_hotkey", "f10")), "robot", "speech_balloon")
    win.assist_hero = hero
    test_btn = T.hero_button("امتحان با صدا", solid=True)
    hero.buttons.insertWidget(0, test_btn)

    def test():
        if eng.state == "recording" and eng.command_mode:
            eng.stop_rec()
            test_btn.setText("امتحان با صدا")
        elif eng.start_command():
            test_btn.setText("تمام شد، اجرا کن")
    test_btn.clicked.connect(test)
    win.assist_test_btn = test_btn

    # settings row
    sc = SimpleCardWidget()
    T.shadow(sc, 24, 14, 4)
    sl = QHBoxLayout(sc)
    sl.setContentsMargins(18, 12, 18, 12)
    sl.addWidget(T.IconTile("keyboard", "#7C6CF2", 40))
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(StrongBodyLabel("کلید دستیار"))
    cap = CaptionLabel("نگه دار، دستور را بگو و رها کن. جدا از کلید تایپ صوتی است.")
    cap.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
    col.addWidget(cap)
    sl.addLayout(col, 1)
    key_box = ComboBox()
    for kk, v in ASSIST_KEYS.items():
        key_box.addItem(v, userData=kk)
    keys = list(ASSIST_KEYS)
    cur = cfg.get("assistant_hotkey", "f10")
    key_box.setCurrentIndex(keys.index(cur) if cur in keys else 0)
    key_box.setMinimumWidth(170)

    def set_key(_i):
        kk = key_box.currentData()
        if kk and kk == cfg.get("hotkey"):
            win.toast("این کلید برای تایپ صوتی است؛ یک کلید دیگر انتخاب کن", "warning", 3000)
            key_box.setCurrentIndex(keys.index(cfg.get("assistant_hotkey", "f10")))
            return
        cfg["assistant_hotkey"] = kk
        eng.save()
        eng.bind_assistant_hotkey()
        hero.sub.setText(assist_text(kk))
    key_box.currentIndexChanged.connect(set_key)
    sl.addWidget(key_box)
    lay.addWidget(sc)

    # examples
    ex = SimpleCardWidget()
    T.shadow(ex, 24, 14, 4)
    el = QVBoxLayout(ex)
    el.setContentsMargins(18, 14, 18, 14)
    el.setSpacing(10)
    el.addWidget(T.SectionTitle("چیزهایی که می‌توانی بگویی"))
    from qfluentwidgets import FlowLayout
    fw = QWidget()
    fw.setLayoutDirection(Qt.RightToLeft)
    fl = FlowLayout(fw)
    fl.setHorizontalSpacing(8)
    fl.setVerticalSpacing(8)
    for s in assistant.EXAMPLES:
        b = PushButton("«" + s + "»")
        b.setToolTip("برای امتحان، این دستور را بدون حرف زدن اجرا کن")
        b.clicked.connect(lambda _=False, s=s: win.run_command(s))
        fl.addWidget(b)
    el.addWidget(fw)
    tip = CaptionLabel("برنامه‌های نصب‌شده از منوی استارت پیدا می‌شوند؛ اسم انگلیسی برنامه‌ها را هم می‌شود فارسی گفت "
                       "(فتوشاپ، وی‌ال‌سی، تلگرام...).")
    tip.setWordWrap(True)
    tip.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
    el.addWidget(tip)
    lay.addWidget(ex)

    # typed command
    tc = SimpleCardWidget()
    tl = QHBoxLayout(tc)
    tl.setContentsMargins(16, 10, 16, 10)
    ed = LineEdit()
    ed.setPlaceholderText("یا دستور را بنویس؛ مثلاً: هوای تهران رو سرچ کن")
    run_btn = PrimaryPushButton(FIF.SEND, "اجرا")
    tl.addWidget(ed, 1)
    tl.addWidget(run_btn)
    lay.addWidget(tc)

    def run_typed():
        if ed.text().strip():
            win.run_command(ed.text().strip())
            ed.clear()
    run_btn.clicked.connect(run_typed)
    ed.returnPressed.connect(run_typed)

    # recent
    lay.addWidget(T.SectionTitle("آخرین دستورها"))
    rbox = QVBoxLayout()
    rbox.setSpacing(6)
    lay.addLayout(rbox)
    lay.addStretch(1)

    def render():
        while rbox.count():
            it = rbox.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        items = list(reversed(cfg.get("assistant_log", [])))[:8]
        if not items:
            c = CaptionLabel("هنوز دستوری نداده‌ای.")
            c.setTextColor(QColor(140, 135, 160), QColor(160, 155, 180))
            rbox.addWidget(c)
            return
        for it in items:
            row = T.SoftRow()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.addWidget(T.IconTile("check_mark_button" if it.get("ok") else "light_bulb",
                                    "#22B8A7" if it.get("ok") else "#FF8A3D", 32))
            c2 = QVBoxLayout()
            c2.setSpacing(0)
            a = BodyLabel("«" + it.get("said", "") + "»")
            a.setFont(T.font(9, True))
            b = CaptionLabel(it.get("result", ""))
            b.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
            c2.addWidget(a)
            c2.addWidget(b)
            rl.addLayout(c2, 1)
            tm = CaptionLabel(fa_digits(it.get("time", "")[-5:]))
            tm.setTextColor(QColor(150, 145, 170), QColor(150, 145, 170))
            rl.addWidget(tm)
            rbox.addWidget(row)
    win.render_assistant = render
    render()
    return area


# ================================================================ snippets (inside the dictionary page)
def add_snippets(win, lay):
    eng = win.engine
    cfg = eng.cfg
    lay.addSpacing(10)
    head = QHBoxLayout()
    head.addWidget(T.IconTile("high_voltage", "#F5B722", 40))
    hc = QVBoxLayout()
    hc.setSpacing(2)
    t = SubtitleLabel("میانبرهای صوتی")
    hc.addWidget(t)
    c = CaptionLabel("یک عبارت کوتاه بگو تا یک متن کامل (امضای ایمیل، آدرس، شماره کارت، جواب‌های تکراری) "
                     "همان‌جا نوشته شود. عبارت را تنها و جدا بگو؛ وسط جمله عوض نمی‌شود.")
    c.setWordWrap(True)
    c.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
    hc.addWidget(c)
    head.addLayout(hc, 1)
    lay.addLayout(head)
    form = SimpleCardWidget()
    fl = QVBoxLayout(form)
    fl.setContentsMargins(16, 12, 16, 12)
    fl.setSpacing(8)
    trig = LineEdit()
    trig.setPlaceholderText("وقتی می‌گویم... (مثلاً: امضای من)")
    body = PlainTextEdit()
    body.setPlaceholderText("...این را بنویس (می‌تواند چند خط باشد)")
    body.setFixedHeight(84)
    add_btn = PrimaryPushButton(FIF.ADD if hasattr(FIF, "ADD") else FIF.ACCEPT, "افزودن میانبر")
    r = QHBoxLayout()
    r.addWidget(trig, 1)
    r.addWidget(add_btn)
    fl.addLayout(r)
    fl.addWidget(body)
    lay.addWidget(form)
    box = QVBoxLayout()
    box.setSpacing(6)
    lay.addLayout(box)

    def render():
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        for s in cfg.get("snippets", []):
            row = SimpleCardWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(14, 10, 10, 10)
            h.addWidget(Emoji("high_voltage", 20))
            col = QVBoxLayout()
            col.setSpacing(2)
            a = StrongBodyLabel("«" + s["trigger"] + "»")
            prev = s["text"].replace("\n", " ⏎ ")
            b = CaptionLabel(prev[:90] + ("…" if len(prev) > 90 else ""))
            col.addWidget(a)
            col.addWidget(b)
            h.addLayout(col, 1)
            d = TransparentToolButton(FIF.DELETE)
            d.clicked.connect(lambda _=False, s=s: remove(s))
            h.addWidget(d)
            box.addWidget(row)

    def add():
        tr_, tx = trig.text().strip(), body.toPlainText().strip()
        if not tr_ or not tx:
            (trig if not tr_ else body).setFocus()
            return
        cfg.setdefault("snippets", []).append({"trigger": tr_, "text": tx})
        eng.save()
        trig.clear()
        body.clear()
        render()
        win.toast("میانبر اضافه شد؛ حالا بگو «" + tr_ + "»", "success", 2500)

    def remove(s):
        if s in cfg.get("snippets", []):
            cfg["snippets"].remove(s)
            eng.save()
        render()
    add_btn.clicked.connect(add)
    render()
