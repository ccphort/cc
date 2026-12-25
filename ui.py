# -*- coding: utf-8 -*-
"""داشبورد صدانویس با طراحی Fluent ویندوز ۱۱."""
import os
import sys
import threading
import time
import traceback
import webbrowser

from PySide6.QtCore import Qt, QObject, Signal, QTimer, QRectF, QSize, QUrl
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPen, QBrush, QDesktopServices, QFont, QGuiApplication
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QSystemTrayIcon, QFrame, QSizePolicy)
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from qfluentwidgets import (FluentWindow, FluentIcon as FIF, NavigationItemPosition, ScrollArea,
                            SettingCardGroup, SettingCard, SwitchButton, ComboBox, PushButton,
                            PrimaryPushButton, TransparentPushButton, TransparentToolButton,
                            ToolButton, CardWidget, SimpleCardWidget, TitleLabel, SubtitleLabel,
                            BodyLabel, CaptionLabel, StrongBodyLabel, ProgressBar, InfoBar,
                            InfoBarPosition, HyperlinkButton, IconWidget, setTheme, Theme,
                            setThemeColor, isDarkTheme, SystemTrayMenu, Action, MessageBox,
                            qconfig, MessageBoxBase)

import core
from core import log

STATE_TEXT = {
    "loading": "در حال آماده شدن...",
    "ready": "آماده",
    "recording": "در حال گوش دادن...",
    "busy": "در حال نوشتن...",
    "error": "خطا",
    "nomodel": "مدلی نصب نیست",
}
STATE_COLOR = {
    "loading": "#E8912D", "ready": "#2EA043", "recording": "#D13438",
    "busy": "#3B6FD6", "error": "#8A8A8A", "nomodel": "#8A8A8A",
}
MODE_TEXT = {"hold": "نگه دار و حرف بزن", "toggle": "یک بار بزن شروع، دوباره بزن تمام"}
QUALITY_TEXT = {"fast": "سریع", "balanced": "متعادل", "accurate": "دقیق (پیشنهادی)"}
THEME_TEXT = {"auto": "مثل ویندوز", "light": "روشن", "dark": "تیره"}


def fa_digits(s):
    return str(s).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def key_label(k):
    return {"right ctrl": "Ctrl راست", "caps lock": "Caps Lock", "right alt": "Alt راست",
            "right shift": "Shift راست", "scroll lock": "Scroll Lock", "pause": "Pause"}.get(
        k, k.upper() if len(k) <= 3 else k.title())


def fmt_bytes(n):
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} گیگ"
    return f"{n / 1024 ** 2:.0f} مگ"


# ================================================================ engine
class Engine(QObject):
    stateChanged = Signal(str)
    notify = Signal(str, str, int)              # text, kind(info/success/warning/error), ms
    transcribed = Signal(object, bool)          # history item, pasted
    modelChanged = Signal(str)
    hotkeyChanged = Signal(str)
    _invoke = Signal(object)

    def __init__(self, cfg, history):
        super().__init__()
        self.cfg = cfg
        self.history = history
        self.tr = core.Transcriber()
        self.rec = core.Recorder()
        self.state = "loading"
        self.paste_after = True
        self.hooks = []
        self.capturing = False
        self._invoke.connect(lambda f: f())

    def call(self, fn):
        """Run fn on the Qt main thread."""
        self._invoke.emit(fn)

    def set_state(self, s):
        self.state = s
        self.call(lambda: self.stateChanged.emit(s))

    def save(self):
        core.save_config(self.cfg)

    # ---------- model
    def load_model(self, name=None):
        name = name or self.cfg.get("model")
        inst = core.installed_models()
        if not inst:
            self.set_state("nomodel")
            return
        if name not in inst:
            name = inst[0]
        self.set_state("loading")

        def work():
            try:
                self.tr.load(name)
                self.cfg["model"] = name
                self.save()
                self.set_state("ready")
                self.call(lambda: self.modelChanged.emit(name))
                self.call(lambda: self.notify.emit(
                    f"آماده‌ام — کلید {key_label(self.cfg['hotkey'])} را نگه دار و حرف بزن"
                    if self.cfg["mode"] == "hold" else
                    f"آماده‌ام — کلید {key_label(self.cfg['hotkey'])} را بزن و حرف بزن",
                    "success", 3500))
            except Exception:
                log(traceback.format_exc())
                self.set_state("error")
                self.call(lambda: self.notify.emit("مدل بارگذاری نشد (جزئیات در log.txt)", "error", 6000))

        threading.Thread(target=work, daemon=True).start()

    # ---------- hotkey
    def unbind(self):
        try:
            import keyboard
            for h in self.hooks:
                try:
                    keyboard.unhook(h)
                except Exception:
                    pass
        except Exception:
            pass
        self.hooks = []

    def bind_hotkey(self):
        self.unbind()
        try:
            import keyboard
            key = self.cfg["hotkey"]
            if self.cfg["mode"] == "toggle":
                self.hooks.append(keyboard.on_press_key(key, lambda e: self.toggle(True), suppress=True))
                self.hooks.append(keyboard.on_release_key(key, lambda e: None, suppress=True))
            else:
                self.hooks.append(keyboard.on_press_key(key, lambda e: self.start_rec(True), suppress=True))
                self.hooks.append(keyboard.on_release_key(key, lambda e: self.stop_rec(), suppress=True))
            log(f"hotkey bound: {key} ({self.cfg['mode']})")
        except Exception:
            log(traceback.format_exc())
            self.call(lambda: self.notify.emit("کلید میانبر فعال نشد (log.txt)", "error", 5000))

    def capture_hotkey(self, done):
        """Wait for the next key press, save it as the hotkey; done(name) on the UI thread."""
        if self.capturing:
            return
        self.capturing = True
        self.unbind()

        def grab():
            name = self.cfg["hotkey"]
            try:
                import keyboard
                ev = keyboard.read_event(suppress=False)
                while ev.event_type != "down":
                    ev = keyboard.read_event(suppress=False)
                if ev.name not in ("esc", "escape"):
                    name = ev.name
                time.sleep(0.3)
            except Exception:
                log(traceback.format_exc())
            self.cfg["hotkey"] = name
            self.save()
            self.capturing = False
            self.bind_hotkey()
            self.call(lambda: (done(name), self.hotkeyChanged.emit(name)))

        threading.Thread(target=grab, daemon=True).start()

    # ---------- record
    def toggle(self, paste=True):
        if self.state == "recording":
            self.stop_rec()
        else:
            self.start_rec(paste)

    def start_rec(self, paste=True):
        if self.state == "recording":
            return
        if self.state != "ready":
            msg = {"loading": "هنوز در حال آماده شدنم، چند لحظه صبر کن",
                   "busy": "هنوز دارم جملهٔ قبلی را می‌نویسم",
                   "nomodel": "اول از بخش مدل‌ها یک مدل نصب کن"}.get(self.state, "صدانویس آماده نیست")
            self.call(lambda: self.notify.emit(msg, "warning", 2500))
            return
        try:
            self.paste_after = paste
            self.rec.start(self.cfg.get("mic", ""))
            if self.cfg.get("play_sounds", True):
                core.beep("start")
            self.set_state("recording")
        except Exception:
            log(traceback.format_exc())
            self.call(lambda: self.notify.emit("میکروفون پیدا نشد یا در دسترس نیست", "error", 4000))

    def stop_rec(self):
        if self.state != "recording":
            return
        audio = self.rec.stop()
        if self.cfg.get("play_sounds", True):
            core.beep("stop")
        if len(audio) < core.SAMPLE_RATE * 0.4:
            self.set_state("ready")
            return
        self.set_state("busy")
        paste = self.paste_after

        def work():
            try:
                t0 = time.time()
                text = self.tr.transcribe(audio, core.QUALITY_BEAM.get(self.cfg.get("quality"), 5),
                                          self.cfg.get("persian_punct", True))
                secs = time.time() - t0
                log(f"{len(audio) / core.SAMPLE_RATE:.1f}s audio -> {secs:.1f}s: {text}")
                if text:
                    if paste:
                        core.type_text(text + (" " if self.cfg.get("add_space", True) else ""))
                    item = {"text": text, "time": time.strftime("%Y-%m-%d %H:%M"),
                            "audio": round(len(audio) / core.SAMPLE_RATE, 1), "proc": round(secs, 1)}
                    if self.cfg.get("keep_history", True):
                        item = self.history.add(text, len(audio) / core.SAMPLE_RATE, secs)
                    self.call(lambda: self.transcribed.emit(item, paste))
                else:
                    self.call(lambda: self.notify.emit("چیزی نشنیدم", "warning", 1800))
            except Exception:
                log(traceback.format_exc())
                if self.cfg.get("play_sounds", True):
                    core.beep("error")
                self.call(lambda: self.notify.emit("خطا در تبدیل گفتار (log.txt)", "error", 4000))
            self.set_state("ready")

        threading.Thread(target=work, daemon=True).start()


# ================================================================ overlay pill
class Overlay(QWidget):
    def __init__(self, engine):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.engine = engine
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text = ""
        self.color = QColor("#2EA043")
        self.level = 0.0
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)
        self.level_timer = QTimer(self, interval=50, timeout=self._tick)
        self.setLayoutDirection(Qt.RightToLeft)

    def show_msg(self, text, color, ms=None):
        if not self.engine.cfg.get("show_overlay", True):
            self.hide()
            return
        self.text, self.color = text, QColor(color)
        f = QFont("Segoe UI", 11)
        f.setBold(True)
        self.setFont(f)
        w = self.fontMetrics().horizontalAdvance(text) + 76
        self.resize(max(w, 220), 48)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.bottom() - self.height() - 36)
        self.show()
        self.raise_()
        self.update()
        self.hide_timer.stop()
        if ms:
            self.hide_timer.start(ms)
        if self.engine.state == "recording":
            self.level_timer.start()
        else:
            self.level_timer.stop()

    def _tick(self):
        self.level = min(1.0, self.engine.rec.level * 12)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = isDarkTheme()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(255, 255, 255, 30) if dark else QColor(0, 0, 0, 25), 1))
        p.setBrush(QColor(32, 32, 32, 245) if dark else QColor(249, 249, 249, 250))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        # dot (on the right for RTL)
        cx, cy = r.right() - 26, r.center().y()
        rad = 7 + (5 * self.level if self.engine.state == "recording" else 0)
        c = QColor(self.color)
        if self.engine.state == "recording":
            halo = QColor(c)
            halo.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QRectF(cx - rad - 3, cy - rad - 3, 2 * rad + 6, 2 * rad + 6))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QRectF(cx - 7, cy - 7, 14, 14))
        p.setPen(QColor("white") if dark else QColor("#1a1a1a"))
        p.drawText(r.adjusted(18, 0, -46, 0), Qt.AlignVCenter | Qt.AlignRight, self.text)


# ================================================================ small widgets
class StatusDot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.color = QColor("#E8912D")
        self.setFixedSize(56, 56)

    def set_color(self, c):
        self.color = QColor(c)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        halo = QColor(self.color)
        halo.setAlpha(50)
        p.setBrush(halo)
        p.drawEllipse(0, 0, 56, 56)
        p.setBrush(self.color)
        p.drawEllipse(10, 10, 36, 36)
        FIF.MICROPHONE.icon(color=QColor("white")).paint(p, 18, 18, 20, 20)


def page_shell(name, title):
    """A scrollable page with a big title; returns (scroll_area, layout)."""
    area = ScrollArea()
    area.setObjectName(name)
    area.setWidgetResizable(True)
    area.setStyleSheet("QScrollArea{background:transparent;border:none}")
    inner = QWidget()
    inner.setStyleSheet("background:transparent")
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(36, 28, 36, 28)
    lay.setSpacing(14)
    lay.addWidget(TitleLabel(title))
    area.setWidget(inner)
    area.setLayoutDirection(Qt.RightToLeft)
    area.enableTransparentBackground() if hasattr(area, "enableTransparentBackground") else None
    return area, lay


class StatCard(SimpleCardWidget):
    def __init__(self, icon, title, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        iw = IconWidget(icon)
        iw.setFixedSize(22, 22)
        lay.addWidget(iw)
        lay.addSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.cap = CaptionLabel(title)
        self.val = StrongBodyLabel(value)
        self.val.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignVCenter)
        self.cap.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignVCenter)
        col.addWidget(self.cap)
        col.addWidget(self.val)
        lay.addLayout(col)
        lay.addStretch(1)

    def set_value(self, v):
        self.val.setText(v)


class HistoryCard(CardWidget):
    def __init__(self, item, on_copy, on_delete):
        super().__init__()
        self.item = item
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 10, 12)
        col = QVBoxLayout()
        col.setSpacing(4)
        txt = BodyLabel(item["text"])
        txt.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignTop)
        txt.setWordWrap(True)
        txt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        meta = CaptionLabel(fa_digits(f"{item['time']}  ·  {item['audio']} ثانیه صدا  ·  {item['proc']} ثانیه پردازش"))
        meta.setTextColor(QColor(120, 120, 120), QColor(160, 160, 160))
        col.addWidget(txt)
        col.addWidget(meta)
        lay.addLayout(col, 1)
        b1 = TransparentToolButton(FIF.COPY)
        b1.setToolTip("کپی")
        b1.clicked.connect(lambda: on_copy(item))
        b2 = TransparentToolButton(FIF.DELETE)
        b2.setToolTip("حذف")
        b2.clicked.connect(lambda: on_delete(self))
        lay.addWidget(b1, 0, Qt.AlignTop)
        lay.addWidget(b2, 0, Qt.AlignTop)


# ================================================================ pages
def build_home(win):
    eng = win.engine
    area, lay = page_shell("home", "صدانویس")

    # status card
    card = CardWidget()
    cl = QHBoxLayout(card)
    cl.setContentsMargins(20, 18, 20, 18)
    cl.setSpacing(16)
    win.dot = StatusDot()
    cl.addWidget(win.dot)
    col = QVBoxLayout()
    col.setSpacing(4)
    win.state_label = SubtitleLabel(STATE_TEXT["loading"])
    win.hint_label = BodyLabel("")
    win.hint_label.setWordWrap(True)
    col.addWidget(win.state_label)
    col.addWidget(win.hint_label)
    cl.addLayout(col, 1)
    win.test_btn = PrimaryPushButton(FIF.MICROPHONE, "ضبط آزمایشی")
    win.test_btn.setToolTip("بدون تایپ جایی، فقط متن را در تاریخچه نشان می‌دهد")
    win.test_btn.clicked.connect(lambda: eng.toggle(False))
    cl.addWidget(win.test_btn)
    lay.addWidget(card)

    # stats
    row = QHBoxLayout()
    row.setSpacing(12)
    win.stat_model = StatCard(FIF.ROBOT, "مدل فعال", "—")
    win.stat_key = StatCard(FIF.TAG, "کلید میانبر", key_label(eng.cfg["hotkey"]))
    win.stat_words = StatCard(FIF.EDIT, "کلمات امروز", fa_digits(eng.history.words_today()))
    for w in (win.stat_model, win.stat_key, win.stat_words):
        row.addWidget(w)
    lay.addLayout(row)

    # history header
    hh = QHBoxLayout()
    hh.addWidget(SubtitleLabel("تاریخچه"))
    hh.addStretch(1)
    clear_btn = TransparentPushButton(FIF.DELETE, "پاک کردن همه")
    hh.addWidget(clear_btn)
    lay.addSpacing(6)
    lay.addLayout(hh)

    win.hist_box = QVBoxLayout()
    win.hist_box.setSpacing(8)
    lay.addLayout(win.hist_box)
    win.hist_empty = BodyLabel("هنوز چیزی ننوشتی. کلید میانبر را نگه دار و حرف بزن؛ هر چه بگویی اینجا هم می‌ماند.")
    win.hist_empty.setWordWrap(True)
    win.hist_empty.setTextColor(QColor(120, 120, 120), QColor(160, 160, 160))
    lay.addWidget(win.hist_empty)
    lay.addStretch(1)

    def copy_item(item):
        QGuiApplication.clipboard().setText(item["text"])
        win.toast("کپی شد", "success", 1500)

    def delete_card(c):
        eng.history.remove(c.item)
        c.setParent(None)
        c.deleteLater()
        refresh_empty()

    def refresh_empty():
        win.hist_empty.setVisible(win.hist_box.count() == 0)
        win.stat_words.set_value(fa_digits(eng.history.words_today()))

    def add_card(item, top=True):
        c = HistoryCard(item, copy_item, delete_card)
        if top:
            win.hist_box.insertWidget(0, c)
        else:
            win.hist_box.addWidget(c)
        while win.hist_box.count() > 60:
            w = win.hist_box.takeAt(win.hist_box.count() - 1).widget()
            if w:
                w.deleteLater()
        refresh_empty()

    def clear_all():
        if not eng.history.items:
            return
        box = MessageBox("پاک کردن تاریخچه", "همهٔ متن‌های قبلی پاک شوند؟", win)
        box.yesButton.setText("پاک کن")
        box.cancelButton.setText("نه")
        if box.exec():
            eng.history.clear()
            while win.hist_box.count():
                w = win.hist_box.takeAt(0).widget()
                if w:
                    w.deleteLater()
            refresh_empty()

    clear_btn.clicked.connect(clear_all)
    for it in eng.history.items[:60]:
        add_card(it, top=False)
    refresh_empty()
    win.add_history_card = add_card
    return area


def build_settings(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("settings", "تنظیمات")

    def switch(card_parent, key, on_change=None):
        sw = SwitchButton()
        sw.setOnText("روشن")
        sw.setOffText("خاموش")
        sw.setChecked(bool(cfg.get(key)))

        def changed(v):
            cfg[key] = bool(v)
            eng.save()
            if on_change:
                on_change(v)
        sw.checkedChanged.connect(changed)
        return sw

    def card(group, icon, title, content, widget):
        c = SettingCard(icon, title, content)
        c.hBoxLayout.setContentsMargins(16, 0, 16, 0)
        c.hBoxLayout.addWidget(widget, 0, Qt.AlignVCenter)
        c.hBoxLayout.addSpacing(16)
        group.addSettingCard(c)
        return c

    def combo(options, current, on_change, width=240):
        cb = ComboBox()
        keys = list(options)
        cb.addItems([options[k] for k in keys])
        cb.setCurrentIndex(keys.index(current) if current in keys else 0)
        cb.setMinimumWidth(width)
        cb.currentIndexChanged.connect(lambda i: on_change(keys[i]))
        return cb

    # ---- recording
    g = SettingCardGroup("ضبط صدا")
    win.hotkey_btn = PushButton(key_label(cfg["hotkey"]))
    win.hotkey_btn.setMinimumWidth(140)

    def change_key():
        win.hotkey_btn.setText("کلید را بزن...")
        win.hotkey_btn.setEnabled(False)

        def done(name):
            win.hotkey_btn.setText(key_label(name))
            win.hotkey_btn.setEnabled(True)
            win.toast(f"کلید جدید: {key_label(name)}", "success", 2000)
        eng.capture_hotkey(done)
    win.hotkey_btn.clicked.connect(change_key)
    card(g, FIF.TAG, "کلید میانبر", "روی دکمه بزن و کلید دلخواه را فشار بده (Esc = بی‌خیال)", win.hotkey_btn)

    def set_mode(m):
        cfg["mode"] = m
        eng.save()
        eng.bind_hotkey()
        win.refresh_status()
    card(g, FIF.MICROPHONE, "حالت ضبط", "برای متن‌های طولانی حالت دوم راحت‌تر است",
         combo(MODE_TEXT, cfg["mode"], set_mode, 280))

    mic_row = QWidget()
    mr = QHBoxLayout(mic_row)
    mr.setContentsMargins(0, 0, 0, 0)
    mic_cb = ComboBox()
    mic_cb.setMinimumWidth(260)
    refresh = ToolButton(FIF.SYNC)
    refresh.setToolTip("به‌روزرسانی فهرست")
    mr.addWidget(mic_cb)
    mr.addWidget(refresh)

    def fill_mics():
        mic_cb.blockSignals(True)
        mic_cb.clear()
        names = [""] + core.list_microphones()
        mic_cb.addItems(["پیش‌فرض ویندوز"] + names[1:])
        cur = cfg.get("mic", "")
        mic_cb.setCurrentIndex(names.index(cur) if cur in names else 0)
        mic_cb.blockSignals(False)
        mic_cb._names = names
    fill_mics()
    mic_cb.currentIndexChanged.connect(lambda i: (cfg.__setitem__("mic", mic_cb._names[i]), eng.save()))
    refresh.clicked.connect(fill_mics)
    card(g, FIF.VOLUME, "میکروفون", "اگر چند میکروفون داری، اینجا انتخاب کن", mic_row)
    card(g, FIF.SPEAKERS, "صدای شروع و پایان", "یک بوق کوتاه موقع شروع و پایان ضبط", switch(None, "play_sounds"))
    lay.addWidget(g)

    # ---- text
    g = SettingCardGroup("متن")
    card(g, FIF.SPEED_HIGH, "سرعت یا دقت", "«دقیق» بهترین نتیجه را می‌دهد؛ «سریع» زودتر می‌نویسد",
         combo(QUALITY_TEXT, cfg.get("quality", "accurate"),
               lambda q: (cfg.__setitem__("quality", q), eng.save())))
    card(g, FIF.ALIGNMENT, "فاصله بعد از هر جمله", "جمله‌های پشت سر هم به هم نمی‌چسبند", switch(None, "add_space"))
    card(g, FIF.LANGUAGE, "علامت‌های فارسی", "تبدیل , ? ; به ، ؟ ؛ و ي/ك عربی به ی/ک فارسی", switch(None, "persian_punct"))
    card(g, FIF.HISTORY, "نگه داشتن تاریخچه", "متن‌ها فقط روی همین کامپیوتر ذخیره می‌شوند", switch(None, "keep_history"))
    lay.addWidget(g)

    # ---- appearance
    g = SettingCardGroup("ظاهر")

    def set_theme(t):
        cfg["theme"] = t
        eng.save()
        apply_theme(cfg)
    card(g, FIF.PALETTE, "حالت نمایش", "روشن، تیره یا هماهنگ با ویندوز",
         combo(THEME_TEXT, cfg.get("theme", "auto"), set_theme))
    card(g, FIF.VIEW, "پیام شناور روی صفحه", "نمایش وضعیت پایین صفحه موقع ضبط و نوشتن", switch(None, "show_overlay"))
    lay.addWidget(g)

    # ---- system
    g = SettingCardGroup("سیستم")
    auto = SwitchButton()
    auto.setOnText("روشن")
    auto.setOffText("خاموش")
    auto.setChecked(core.autostart_enabled())
    auto.checkedChanged.connect(lambda v: core.set_autostart(bool(v)))
    card(g, FIF.POWER_BUTTON, "اجرا همراه با ویندوز", "بی‌صدا کنار ساعت اجرا می‌شود", auto)
    card(g, FIF.HIDE, "بستن پنجره = رفتن کنار ساعت", "با بستن داشبورد، صدانویس همچنان کار می‌کند",
         switch(None, "close_to_tray"))
    folder = PushButton(FIF.FOLDER, "باز کردن")
    folder.clicked.connect(lambda: os.startfile(core.data_dir()) if hasattr(os, "startfile") else None)
    card(g, FIF.DEVELOPER_TOOLS, "پوشهٔ تنظیمات و گزارش خطا", core.data_dir(), folder)
    lay.addWidget(g)
    lay.addStretch(1)
    return area


class ModelCard(CardWidget):
    def __init__(self, win, name):
        super().__init__()
        self.win, self.name = win, name
        self.dl = None
        info = core.MODELS[name]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)
        top = QHBoxLayout()
        iw = IconWidget(FIF.ROBOT)
        iw.setFixedSize(28, 28)
        top.addWidget(iw)
        top.addSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(SubtitleLabel("مدل " + info["title"]))
        sub = BodyLabel(info["subtitle"])
        sub.setWordWrap(True)
        col.addWidget(sub)
        self.status = CaptionLabel("")
        col.addWidget(self.status)
        top.addLayout(col, 1)
        self.use_btn = PrimaryPushButton("استفاده")
        self.dl_btn = PrimaryPushButton(FIF.DOWNLOAD, "دانلود و نصب")
        self.cancel_btn = PushButton(FIF.PAUSE, "توقف")
        self.del_btn = TransparentToolButton(FIF.DELETE)
        self.del_btn.setToolTip("حذف مدل")
        for b in (self.use_btn, self.dl_btn, self.cancel_btn, self.del_btn):
            top.addWidget(b, 0, Qt.AlignVCenter)
        lay.addLayout(top)
        self.bar = ProgressBar()
        self.bar.setRange(0, 1000)
        self.bar_text = CaptionLabel("")
        lay.addWidget(self.bar)
        lay.addWidget(self.bar_text)
        self.use_btn.clicked.connect(lambda: win.engine.load_model(name))
        self.dl_btn.clicked.connect(self.start_download)
        self.cancel_btn.clicked.connect(self.stop_download)
        self.del_btn.clicked.connect(self.delete)
        self.refresh()

    def refresh(self):
        eng = self.win.engine
        installed = bool(core.model_path(self.name))
        active = eng.tr.name == self.name and eng.state not in ("error",)
        downloading = self.dl is not None
        partial = os.path.isdir(os.path.join(core.user_models_dir(), "." + self.name + ".partial"))
        size = core.MODELS[self.name]["size"]
        if active:
            self.status.setText("✓ در حال استفاده")
        elif installed:
            self.status.setText("نصب شده")
        elif downloading:
            self.status.setText(f"در حال دانلود — {size}")
        else:
            self.status.setText(f"نصب نشده — {size}" + (" (دانلود نیمه‌کاره، ادامه می‌دهد)" if partial else ""))
        self.use_btn.setVisible(installed and not active)
        self.use_btn.setEnabled(eng.state in ("ready", "error", "nomodel"))
        self.dl_btn.setVisible(not installed and not downloading)
        self.dl_btn.setText("ادامهٔ دانلود" if partial else "دانلود و نصب")
        self.cancel_btn.setVisible(downloading)
        self.del_btn.setVisible(installed and not active and core.model_deletable(self.name))
        self.bar.setVisible(downloading)
        self.bar_text.setVisible(downloading)

    def start_download(self):
        eng = self.win.engine

        def prog(done, total, speed):
            def ui():
                self.bar.setValue(int(1000 * done / max(total, 1)))
                s = f"{fmt_bytes(done)} از {fmt_bytes(total)}"
                if speed > 0:
                    s += f"  ·  {speed / 1024:.0f} کیلوبایت بر ثانیه"
                    left = (total - done) / speed
                    s += f"  ·  حدود {int(left // 60)} دقیقه مانده" if left >= 60 else "  ·  کمتر از یک دقیقه"
                self.bar_text.setText(fa_digits(s))
            eng.call(ui)

        def done(ok, msg):
            def ui():
                self.dl = None
                if ok:
                    self.win.toast(f"مدل {core.MODELS[self.name]['title']} نصب شد", "success", 4000)
                elif msg == "cancelled":
                    self.win.toast("دانلود متوقف شد؛ هر وقت بزنی از همان‌جا ادامه می‌دهد", "info", 3500)
                else:
                    self.win.toast("دانلود نشد: اینترنت یا فیلترشکن را چک کن و دوباره بزن؛ از همان‌جا ادامه می‌دهد",
                                   "error", 7000)
                self.win.refresh_models()
            eng.call(ui)

        self.dl = core.ModelDownloader(self.name, prog, done)
        self.bar.setValue(0)
        self.bar_text.setText("در حال اتصال...")
        self.dl.start()
        self.refresh()

    def stop_download(self):
        if self.dl:
            self.dl.stop()
            self.cancel_btn.setEnabled(False)
            QTimer.singleShot(1500, lambda: self.cancel_btn.setEnabled(True))

    def delete(self):
        box = MessageBox("حذف مدل", f"مدل {core.MODELS[self.name]['title']} از کامپیوتر پاک شود؟", self.win)
        box.yesButton.setText("حذف")
        box.cancelButton.setText("نه")
        if box.exec():
            core.delete_model(self.name)
            self.win.refresh_models()


def build_models(win):
    area, lay = page_shell("models", "مدل‌ها")
    note = BodyLabel("همهٔ مدل‌ها روی خود کامپیوتر اجرا می‌شوند و صدایت جایی فرستاده نمی‌شود. "
                     "دانلود قابل توقف است و دفعهٔ بعد از همان‌جا ادامه پیدا می‌کند.")
    note.setWordWrap(True)
    lay.addWidget(note)
    win.model_cards = [ModelCard(win, n) for n in core.MODELS]
    for c in win.model_cards:
        lay.addWidget(c)
    lay.addStretch(1)
    return area


def build_about(win):
    area, lay = page_shell("about", "درباره")
    card = CardWidget()
    cl = QHBoxLayout(card)
    cl.setContentsMargins(20, 20, 20, 20)
    logo = QLabel()
    logo.setPixmap(QIcon(core.resource("icon.ico")).pixmap(64, 64))
    cl.addWidget(logo)
    cl.addSpacing(12)
    col = QVBoxLayout()
    col.setSpacing(4)
    col.addWidget(SubtitleLabel("صدانویس"))
    col.addWidget(BodyLabel(fa_digits(f"نسخهٔ {core.VERSION} — تبدیل گفتار فارسی به متن، کاملاً آفلاین")))
    col.addWidget(BodyLabel(f"سازنده: {core.AUTHOR}"))
    links = QHBoxLayout()
    links.addWidget(HyperlinkButton(core.TELEGRAM, "تلگرام ‎@ccphort", None, FIF.SEND))
    links.addWidget(HyperlinkButton(core.GITHUB, "GitHub", None, FIF.GITHUB))
    links.addStretch(1)
    col.addLayout(links)
    cl.addLayout(col, 1)
    lay.addWidget(card)
    credits = CaptionLabel("موتور تبدیل گفتار: OpenAI Whisper و faster-whisper (MIT) — "
                           "رابط کاربری: Qt و QFluentWidgets (GPLv3)")
    credits.setWordWrap(True)
    lay.addWidget(credits)
    lay.addStretch(1)
    return area


class WhatsNewDialog(MessageBoxBase):
    def __init__(self, parent, version):
        super().__init__(parent)
        self.widget.setLayoutDirection(Qt.RightToLeft)
        self.viewLayout.addWidget(TitleLabel("چه چیزی تازه است؟"))
        self.viewLayout.addWidget(CaptionLabel(fa_digits(f"صدانویس نسخهٔ {version}")))
        self.viewLayout.addSpacing(6)
        for line in core.CHANGELOG.get(version, ["بهبودهای کوچک و رفع اشکال"]):
            row = QHBoxLayout()
            iw = IconWidget(FIF.ACCEPT)
            iw.setFixedSize(16, 16)
            row.addWidget(iw, 0, Qt.AlignTop)
            row.addSpacing(6)
            lb = BodyLabel(line)
            lb.setWordWrap(True)
            row.addWidget(lb, 1)
            self.viewLayout.addLayout(row)
        self.yesButton.setText("عالیه")
        self.cancelButton.hide()
        self.widget.setMinimumWidth(480)


def build_update(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("update", "به‌روزرسانی")
    card = CardWidget()
    cl = QVBoxLayout(card)
    cl.setContentsMargins(20, 18, 20, 18)
    cl.setSpacing(8)
    top = QHBoxLayout()
    iw = IconWidget(FIF.UPDATE)
    iw.setFixedSize(28, 28)
    top.addWidget(iw)
    top.addSpacing(8)
    col = QVBoxLayout()
    col.setSpacing(2)
    win.upd_title = SubtitleLabel("صدانویس به‌روز است")
    win.upd_sub = BodyLabel(fa_digits(f"نسخهٔ فعلی: {core.VERSION}"))
    col.addWidget(win.upd_title)
    col.addWidget(win.upd_sub)
    top.addLayout(col, 1)
    win.upd_check = PushButton(FIF.SYNC, "بررسی به‌روزرسانی")
    win.upd_install = PrimaryPushButton(FIF.DOWNLOAD, "دانلود و نصب")
    win.upd_stop = PushButton(FIF.PAUSE, "توقف")
    for b in (win.upd_check, win.upd_install, win.upd_stop):
        top.addWidget(b, 0, Qt.AlignVCenter)
    cl.addLayout(top)
    win.upd_notes = BodyLabel("")
    win.upd_notes.setWordWrap(True)
    win.upd_notes.setTextFormat(Qt.MarkdownText)
    win.upd_bar = ProgressBar()
    win.upd_bar.setRange(0, 1000)
    win.upd_bar_text = CaptionLabel("")
    cl.addWidget(win.upd_notes)
    cl.addWidget(win.upd_bar)
    cl.addWidget(win.upd_bar_text)
    lay.addWidget(card)

    g = SettingCardGroup("گزینه‌ها")
    sw = SwitchButton()
    sw.setOnText("روشن")
    sw.setOffText("خاموش")
    sw.setChecked(cfg.get("check_updates", True))
    sw.checkedChanged.connect(lambda v: (cfg.__setitem__("check_updates", bool(v)), eng.save()))
    c = SettingCard(FIF.SYNC, "بررسی خودکار", "هر بار که صدانویس اجرا می‌شود، بی‌صدا نسخهٔ جدید را چک می‌کند")
    c.hBoxLayout.setContentsMargins(16, 0, 16, 0)
    c.hBoxLayout.addWidget(sw, 0, Qt.AlignVCenter)
    c.hBoxLayout.addSpacing(16)
    g.addSettingCard(c)
    lay.addWidget(g)
    note = CaptionLabel("به‌روزرسانی فقط فایل‌های برنامه را عوض می‌کند؛ مدل‌ها، تنظیمات و تاریخچه دست نمی‌خورند. "
                        "اگر گیت‌هاب در دسترس نبود، فیلترشکن را روشن کن.")
    note.setWordWrap(True)
    lay.addWidget(note)
    lay.addStretch(1)

    st = {"info": None, "dl": None}

    def show(mode):
        win.upd_check.setVisible(mode in ("idle", "found", "error"))
        win.upd_check.setEnabled(mode != "checking")
        win.upd_install.setVisible(mode == "found")
        win.upd_stop.setVisible(mode == "downloading")
        win.upd_bar.setVisible(mode in ("downloading", "installing"))
        win.upd_bar_text.setVisible(mode in ("downloading", "installing"))
        win.upd_notes.setVisible(bool(st["info"]) and mode in ("found", "downloading"))

    def check(silent=False):
        if st["dl"]:
            return
        if not silent:
            win.upd_title.setText("در حال بررسی...")
        win.upd_check.setEnabled(False)

        def work():
            try:
                info = core.check_update()
                err = None
            except Exception as e:
                log(f"check_update: {e}")
                info, err = None, e
            eng.call(lambda: done(info, err, silent))
        threading.Thread(target=work, daemon=True).start()

    def done(info, err, silent):
        win.upd_check.setEnabled(True)
        st["info"] = info
        if err:
            win.upd_title.setText("بررسی نشد")
            win.upd_sub.setText("به گیت‌هاب وصل نشدم؛ اینترنت یا فیلترشکن را چک کن و دوباره بزن.")
            show("error")
        elif info:
            win.upd_title.setText(fa_digits(f"نسخهٔ {info['version']} آماده است"))
            win.upd_sub.setText(fa_digits(f"نسخهٔ فعلی: {core.VERSION}  ·  حجم دانلود: {fmt_bytes(info['size'])}"))
            win.upd_notes.setText(info["notes"])
            show("found")
            if silent:
                win.badge_update()
        else:
            win.upd_title.setText("صدانویس به‌روز است")
            win.upd_sub.setText(fa_digits(f"نسخهٔ فعلی: {core.VERSION}  ·  آخرین بررسی: {time.strftime('%H:%M')}"))
            show("idle")

    def install():
        info = st["info"]
        if not info:
            return

        def prog(d, total, speed):
            def ui():
                win.upd_bar.setValue(int(1000 * d / max(total, 1)))
                s = f"{fmt_bytes(d)} از {fmt_bytes(total)}"
                if speed > 0:
                    s += f"  ·  {speed / 1024:.0f} کیلوبایت بر ثانیه"
                win.upd_bar_text.setText(fa_digits(s))
            eng.call(ui)

        def fin(ok, res):
            def ui():
                st["dl"] = None
                if ok:
                    win.upd_title.setText("در حال نصب...")
                    win.upd_bar_text.setText("صدانویس چند ثانیه بسته می‌شود و با نسخهٔ جدید دوباره باز می‌شود.")
                    show("installing")
                    win.upd_bar.setValue(1000)
                    QTimer.singleShot(1500, lambda: (core.apply_update(res), win.quit_app()))
                elif res == "cancelled":
                    win.upd_title.setText(fa_digits(f"نسخهٔ {info['version']} آماده است"))
                    win.upd_install.setText("ادامهٔ دانلود")
                    show("found")
                else:
                    win.upd_title.setText("دانلود نشد")
                    win.upd_sub.setText("اینترنت یا فیلترشکن را چک کن و دوباره بزن؛ از همان‌جا ادامه می‌دهد.")
                    win.upd_install.setText("ادامهٔ دانلود")
                    show("found")
            eng.call(ui)

        st["dl"] = core.UpdateDownloader(info, prog, fin)
        win.upd_title.setText(fa_digits(f"در حال دانلود نسخهٔ {info['version']}..."))
        win.upd_bar.setValue(0)
        win.upd_bar_text.setText("در حال اتصال...")
        show("downloading")
        st["dl"].start()

    def stop():
        if st["dl"]:
            st["dl"].stop()

    win.upd_check.clicked.connect(lambda: check(False))
    win.upd_install.clicked.connect(install)
    win.upd_stop.clicked.connect(stop)
    show("idle")
    win.check_update = check
    return area


# ================================================================ theme
def apply_theme(cfg):
    t = cfg.get("theme", "auto")
    setTheme({"light": Theme.LIGHT, "dark": Theme.DARK}.get(t, Theme.AUTO), lazy=True)
    try:
        if sys.platform == "win32":
            from qframelesswindow.utils import getSystemAccentColor
            c = getSystemAccentColor()
            if c.isValid():
                setThemeColor(c)
                return
    except Exception:
        pass
    setThemeColor("#0067C0")


# ================================================================ main window
class MainWindow(FluentWindow):
    def __init__(self, engine, tray_mode=False):
        super().__init__()
        self.engine = engine
        self.setWindowTitle("صدانویس")
        self.setWindowIcon(QIcon(core.resource("icon.ico")))
        self.resize(1000, 720)
        self.setMinimumWidth(820)

        self.home = build_home(self)
        self.settings = build_settings(self)
        self.models = build_models(self)
        self.about = build_about(self)
        self.update_page = build_update(self)
        self.addSubInterface(self.home, FIF.HOME, "خانه")
        self.addSubInterface(self.models, FIF.ROBOT, "مدل‌ها")
        self.addSubInterface(self.update_page, FIF.UPDATE, "به‌روزرسانی", NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.settings, FIF.SETTING, "تنظیمات", NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.about, FIF.INFO, "درباره", NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(220)
        self.navigationInterface.setReturnButtonVisible(False)

        self.overlay = Overlay(engine)
        engine.stateChanged.connect(self.on_state)
        engine.notify.connect(self.on_notify)
        engine.transcribed.connect(self.on_transcribed)
        engine.modelChanged.connect(lambda _n: self.refresh_status())
        engine.hotkeyChanged.connect(lambda _n: self.refresh_status())

        self.tray = Tray(self)
        self.tray.show()

        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)
        self.refresh_status()

    # ---------- helpers
    def toast(self, text, kind="info", ms=2500):
        fn = {"success": InfoBar.success, "warning": InfoBar.warning,
              "error": InfoBar.error}.get(kind, InfoBar.info)
        if self.isVisible():
            fn("", text, duration=ms, position=InfoBarPosition.TOP, parent=self)

    def refresh_models(self):
        for c in getattr(self, "model_cards", []):
            c.refresh()

    def refresh_status(self):
        eng = self.engine
        s = eng.state
        self.dot.set_color(STATE_COLOR.get(s, "#8A8A8A"))
        self.state_label.setText(STATE_TEXT.get(s, s))
        k = key_label(eng.cfg["hotkey"])
        hint = {
            "ready": (f"هر جا مکان‌نما هست، کلید {k} را نگه دار، حرف بزن و رها کن."
                      if eng.cfg["mode"] == "hold" else
                      f"هر جا مکان‌نما هست، کلید {k} را بزن، حرف بزن و دوباره {k} را بزن."),
            "loading": "مدل در حال بارگذاری است؛ چند ثانیه طول می‌کشد.",
            "recording": "حرف بزن... کارت که تمام شد کلید را رها کن.",
            "busy": "متن به‌زودی همان‌جا تایپ می‌شود.",
            "error": "مدل بارگذاری نشد. از بخش مدل‌ها دوباره امتحان کن یا log.txt را ببین.",
            "nomodel": "از بخش «مدل‌ها» یکی از مدل‌ها را دانلود کن.",
        }.get(s, "")
        self.hint_label.setText(hint)
        self.test_btn.setText("توقف و نوشتن" if s == "recording" else "ضبط آزمایشی")
        self.test_btn.setEnabled(s in ("ready", "recording"))
        name = eng.tr.name
        self.stat_model.set_value(core.MODELS.get(name, {}).get("title", name or "—"))
        self.stat_key.set_value(k)
        self.refresh_models()
        self.tray.refresh()

    # ---------- engine events
    def on_state(self, s):
        self.refresh_status()
        if s == "recording":
            self.overlay.show_msg("در حال گوش دادن...", STATE_COLOR["recording"])
        elif s == "busy":
            self.overlay.show_msg("در حال نوشتن...", STATE_COLOR["busy"])
        elif s == "loading":
            self.overlay.show_msg("صدانویس در حال آماده شدن...", STATE_COLOR["loading"])
        elif s == "ready" and self.overlay.isVisible() and not self.overlay.hide_timer.isActive():
            self.overlay.hide()

    def on_notify(self, text, kind, ms):
        color = {"success": "#2EA043", "warning": "#E8912D", "error": "#D13438"}.get(kind, "#3B6FD6")
        self.overlay.show_msg(text, color, ms)
        if self.isActiveWindow():
            self.toast(text, kind, ms)

    def on_transcribed(self, item, pasted):
        self.overlay.hide()
        if self.engine.cfg.get("keep_history", True):
            self.add_history_card(item)
        if not pasted:
            self.toast(item["text"], "success", 6000)

    def badge_update(self):
        self.tray.showMessage("نسخهٔ جدید صدانویس آماده است",
                              "داشبورد ← به‌روزرسانی ← دانلود و نصب", QSystemTrayIcon.Information, 6000)
        if self.isVisible():
            InfoBar.info("", "نسخهٔ جدید صدانویس آماده است؛ از بخش «به‌روزرسانی» نصبش کن.",
                         duration=8000, position=InfoBarPosition.TOP, parent=self)
        self.pending_update_tab = True

    def maybe_whats_new(self):
        cfg = self.engine.cfg
        if cfg.get("last_seen_version") == core.VERSION:
            return
        cfg["last_seen_version"] = core.VERSION
        self.engine.save()
        WhatsNewDialog(self, core.VERSION).exec()

    # ---------- window
    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.engine.cfg.get("last_seen_version") != core.VERSION:
            QTimer.singleShot(400, self.maybe_whats_new)

    def closeEvent(self, e):
        if self.engine.cfg.get("close_to_tray", True) and not getattr(self, "_quitting", False):
            e.ignore()
            self.hide()
            if not self.engine.cfg.get("tray_hint_shown"):
                self.engine.cfg["tray_hint_shown"] = True
                self.engine.save()
                self.tray.showMessage("صدانویس هنوز روشن است",
                                      "کنار ساعت ویندوز منتظر کلید میانبر است. برای خروج، روی آیکون راست‌کلیک کن.",
                                      QSystemTrayIcon.Information, 5000)
            return
        self.quit_app()

    def quit_app(self):
        self._quitting = True
        self.engine.unbind()
        self.tray.hide()
        QApplication.quit()


# ================================================================ tray
def tray_icon(color):
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(24, 12, 16, 26, 8, 8)
    pen = QPen(QColor("white"), 4)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawArc(17, 18, 30, 28, 180 * 16, 180 * 16)
    p.drawLine(32, 46, 32, 53)
    p.drawLine(23, 53, 41, 53)
    p.end()
    return QIcon(pm)


class Tray(QSystemTrayIcon):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.menu = SystemTrayMenu(parent=win)
        self.menu.setLayoutDirection(Qt.RightToLeft)
        self.status_act = Action(FIF.INFO, "")
        self.status_act.setEnabled(False)
        self.menu.addAction(self.status_act)
        self.menu.addSeparator()
        self.menu.addAction(Action(FIF.HOME, "باز کردن داشبورد", triggered=win.show_window))
        self.menu.addAction(Action(FIF.SETTING, "تنظیمات", triggered=lambda: (
            win.show_window(), win.switchTo(win.settings))))
        self.menu.addSeparator()
        self.menu.addAction(Action(FIF.CLOSE if hasattr(FIF, "CLOSE") else FIF.CANCEL, "خروج",
                                   triggered=win.quit_app))
        self.setContextMenu(self.menu)
        self.activated.connect(self.on_activated)
        self.refresh()

    def on_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.win.show_window()

    def refresh(self):
        s = self.win.engine.state
        self.setIcon(tray_icon(STATE_COLOR.get(s, "#8A8A8A")))
        txt = f"صدانویس — {STATE_TEXT.get(s, s)}"
        if s == "ready":
            txt += f" ({key_label(self.win.engine.cfg['hotkey'])})"
        self.setToolTip(txt)
        self.status_act.setText(txt)


# ================================================================ app entry
IPC_NAME = "SedaNevis-ipc-v1"


def run(tray_mode=False, ui_selftest=None):
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(core.APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if not ui_selftest:
        sock = QLocalSocket()
        sock.connectToServer(IPC_NAME)
        if sock.waitForConnected(300):
            sock.write(b"show")
            sock.waitForBytesWritten(300)
            return 0
        QLocalServer.removeServer(IPC_NAME)

    cfg = core.load_config()
    apply_theme(cfg)
    engine = Engine(cfg, core.History())
    win = MainWindow(engine, tray_mode)

    if ui_selftest:
        win.show()
        def snap():
            for page in (win.home, win.settings, win.models, win.about, win.update_page):
                win.switchTo(page)
                t = time.time()
                while time.time() - t < 0.8:
                    app.processEvents()
                win.grab().save(f"{ui_selftest}-{page.objectName()}.png")
            setTheme(Theme.DARK)
            app.processEvents()
            win.switchTo(win.home)
            t = time.time()
            while time.time() - t < 0.8:
                app.processEvents()
            win.grab().save(f"{ui_selftest}-home-dark.png")
            dlg = WhatsNewDialog(win, core.VERSION)
            dlg.show()
            t = time.time()
            while time.time() - t < 0.8:
                app.processEvents()
            win.grab().save(f"{ui_selftest}-whatsnew.png")
            dlg.close()
            app.quit()
        QTimer.singleShot(1200, snap)
        return app.exec()

    server = QLocalServer()
    server.listen(IPC_NAME)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_window()))
    win._server = server

    if not tray_mode:
        win.show_window()
    engine.bind_hotkey()
    engine.load_model()
    if cfg.get("check_updates", True):
        QTimer.singleShot(8000, lambda: win.check_update(True))
    return app.exec()
