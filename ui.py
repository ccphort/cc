# -*- coding: utf-8 -*-
"""داشبورد تایپینو با طراحی Fluent ویندوز ۱۱."""
import os
import sys
import threading
import time
import traceback
import webbrowser

from PySide6.QtCore import Qt, QObject, Signal, QTimer, QRectF, QSize, QUrl
from PySide6.QtGui import (QColor, QIcon, QPainter, QPixmap, QPen, QBrush, QDesktopServices, QFont,
                           QGuiApplication, QFontDatabase)
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QSystemTrayIcon, QFrame, QSizePolicy, QBoxLayout, QFileDialog)
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from qfluentwidgets import (FlowLayout, FluentWindow, FluentIcon as FIF, NavigationItemPosition, ScrollArea,
                            SettingCardGroup, SettingCard, SwitchButton, ComboBox, PushButton,
                            PrimaryPushButton, TransparentPushButton, TransparentToolButton,
                            ToolButton, CardWidget, SimpleCardWidget, TitleLabel, SubtitleLabel,
                            BodyLabel, CaptionLabel, StrongBodyLabel, ProgressBar, InfoBar,
                            InfoBarPosition, HyperlinkButton, IconWidget, setTheme, Theme,
                            setThemeColor, isDarkTheme, SystemTrayMenu, Action, MessageBox,
                            qconfig, MessageBoxBase, LineEdit, SearchLineEdit, setFontFamilies,
                            PlainTextEdit)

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
LIVE_TEXT = {"on": "روشن (پیشنهادی)", "off": "خاموش (بعد از رها کردن)"}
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


ACCENTS = {"violet": ("بنفش یاسی", "#6C5CE7"), "orange": ("نارنجی", "#FF7A1A"), "windows": ("رنگ ویندوز", None), "blue": ("آبی", "#0A84FF"),
           "purple": ("بنفش", "#9B5DE5"), "green": ("سبز", "#2EB872"), "pink": ("صورتی", "#F25C9A")}


def emo(name):
    return QIcon(core.resource(f"emoji/{name}.png"))


def emoji_pixmap(name, size):
    return QIcon(core.resource(f"emoji/{name}.png")).pixmap(size, size)


class Emoji(QLabel):
    def __init__(self, name, size=32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setPixmap(QIcon(core.resource(f"emoji/{name}.png")).pixmap(size, size))
        self.setScaledContents(True)


APP_FONT = "Segoe UI"


def load_fonts(app):
    """Register the bundled IRANSansX font and make it the app-wide font."""
    global APP_FONT
    import glob
    fams = set()
    dirs = [os.path.join(d, "fonts") for d in (getattr(sys, "_MEIPASS", None), core.base_dir(),
                                                  os.path.join(core.base_dir(), "_internal")) if d]
    files = []
    for d in dirs:
        files = sorted(glob.glob(os.path.join(d, "*.ttf")))
        if files:
            break
    log(f"font files: {len(files)} in {dirs}")
    for f in files:
        i = QFontDatabase.addApplicationFont(f)
        if i >= 0:
            fams.update(QFontDatabase.applicationFontFamilies(i))
    if "IRANSansXFaNum" in fams:
        APP_FONT = "IRANSansXFaNum"
        setFontFamilies([APP_FONT, "Segoe UI"])
        f = QFont(APP_FONT, 10)
        f.setHintingPreference(QFont.PreferNoHinting)
        app.setFont(f)
    log(f"fonts: {sorted(fams)}")


# ---------------------------------------------------------------- right-to-left navigation items
def _patch_navigation_rtl():
    from PySide6.QtCore import QRect, QPoint, QRectF as _QRectF
    from PySide6.QtGui import QCursor
    from qfluentwidgets.components.navigation import navigation_widget as nw
    from qfluentwidgets.common.icon import drawIcon
    from qfluentwidgets.common.color import autoFallbackThemeColor

    def indicatorRect(self):
        m = self._margins()
        return _QRectF(self.width() - m.right() - 3, 10, 3, 16)

    def paintEvent(self, e):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        painter.setPen(Qt.NoPen)
        if self.isPressed:
            painter.setOpacity(0.7)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        c = 255 if isDarkTheme() else 0
        m = self._margins()
        pl, pr = m.left(), m.right()
        globalRect = QRect(self.mapToGlobal(QPoint()), self.size())
        if self._canDrawIndicator():
            painter.setBrush(QColor(c, c, c, 6 if self.isEnter else 10))
            painter.drawRoundedRect(self.rect(), 5, 5)
            painter.setBrush(autoFallbackThemeColor(self.lightIndicatorColor, self.darkIndicatorColor))
            painter.drawRoundedRect(self.indicatorRect(), 1.5, 1.5)
        elif ((self.isEnter and globalRect.contains(QCursor.pos())) or self.isAboutSelected) and self.isEnabled():
            painter.setBrush(QColor(c, c, c, 6 if self.isAboutSelected else 10))
            painter.drawRoundedRect(self.rect(), 5, 5)
        w = self.width()
        if self.isCompacted:
            drawIcon(self._icon, painter, _QRectF(11.5 + pl, 8, 20, 20))
            return
        drawIcon(self._icon, painter, _QRectF(w - pr - 12 - 20, 8, 20, 20))
        painter.setFont(self.font())
        painter.setPen(self.textColor())
        right = w - pr - 44
        painter.drawText(_QRectF(13 + pl, 0, right - 13 - pl, self.height()),
                         Qt.AlignVCenter | Qt.AlignRight | Qt.AlignAbsolute, self.text())

    nw.NavigationPushButton.paintEvent = paintEvent
    nw.NavigationPushButton.indicatorRect = indicatorRect


_patch_navigation_rtl()


# ================================================================ engine
class Engine(QObject):
    stateChanged = Signal(str)
    notify = Signal(str, str, int)              # text, kind(info/success/warning/error), ms
    transcribed = Signal(object, bool)          # history item, pasted
    modelChanged = Signal(str)
    hotkeyChanged = Signal(str)
    mtChanged = Signal(str)
    ytTriggered = Signal()
    liveText = Signal(str)
    commandHeard = Signal(str)
    _invoke = Signal(object)

    def __init__(self, cfg, history, stats=None):
        super().__init__()
        self.cfg = cfg
        self.history = history
        self.stats = stats or core.Stats()
        self.tr = core.Transcriber()
        self.rec = core.Recorder()
        self.mt = core.TextTranslator()
        self.mt_state = "none"          # none | loading | ready | error
        self.voice_cb = None
        self.state = "loading"
        self.paste_after = True
        self.hooks = []
        self.capturing = False
        self.command_mode = False
        self.assist_hooks = []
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

    # ---------- translator
    def load_mt(self, name=None, done=None):
        inst = core.installed_mt_models()
        if not inst:
            self.mt_state = "none"
            self.call(lambda: self.mtChanged.emit("none"))
            return
        name = name or self.cfg.get("mt_model")
        if name not in inst:
            name = inst[0]
        if self.mt_state == "loading" or (self.mt_state == "ready" and self.mt.name == name):
            if done and self.mt_state == "ready":
                self.call(done)
            return
        self.mt_state = "loading"
        self.call(lambda: self.mtChanged.emit("loading"))

        def work():
            try:
                self.mt.load(name)
                self.cfg["mt_model"] = name
                self.save()
                self.mt_state = "ready"
                if done:
                    self.call(done)
            except Exception:
                log(traceback.format_exc())
                self.mt_state = "error"
            self.call(lambda: self.mtChanged.emit(self.mt_state))

        threading.Thread(target=work, daemon=True).start()

    def translate(self, text, src, tgt, done):
        """Translate in a worker thread; done(result or None) on the UI thread."""
        def work():
            try:
                t0 = time.time()
                out = self.mt.translate(text, src, tgt)
                log(f"translate {src}->{tgt} {len(text)} chars in {time.time() - t0:.1f}s")
            except Exception:
                log(traceback.format_exc())
                out = None
            self.call(lambda: done(out))

        threading.Thread(target=work, daemon=True).start()

    def start_voice(self, cb):
        """Record from the translator page; cb(text) gets the transcript."""
        if self.state != "ready":
            self.start_rec(False)           # shows the right warning
            return False
        try:
            self.rec.start(self.cfg.get("mic", ""))
        except Exception:
            log(traceback.format_exc())
            self.call(lambda: self.notify.emit("میکروفون پیدا نشد یا در دسترس نیست", "error", 4000))
            return False
        if self.cfg.get("play_sounds", True):
            core.beep("start")
        self.voice_cb = cb
        self.set_state("recording")
        return True

    def stop_voice(self, language):
        if self.state != "recording" or not self.voice_cb:
            return
        cb, self.voice_cb = self.voice_cb, None
        audio = self.rec.stop()
        if self.cfg.get("play_sounds", True):
            core.beep("stop")
        if len(audio) < core.SAMPLE_RATE * 0.4:
            self.set_state("ready")
            self.call(lambda: cb(""))
            return
        self.set_state("busy")

        def work():
            text = ""
            try:
                text = self.tr.transcribe(audio, core.QUALITY_BEAM.get(self.cfg.get("quality"), 5),
                                          True, core.prompt_for(self.cfg) if language == "fa" else None,
                                          language=language)
                if language is None and core.detect_lang(text) == "fa":
                    text = core.clean_text(text)
            except Exception:
                log(traceback.format_exc())
            self.set_state("ready")
            self.call(lambda: cb(text))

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

    def bind_assistant_hotkey(self):
        try:
            import keyboard
            for h in self.assist_hooks:
                try:
                    keyboard.unhook(h)
                except Exception:
                    pass
            self.assist_hooks = []
            key = self.cfg.get("assistant_hotkey", "f10")
            if not key or key == self.cfg.get("hotkey"):
                return
            self.assist_hooks.append(keyboard.on_press_key(key, lambda e: self.start_command(), suppress=True))
            self.assist_hooks.append(keyboard.on_release_key(key, lambda e: self.stop_command(), suppress=True))
            log(f"assistant hotkey bound: {key}")
        except Exception:
            log(traceback.format_exc())

    def start_command(self):
        """Record a voice command for the assistant (hold the assistant key)."""
        if self.state == "recording":
            return False
        if self.state != "ready":
            self.start_rec(False)          # shows the right warning
            return False
        self.command_mode = True
        self.start_rec(False)
        if self.state != "recording":
            self.command_mode = False
            return False
        return True

    def stop_command(self):
        if self.command_mode and self.state == "recording":
            self.stop_rec()

    def bind_yt_hotkey(self):
        try:
            import keyboard
            if getattr(self, "yt_hook", None) is not None:
                try:
                    keyboard.remove_hotkey(self.yt_hook)
                except Exception:
                    pass
                self.yt_hook = None
            combo = self.cfg.get("yt_hotkey") or "ctrl+alt+d"
            self.yt_hook = keyboard.add_hotkey(combo, lambda: self.call(self.ytTriggered.emit),
                                               suppress=False, trigger_on_release=True)
            log(f"yt hotkey bound: {combo}")
        except Exception:
            log(traceback.format_exc())

    def capture_yt_hotkey(self, done):
        """Wait for a key combination (e.g. ctrl+alt+d), save it; done(name) on the UI thread."""
        if self.capturing:
            return
        self.capturing = True

        def grab():
            name = self.cfg.get("yt_hotkey") or "ctrl+alt+d"
            try:
                import keyboard
                if getattr(self, "yt_hook", None) is not None:
                    keyboard.remove_hotkey(self.yt_hook)
                    self.yt_hook = None
                combo = keyboard.read_hotkey(suppress=False)
                if combo and combo not in ("esc", "escape"):
                    name = combo
                time.sleep(0.3)
            except Exception:
                log(traceback.format_exc())
            self.cfg["yt_hotkey"] = name
            self.save()
            self.capturing = False
            self.bind_yt_hotkey()
            self.call(lambda: done(name))

        threading.Thread(target=grab, daemon=True).start()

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
                   "nomodel": "اول از بخش مدل‌ها یک مدل نصب کن"}.get(self.state, "تایپینو آماده نیست")
            self.call(lambda: self.notify.emit(msg, "warning", 2500))
            return
        try:
            self.paste_after = paste
            self.rec.start(self.cfg.get("mic", ""))
            if self.cfg.get("play_sounds", True):
                core.beep("start")
            self.live = None
            mode = self.cfg.get("live_typing", "on")
            if paste and mode != "off" and self.tr.tiny and not self.voice_cb:
                self.start_live()
            self.set_state("recording")
        except Exception:
            log(traceback.format_exc())
            self.call(lambda: self.notify.emit("میکروفون پیدا نشد یا در دسترس نیست", "error", 4000))

    # ---------- live typing (Telegram TinyASR streaming)
    def start_live(self):
        try:
            sess = self.tr.stream(core.QUALITY_BEAM.get(self.cfg.get("quality"), 4), core.prompt_for(self.cfg))
        except Exception:
            log(traceback.format_exc())
            return
        typer = core.LiveTyper(self.cfg, on_preview=lambda t: self.call(lambda: self.liveText.emit(t)))
        live = {"sess": sess, "typer": typer, "stop": threading.Event(),
                "t0": time.time(), "samples": 0}
        self.live = live

        def loop():
            try:
                while not live["stop"].is_set():
                    time.sleep(0.12)
                    a = self.rec.take_new()
                    if len(a):
                        live["samples"] += len(a)
                        with self.tr.lock:
                            ev = sess.push(a)
                        live["typer"].handle(ev)
                a = self.rec.take_new()
                if len(a):
                    live["samples"] += len(a)
                    with self.tr.lock:
                        live["typer"].handle(sess.push(a))
                with self.tr.lock:
                    live["typer"].handle(sess.finish())
            except Exception:
                log(traceback.format_exc())
            finally:
                sess.close()
                live["done"] = True
                self.finish_live(live)

        live["thread"] = threading.Thread(target=loop, daemon=True)
        live["thread"].start()

    def finish_live(self, live):
        text = live["typer"].text()
        secs_audio = live["samples"] / core.SAMPLE_RATE
        log(f"live: {secs_audio:.1f}s audio: {text}")
        if text:
            self.stats.add(len(text.split()), secs_audio)
            item = {"text": text, "time": time.strftime("%Y-%m-%d %H:%M"),
                    "audio": round(secs_audio, 1), "proc": 0.0}
            if self.cfg.get("keep_history", True):
                item = self.history.add(text, secs_audio, 0.0)
            self.call(lambda: self.transcribed.emit(item, True))
        elif secs_audio > 0.6:
            self.call(lambda: self.notify.emit("چیزی نشنیدم", "warning", 1800))
        self.set_state("ready")

    def stop_rec(self):
        if self.state != "recording":
            return
        if self.voice_cb:
            return
        if getattr(self, "live", None):
            live, self.live = self.live, None
            self.rec.stop()
            if self.cfg.get("play_sounds", True):
                core.beep("stop")
            self.set_state("busy")
            live["stop"].set()
            return
        audio = self.rec.stop()
        if self.cfg.get("play_sounds", True):
            core.beep("stop")
        command, self.command_mode = self.command_mode, False
        if len(audio) < core.SAMPLE_RATE * 0.4:
            self.set_state("ready")
            return
        self.set_state("busy")
        paste = self.paste_after
        if command:
            def cmd_work():
                text = ""
                try:
                    text = self.tr.transcribe(audio, core.QUALITY_BEAM.get(self.cfg.get("quality"), 5), False,
                                              core.prompt_for(self.cfg))
                    log(f"command: {text}")
                except Exception:
                    log(traceback.format_exc())
                self.set_state("ready")
                self.call(lambda: self.commandHeard.emit(text))
            threading.Thread(target=cmd_work, daemon=True).start()
            return

        def work():
            try:
                t0 = time.time()
                text = self.tr.transcribe(audio, core.QUALITY_BEAM.get(self.cfg.get("quality"), 5),
                                          self.cfg.get("persian_punct", True), core.prompt_for(self.cfg))
                text = core.postprocess(text, self.cfg)
                secs = time.time() - t0
                log(f"{len(audio) / core.SAMPLE_RATE:.1f}s audio -> {secs:.1f}s: {text}")
                if text:
                    self.stats.add(len(text.split()), len(audio) / core.SAMPLE_RATE)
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
        f = QFont(APP_FONT, 11)
        f.setBold(True)
        self.setFont(f)
        w = self.fontMetrics().horizontalAdvance(text) + 76
        self.resize(max(w, 220), 48)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        y = scr.top() + 36 if self.engine.cfg.get("overlay_pos") == "top" else scr.bottom() - self.height() - 36
        self.move(scr.center().x() - self.width() // 2, y)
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

    def show_live(self, text):
        """Words heard so far (Telegram model), shown while still recording or finishing."""
        if not self.engine.cfg.get("show_overlay", True) or self.engine.state not in ("recording", "busy"):
            return
        if not text:
            text = "در حال گوش دادن..." if self.engine.state == "recording" else "در حال نوشتن..."
        f = QFont(APP_FONT, 11)
        f.setBold(True)
        self.setFont(f)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        maxw = int(scr.width() * 0.6)
        fm = self.fontMetrics()
        # keep the end of the sentence visible
        shown = text
        while fm.horizontalAdvance(shown) + 76 > maxw and len(shown) > 10:
            shown = shown[1:]
        if shown != text:
            shown = "…" + shown.lstrip()
        self.text = shown
        w = min(max(fm.horizontalAdvance(shown) + 96, 220), maxw)
        if abs(w - self.width()) > 4 or not self.isVisible():
            self.resize(w, 48)
            y = scr.top() + 36 if self.engine.cfg.get("overlay_pos") == "top" else scr.bottom() - self.height() - 36
            self.move(scr.center().x() - self.width() // 2, y)
        self.show()
        self.hide_timer.stop()
        self.update()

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
        tr = r.adjusted(18, 0, -46, 0)
        txt = p.fontMetrics().elidedText(self.text, Qt.ElideLeft, int(tr.width()))
        p.drawText(tr, Qt.AlignVCenter | Qt.AlignRight, txt)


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


def page_shell(name, title, emoji=None):
    """A scrollable page with a big title; returns (scroll_area, layout)."""
    area = ScrollArea()
    area.setObjectName(name)
    area.setWidgetResizable(True)
    area.setStyleSheet("QScrollArea{background:transparent;border:none}")
    inner = QWidget()
    inner.setStyleSheet("background:transparent")
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(28, 14, 28, 24)
    lay.setSpacing(16)
    head = QHBoxLayout()
    head.setSpacing(12)
    if emoji:
        import ui_theme
        head.addWidget(ui_theme.IconTile(emoji, ui_theme.VIOLET, 48))
    tl = TitleLabel(title)
    tl.setFont(QFont(APP_FONT, 18, QFont.Bold))
    head.addWidget(tl)
    head.addStretch(1)
    lay.addLayout(head)
    area.head = head
    area.setWidget(inner)
    area.setLayoutDirection(Qt.RightToLeft)
    area.enableTransparentBackground() if hasattr(area, "enableTransparentBackground") else None
    return area, lay


class StatCard(SimpleCardWidget):
    def __init__(self, icon, title, value):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        import ui_theme
        StatCard._n = getattr(StatCard, "_n", -1) + 1
        iw = ui_theme.IconTile(icon, ui_theme.TILE_COLORS[StatCard._n % len(ui_theme.TILE_COLORS)], 50) \
            if isinstance(icon, str) else IconWidget(icon)
        if not isinstance(icon, str):
            iw.setFixedSize(22, 22)
        lay.addWidget(iw)
        lay.addSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.cap = CaptionLabel(title)
        self.cap.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
        self.val = StrongBodyLabel(value)
        self.val.setFont(QFont(APP_FONT, 13, QFont.Bold))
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
    import ui_theme as T
    eng = win.engine
    area, lay = page_shell("home", "", None)
    while area.head.count():                       # the home page has its own top bar instead of a title
        it = area.head.takeAt(0)
        if it.widget():
            it.widget().deleteLater()

    # ---- top bar: search, theme, update bell, avatar
    top = area.head
    win.home_search = SearchLineEdit()
    win.home_search.setPlaceholderText("جست‌وجو در متن‌هایی که گفتی...")
    win.home_search.setFixedWidth(320)
    top.addWidget(win.home_search)
    top.addStretch(1)
    win.theme_btn = TransparentToolButton()
    win.theme_btn.setFixedSize(40, 40)
    win.theme_btn.setIconSize(QSize(24, 24))
    win.bell_btn = TransparentToolButton(emo("light_bulb"))
    win.bell_btn.setFixedSize(40, 40)
    win.bell_btn.setIconSize(QSize(24, 24))
    win.bell_btn.setToolTip("به‌روزرسانی")
    win.bell_btn.clicked.connect(lambda: win.switchTo(win.update_page))

    def sync_theme_btn():
        dark = isDarkTheme()
        win.theme_btn.setIcon(emo("sun" if dark else "crescent_moon"))
        win.theme_btn.setToolTip("حالت روشن" if dark else "حالت تیره")
        if hasattr(win, "sidebar"):
            win.sidebar.restyle()
        win.home_name.setStyleSheet(f"color:{'#F1EFFA' if dark else '#24213A'}")
        if hasattr(win, "refresh_home_side"):
            win.refresh_home_side()

    def toggle_theme():
        eng.cfg["theme"] = "light" if isDarkTheme() else "dark"
        eng.save()
        apply_theme(eng.cfg)
        QTimer.singleShot(50, sync_theme_btn)
        if hasattr(win, "theme_combo"):
            win.theme_combo.blockSignals(True)
            win.theme_combo.setCurrentIndex(list(THEME_TEXT).index(eng.cfg["theme"]))
            win.theme_combo.blockSignals(False)
    win.theme_btn.clicked.connect(toggle_theme)
    win.sync_theme_btn = sync_theme_btn
    top.addWidget(win.theme_btn)
    top.addWidget(win.bell_btn)
    top.addSpacing(6)
    uname = T.user_name(eng.cfg)
    win.home_name = QLabel(uname)
    win.home_name.setFont(T.font(10, True))
    top.addWidget(win.home_name)
    win.home_avatar = T.Avatar(uname, 40)
    top.addWidget(win.home_avatar)
    sync_theme_btn()

    # ---- two columns: main (right) and side (left)
    cols = QHBoxLayout()
    cols.setSpacing(18)
    main = QVBoxLayout()
    main.setSpacing(16)
    side = QVBoxLayout()
    side.setSpacing(16)
    cols.addLayout(main, 1)
    sidew = QWidget()
    sidew.setFixedWidth(286)
    sidew.setLayout(side)
    side.setContentsMargins(0, 0, 0, 0)
    cols.addWidget(sidew, 0, Qt.AlignTop)
    lay.addLayout(cols)

    # hero banner
    first = uname.split()[0] if uname else ""
    hero = T.Hero(f"سلام{(' ' + first) if first else ''}، {T.greeting()}!", "", "studio_microphone", "sparkles")
    win.dot = T.Pill(STATE_TEXT["loading"], STATE_COLOR["loading"])
    hero.top.insertWidget(0, win.dot)
    win.state_label = hero.title

    def set_home_name():
        n = T.user_name(eng.cfg)
        win.home_name.setText(n)
        win.home_avatar.letter = (n or "؟").strip()[:1]
        win.home_avatar.update()
        f_ = n.split()[0] if n else ""
        hero.title.setText(f"سلام{(' ' + f_) if f_ else ''}، {T.greeting()}!")
    win.set_home_name = set_home_name
    win.hint_label = hero.sub
    win.test_btn = hero.add_button(T.hero_button("ضبط آزمایشی", solid=True))
    win.test_btn.setToolTip("بدون تایپ جایی، فقط متن را در تاریخچه نشان می‌دهد")
    win.test_btn.clicked.connect(lambda: eng.toggle(False))
    song_btn = hero.add_button(T.hero_button("پیدا کردن آهنگ"))
    song_btn.clicked.connect(lambda: win.switchTo(win.song_page))
    hero.finish()
    T.shadow(hero, 34, 60, 10)
    main.addWidget(hero)

    # stats
    row = QHBoxLayout()
    row.setSpacing(14)
    win.stat_model = StatCard("robot", "مدل فعال", "—")
    win.stat_key = StatCard("keyboard", "کلید میانبر", key_label(eng.cfg["hotkey"]))
    win.stat_words = StatCard("fire", "کلمات امروز", fa_digits(eng.stats.today()))
    for w in (win.stat_model, win.stat_key, win.stat_words):
        T.shadow(w, 24, 16, 4)
        row.addWidget(w)
    main.addLayout(row)

    # ---- side: today's goal
    goal_card = SimpleCardWidget()
    T.shadow(goal_card, 24, 16, 4)
    gl = QVBoxLayout(goal_card)
    gl.setContentsMargins(18, 16, 18, 18)
    gl.setSpacing(10)
    gt = BodyLabel("هدف امروز")
    gt.setFont(T.font(11, True))
    gl.addWidget(gt)
    gsub = CaptionLabel("هر چه بیشتر بگویی، کمتر تایپ می‌کنی")
    gsub.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
    gl.addWidget(gsub)
    goal_rows = []
    for emoji_, color_ in (("fire", "#7C6CF2"), ("stopwatch", "#FF8A3D")):
        r_ = QHBoxLayout()
        r_.setSpacing(10)
        r_.addWidget(T.IconTile(emoji_, color_, 36))
        c_ = QVBoxLayout()
        c_.setSpacing(5)
        bar = T.SoftBar(color_)
        lbl = QHBoxLayout()
        a_ = CaptionLabel("")
        b_ = CaptionLabel("")
        b_.setTextColor(QColor(130, 125, 150), QColor(170, 165, 190))
        lbl.addWidget(a_)
        lbl.addStretch(1)
        lbl.addWidget(b_)
        c_.addWidget(bar)
        c_.addLayout(lbl)
        r_.addLayout(c_, 1)
        gl.addLayout(r_)
        goal_rows.append((bar, a_, b_))
    side.addWidget(goal_card)

    def recent_card(title, emoji_list, on_all):
        card = SimpleCardWidget()
        T.shadow(card, 24, 16, 4)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(8)
        cl.addWidget(T.SectionTitle(title, "دیدن همه", on_all))
        body = QVBoxLayout()
        body.setSpacing(6)
        cl.addLayout(body)
        side.addWidget(card)
        return body

    songs_body = recent_card("آهنگ‌های اخیر", None, lambda: win.switchTo(win.song_page))
    dls_body = recent_card("دانلودهای اخیر", None, lambda: win.switchTo(win.yt_page))
    side.addStretch(1)

    def fill_recent(body, items, emoji_, color_, sub_key, open_page, btn_text):
        while body.count():
            it = body.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if not items:
            e_ = CaptionLabel("هنوز چیزی نیست")
            e_.setTextColor(QColor(140, 135, 160), QColor(160, 155, 180))
            body.addWidget(e_)
            return
        for n, it in enumerate(items[:3]):
            w = T.SoftRow()
            rl = QHBoxLayout(w)
            rl.setContentsMargins(8, 7, 8, 7)
            rl.setSpacing(9)
            rl.addWidget(T.IconTile(emoji_, T.TILE_COLORS[(n + 1) % len(T.TILE_COLORS)], 34))
            cc = QVBoxLayout()
            cc.setSpacing(0)
            t_ = BodyLabel(it.get("title", ""))
            t_.setFont(T.font(9, True))
            t_.setMaximumWidth(140)
            t_.setText(t_.fontMetrics().elidedText(it.get("title", ""), Qt.ElideLeft if False else Qt.ElideRight, 140))
            s_ = CaptionLabel(sub_key(it))
            s_.setTextColor(QColor(140, 135, 160), QColor(160, 155, 180))
            s_.setText(s_.fontMetrics().elidedText(sub_key(it), Qt.ElideRight, 140))
            cc.addWidget(t_)
            cc.addWidget(s_)
            rl.addLayout(cc, 1)
            b = PrimaryPushButton(btn_text)
            b.setFixedHeight(28)
            b.clicked.connect(open_page)
            rl.addWidget(b)
            body.addWidget(w)

    def refresh_side():
        words = eng.stats.today()
        goal = int(eng.cfg.get("daily_goal", 300) or 300)
        bar, a_, b_ = goal_rows[0]
        bar.set_value(words / goal)
        a_.setText(fa_digits(f"{words} از {goal} کلمه"))
        b_.setText(fa_digits(f"{min(100, int(words * 100 / goal))}٪"))
        mins = eng.stats.saved_minutes() if hasattr(eng.stats, "saved_minutes") else 0
        bar, a_, b_ = goal_rows[1]
        bar.set_value(min(1.0, mins / 60))
        a_.setText(fa_digits(f"{mins:.0f} دقیقه وقت صرفه‌جویی شده"))
        b_.setText("تا امروز")
        songs = list(reversed(eng.cfg.get("song_recent", [])))
        fill_recent(songs_body, songs, "musical_note", "#F2558E", lambda i: i.get("artist", ""),
                    lambda: win.switchTo(win.song_page), "باز کن")
        dls = list(reversed(eng.cfg.get("yt_recent", [])))
        fill_recent(dls_body, dls, "clapper_board", "#3B8BF5",
                    lambda i: fa_digits(f"{i.get('quality', '')}p" if str(i.get('quality', '')).isdigit() else "صدا"),
                    lambda: win.switchTo(win.yt_page), "باز کن")
    win.refresh_home_side = refresh_side

    lay_main = lay
    lay = main
    # history: a collection with list / grid / icons / text views
    from ui_collection import CollectionView
    lay.addSpacing(6)
    hv = CollectionView(eng.cfg, eng.save, "history", "تاریخچه", "card_index_dividers", search=True,
                        sorts=[("new", "جدیدترین", lambda i: i.get("time", ""), True),
                               ("old", "قدیمی‌ترین", lambda i: i.get("time", ""), False),
                               ("long", "طولانی‌ترین", lambda i: len(i.get("text", "")), True),
                               ("short", "کوتاه‌ترین", lambda i: len(i.get("text", "")), False)],
                        empty_text="هنوز چیزی ننوشتی. کلید میانبر را نگه دار و حرف بزن؛ هر چه بگویی اینجا هم می‌ماند.",
                        caller=eng.call, grid_w=250, default_mode="list")
    export_btn = TransparentToolButton(FIF.SAVE)
    export_btn.setToolTip("ذخیره در فایل")
    clear_btn = TransparentToolButton(FIF.DELETE)
    clear_btn.setToolTip("پاک کردن همه")
    hv.extra.addWidget(export_btn)
    hv.extra.addWidget(clear_btn)
    hv_card = SimpleCardWidget()
    T.shadow(hv_card, 24, 16, 4)
    hvl = QVBoxLayout(hv_card)
    hvl.setContentsMargins(16, 14, 16, 14)
    hvl.addWidget(hv)
    lay.addWidget(hv_card)
    lay.addStretch(1)
    lay_main.addStretch(1)
    if hasattr(hv, "search"):
        win.home_search.textChanged.connect(hv.search.setText)
        hv.search.hide()                   # the top bar's search box drives it
    refresh_side()

    # responsive: the side column folds away when the window is narrow
    from PySide6.QtCore import QObject as _QO, QEvent as _QE

    class _Fit(_QO):
        def eventFilter(self, o, e):
            if e.type() == _QE.Resize:
                sidew.setVisible(o.width() >= 1010)
            return False
    area._fit = _Fit(area)
    area.viewport().installEventFilter(area._fit)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def copy_item(item):
        QGuiApplication.clipboard().setText(item["text"])
        win.toast("کپی شد", "success", 1500)

    def delete_item(item):
        eng.history.remove(item)
        render_history()

    def render_history():
        items = []
        for n, it in enumerate(eng.history.items[:500]):
            items.append({"key": f"h{n}{it['time']}", "text": it["text"],
                          "subtitle": fa_digits(f"{it['time']}  ·  {it['audio']} ثانیه صدا"),
                          "time": it["time"] + f"{10**6 - n:07d}",
                          "actions": [(FIF.COPY, "کپی", lambda it=it: copy_item(it), False),
                                      (FIF.DELETE, "حذف", lambda it=it: delete_item(it), False)],
                          "open": lambda it=it: copy_item(it)})
        hv.set_items(items)
        win.stat_words.set_value(fa_digits(eng.stats.today()))
        if hasattr(win, "refresh_stats"):
            win.refresh_stats()
        if hasattr(win, "refresh_home_side"):
            win.refresh_home_side()

    def add_card(item, top=True):
        render_history()

    def refresh_empty():
        render_history()

    def clear_all():
        if not eng.history.items:
            return
        box = MessageBox("پاک کردن تاریخچه", "همهٔ متن‌های قبلی پاک شوند؟", win)
        box.yesButton.setText("پاک کن")
        box.cancelButton.setText("نه")
        if box.exec():
            eng.history.clear()
            render_history()

    def export_all():
        if not eng.history.items:
            win.toast("تاریخچه خالی است", "warning", 2000)
            return
        default = os.path.join(os.path.expanduser("~"), "Documents", f"SedaNevis-{time.strftime('%Y-%m-%d')}.txt")
        path, _ = QFileDialog.getSaveFileName(win, "ذخیرهٔ تاریخچه", default, "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8-sig") as f:
                for it in reversed(eng.history.items):
                    f.write(f"[{it['time']}]\n{it['text']}\n\n")
            win.toast("ذخیره شد", "success", 2500)

    clear_btn.clicked.connect(clear_all)
    export_btn.clicked.connect(export_all)
    render_history()
    win.add_history_card = add_card
    return area


def build_settings(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("settings", "تنظیمات", "gear")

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
        c = SettingCard(emo(icon) if isinstance(icon, str) else icon, title, content)
        c.iconLabel.setFixedSize(24, 24)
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
    card(g, "keyboard", "کلید میانبر", "روی دکمه بزن و کلید دلخواه را فشار بده (Esc = بی‌خیال)", win.hotkey_btn)

    def set_mode(m):
        cfg["mode"] = m
        eng.save()
        eng.bind_hotkey()
        win.refresh_status()
    card(g, "microphone", "حالت ضبط", "برای متن‌های طولانی حالت دوم راحت‌تر است",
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
    card(g, "studio_microphone", "میکروفون", "اگر چند میکروفون داری، اینجا انتخاب کن", mic_row)
    card(g, "speaker_high_volume", "صدای شروع و پایان", "یک بوق کوتاه موقع شروع و پایان ضبط", switch(None, "play_sounds"))
    lay.addWidget(g)

    # ---- text
    g = SettingCardGroup("متن")
    card(g, "high_voltage", "سرعت یا دقت", "«دقیق» بهترین نتیجه را می‌دهد؛ «سریع» زودتر می‌نویسد",
         combo(QUALITY_TEXT, cfg.get("quality", "accurate"),
               lambda q: (cfg.__setitem__("quality", q), eng.save())))
    card(g, "rocket", "تایپ زنده (مدل تلگرام)",
         "کلمه‌ها روی پیام شناور زنده دیده می‌شوند و هر جمله یکجا نوشته می‌شود",
         combo(LIVE_TEXT, "off" if cfg.get("live_typing", "on") == "off" else "on",
               lambda q: (cfg.__setitem__("live_typing", q), eng.save()), 260))
    card(g, "memo", "فاصله بعد از هر جمله", "جمله‌های پشت سر هم به هم نمی‌چسبند", switch(None, "add_space"))
    card(g, "writing_hand", "علامت‌های فارسی", "تبدیل , ? ; به ، ؟ ؛ و ي/ك عربی به ی/ک فارسی", switch(None, "persian_punct"))
    card(g, "card_index_dividers", "نگه داشتن تاریخچه", "متن‌ها فقط روی همین کامپیوتر ذخیره می‌شوند", switch(None, "keep_history"))
    card(g, "sparkles", "حذف «اِم، اوم» از متن", "صداهای مکث مثل اِم، اوم، ااا و um/uh نوشته نمی‌شوند",
         switch(None, "filler_removal"))
    card(g, "speech_balloon", "فرمان صوتی", "بگو «نقطه»، «ویرگول»، «علامت سوال»، «علامت تعجب»، «دو نقطه» یا «خط بعد»",
         switch(None, "voice_commands"))
    card(g, "bullseye", "ارقام", "عددها با ارقام فارسی نوشته شوند یا انگلیسی",
         combo({"persian": "فارسی (۱۲۳)", "english": "انگلیسی (123)"}, cfg.get("digits", "persian"),
               lambda d: (cfg.__setitem__("digits", d), eng.save())))
    lay.addWidget(g)

    # ---- appearance
    g = SettingCardGroup("ظاهر")

    def set_theme(t):
        cfg["theme"] = t
        eng.save()
        apply_theme(cfg)
        QTimer.singleShot(50, win.sync_theme_btn)
    win.theme_combo = combo(THEME_TEXT, cfg.get("theme", "dark"), set_theme)
    card(g, "artist_palette", "حالت نمایش", "روشن، تیره یا هماهنگ با ویندوز", win.theme_combo)
    def set_accent(a):
        cfg["accent"] = a
        eng.save()
        apply_theme(cfg)
    card(g, "sparkles", "رنگ اصلی", "رنگ دکمه‌ها و جزئیات برنامه",
         combo({k: v[0] for k, v in ACCENTS.items()}, cfg.get("accent", "violet"), set_accent))
    name_edit = LineEdit()
    name_edit.setFixedWidth(240)
    name_edit.setPlaceholderText("مثلاً محمد")
    name_edit.setText(cfg.get("user_name", ""))

    def set_name():
        cfg["user_name"] = name_edit.text().strip()
        eng.save()
        if hasattr(win, "set_home_name"):
            win.set_home_name()
    name_edit.editingFinished.connect(set_name)
    card(g, "writing_hand", "اسم تو", "برای خوش‌آمدگویی بالای داشبورد", name_edit)
    card(g, "speech_balloon", "پیام شناور روی صفحه", "نمایش وضعیت موقع ضبط و نوشتن", switch(None, "show_overlay"))
    card(g, "light_bulb", "جای پیام شناور", "پایین یا بالای صفحه",
         combo({"bottom": "پایین صفحه", "top": "بالای صفحه"}, cfg.get("overlay_pos", "bottom"),
               lambda v: (cfg.__setitem__("overlay_pos", v), eng.save())))
    lay.addWidget(g)

    # ---- system
    g = SettingCardGroup("سیستم")
    auto = SwitchButton()
    auto.setOnText("روشن")
    auto.setOffText("خاموش")
    auto.setChecked(core.autostart_enabled())
    auto.checkedChanged.connect(lambda v: core.set_autostart(bool(v)))
    card(g, "rocket", "اجرا همراه با ویندوز", "بی‌صدا کنار ساعت اجرا می‌شود", auto)
    sendto_sw = SwitchButton()
    sendto_sw.setOnText("روشن")
    sendto_sw.setOffText("خاموش")
    sendto_sw.setChecked(bool(cfg.get("sendto")) and os.path.exists(core.sendto_path()))

    def set_sendto(v):
        ok = core.set_sendto(bool(v))
        cfg["sendto"] = bool(v) and ok
        eng.save()
        if v and not ok:
            sendto_sw.setChecked(False)
            win.toast("اضافه نشد (log.txt)", "error", 3000)
        elif v:
            win.toast("روی فایل‌ها راست‌کلیک کن ← Send to ← تایپینو - تبدیل فایل", "success", 4500)
    sendto_sw.checkedChanged.connect(set_sendto)
    card(g, "package", "تبدیل فایل از منوی راست‌کلیک", "در ویندوز: راست‌کلیک روی فایل‌ها ← Send to ← تایپینو", sendto_sw)
    card(g, "laptop", "بستن پنجره = رفتن کنار ساعت", "با بستن داشبورد، تایپینو همچنان کار می‌کند",
         switch(None, "close_to_tray"))
    folder = PushButton(FIF.FOLDER, "باز کردن")
    folder.clicked.connect(lambda: os.startfile(core.data_dir()) if hasattr(os, "startfile") else None)
    card(g, "package", "پوشهٔ تنظیمات و گزارش خطا", core.data_dir(), folder)
    lay.addWidget(g)
    lay.addStretch(1)
    return area


class ModelCard(CardWidget):
    def __init__(self, win, name):
        super().__init__()
        self.win, self.name = win, name
        self.dl = None
        info = core.ALL_MODELS[name]
        self.is_mt = name in core.MT_MODELS
        self.setMinimumHeight(170)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(Emoji({"tg-fa": "rocket", "tg-en-fa": "speech_balloon", "large-v3-turbo": "high_voltage",
                             "nllb-600m": "globe_with_meridians", "nllb-1.3b": "brain"}.get(name, "brain"), 38))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(StrongBodyLabel(info["title"] if self.is_mt else "مدل " + info["title"]))
        self.status = CaptionLabel("")
        col.addWidget(self.status)
        top.addLayout(col, 1)
        self.del_btn = TransparentToolButton(FIF.DELETE)
        self.del_btn.setToolTip("حذف مدل")
        top.addWidget(self.del_btn, 0, Qt.AlignTop)
        lay.addLayout(top)
        sub = CaptionLabel(info["subtitle"])
        sub.setWordWrap(True)
        sub.setTextColor(QColor(110, 110, 110), QColor(170, 170, 170))
        lay.addWidget(sub)
        lay.addStretch(1)
        self.bar = ProgressBar()
        self.bar.setRange(0, 1000)
        self.bar_text = CaptionLabel("")
        self.bar_text.setWordWrap(True)
        lay.addWidget(self.bar)
        lay.addWidget(self.bar_text)
        btns = QHBoxLayout()
        self.use_btn = PrimaryPushButton("استفاده")
        self.dl_btn = PrimaryPushButton(FIF.DOWNLOAD, "دانلود و نصب")
        self.cancel_btn = PushButton(FIF.PAUSE, "توقف")
        for b in (self.use_btn, self.dl_btn, self.cancel_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        self.use_btn.clicked.connect(self.use)
        self.dl_btn.clicked.connect(self.start_download)
        self.cancel_btn.clicked.connect(self.stop_download)
        self.del_btn.clicked.connect(self.delete)
        self.refresh()

    def use(self):
        if self.is_mt:
            self.win.engine.cfg["mt_model"] = self.name
            self.win.engine.save()
            self.win.engine.load_mt(self.name)
        else:
            self.win.engine.load_model(self.name)

    def refresh(self):
        eng = self.win.engine
        installed = bool(core.model_path(self.name))
        if self.is_mt:
            active = installed and (eng.mt.name == self.name if eng.mt.name else
                                    eng.cfg.get("mt_model") == self.name or
                                    core.installed_mt_models()[:1] == [self.name])
        else:
            active = eng.tr.name == self.name and eng.state not in ("error",)
        downloading = self.dl is not None
        partial = os.path.isdir(os.path.join(core.user_models_dir(), "." + self.name + ".partial"))
        size = core.ALL_MODELS[self.name]["size"]
        if active:
            self.status.setText("✓ در حال استفاده")
        elif installed:
            self.status.setText("نصب شده")
        elif downloading:
            self.status.setText(f"در حال دانلود — {size}")
        else:
            self.status.setText(f"نصب نشده — {size}" + (" (دانلود نیمه‌کاره، ادامه می‌دهد)" if partial else ""))
        self.use_btn.setVisible(installed and not active)
        self.use_btn.setEnabled(eng.mt_state != "loading" if self.is_mt else
                                eng.state in ("ready", "error", "nomodel"))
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
                    self.win.toast(f"{core.ALL_MODELS[self.name]['title']} نصب شد", "success", 4000)
                    if core.is_tinyasr(self.name) and not core.is_tinyasr(eng.tr.name):
                        eng.load_model(self.name)
                    if self.is_mt and (eng.mt.name is None or len(core.installed_mt_models()) == 1):
                        eng.cfg["mt_model"] = self.name
                        eng.save()
                        eng.load_mt(self.name)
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
        box = MessageBox("حذف مدل", f"{core.ALL_MODELS[self.name]['title']} از کامپیوتر پاک شود؟", self.win)
        box.yesButton.setText("حذف")
        box.cancelButton.setText("نه")
        if box.exec():
            core.delete_model(self.name)
            self.win.refresh_models()


def build_models(win):
    area, lay = page_shell("models", "مدل‌ها", "robot")
    note = BodyLabel("همهٔ مدل‌ها روی خود کامپیوتر اجرا می‌شوند و صدایت جایی فرستاده نمی‌شود. "
                     "دانلود قابل توقف است و دفعهٔ بعد از همان‌جا ادامه پیدا می‌کند.")
    note.setWordWrap(True)
    lay.addWidget(note)
    win.model_cards = []
    for title, names in (("گفتار به متن", core.MODELS), ("مترجم انگلیسی و فارسی", core.MT_MODELS)):
        lay.addSpacing(6)
        lay.addWidget(StrongBodyLabel(title))
        box = QWidget()
        box.setLayoutDirection(Qt.RightToLeft)
        from ui_collection import GridFlow
        fl = GridFlow(box, 300, 12, stretch=True)
        fl.setContentsMargins(0, 0, 0, 0)
        for n in names:
            c = ModelCard(win, n)
            win.model_cards.append(c)
            fl.addWidget(c)
        lay.addWidget(box)
    tg_note = CaptionLabel("مدل‌های تلگرام: TinyASR ساخت Telegram (متن‌باز، مجوز GPL-3). "
                           "مدل‌های Turbo و Large-v3: OpenAI Whisper (MIT).")
    tg_note.setWordWrap(True)
    lay.addWidget(tg_note)
    mt_note = CaptionLabel("مدل‌های ترجمه: Meta NLLB-200 (مجوز CC-BY-NC، فقط استفادهٔ غیرتجاری). "
                           "بعد از دانلود، ترجمه بدون اینترنت انجام می‌شود.")
    mt_note.setWordWrap(True)
    lay.addWidget(mt_note)
    lay.addStretch(1)
    return area


LANG_NAME = {"fa": "فارسی", "en": "انگلیسی"}
DIR_TEXT = {"auto": "تشخیص خودکار", "en-fa": "انگلیسی ← فارسی", "fa-en": "فارسی ← انگلیسی"}


def build_translate(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("translate", "مترجم", "globe_with_meridians")
    page = area

    # --- no model banner
    banner = CardWidget()
    bl = QHBoxLayout(banner)
    bl.setContentsMargins(18, 14, 18, 14)
    bl.addWidget(Emoji("light_bulb", 36))
    bl.addSpacing(6)
    banner_text = BodyLabel("برای ترجمهٔ آفلاین، یک بار مدل ترجمه را از بخش «مدل‌ها» دانلود کن.")
    banner_text.setWordWrap(True)
    bl.addWidget(banner_text, 1)
    go = PrimaryPushButton(FIF.DOWNLOAD, "رفتن به مدل‌ها")
    go.clicked.connect(lambda: win.switchTo(win.models))
    bl.addWidget(go)
    lay.addWidget(banner)

    # --- toolbar
    bar = QHBoxLayout()
    bar.setSpacing(8)
    direction = ComboBox()
    for k, v in DIR_TEXT.items():
        direction.addItem(v, userData=k)
    direction.setCurrentIndex(list(DIR_TEXT).index(cfg.get("mt_direction", "auto")))
    swap = ToolButton(FIF.SYNC)
    swap.setToolTip("جابه‌جا کردن متن و جهت ترجمه")
    live = SwitchButton()
    live.setOnText("ترجمهٔ زنده")
    live.setOffText("ترجمهٔ زنده")
    live.setChecked(cfg.get("mt_live", True))
    status = CaptionLabel("")
    bar.addWidget(direction)
    bar.addWidget(swap)
    bar.addSpacing(12)
    bar.addWidget(live)
    bar.addStretch(1)
    bar.addWidget(status)
    lay.addLayout(bar)

    # --- two panes
    panes = QHBoxLayout()
    panes.setSpacing(12)

    def pane(title_text):
        card = SimpleCardWidget()
        card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        t = StrongBodyLabel(title_text)
        head.addWidget(t)
        head.addStretch(1)
        v.addLayout(head)
        ed = PlainTextEdit()
        ed.setMinimumHeight(260)
        f = ed.font()
        f.setPointSize(12)
        ed.setFont(f)
        v.addWidget(ed, 1)
        foot = QHBoxLayout()
        v.addLayout(foot)
        return card, t, ed, head, foot

    src_card, src_title, src, src_head, src_foot = pane("متن")
    dst_card, dst_title, dst, dst_head, dst_foot = pane("ترجمه")
    src.setPlaceholderText("متن فارسی یا انگلیسی را اینجا بنویس یا بچسبان...\n"
                           "Type or paste English or Persian text here...")
    dst.setReadOnly(True)
    dst.setPlaceholderText("ترجمه اینجا نشان داده می‌شود")
    panes.addWidget(src_card, 1)
    panes.addWidget(dst_card, 1)
    lay.addLayout(panes, 1)

    mic = PushButton(emo("studio_microphone"), "بگو و ترجمه کن")
    clear = TransparentPushButton(FIF.DELETE, "پاک کردن")
    paste = TransparentPushButton(FIF.PASTE, "چسباندن")
    count = CaptionLabel("")
    src_foot.addWidget(mic)
    src_foot.addWidget(paste)
    src_foot.addWidget(clear)
    src_foot.addStretch(1)
    src_foot.addWidget(count)
    go_btn = PrimaryPushButton(emo("sparkles"), "ترجمه کن")
    go_btn.setToolTip("Ctrl+Enter")
    copy = PushButton(FIF.COPY, "کپی ترجمه")
    dst_foot.addWidget(go_btn)
    dst_foot.addWidget(copy)
    dst_foot.addStretch(1)

    tip = CaptionLabel("ترجمه کاملاً روی همین کامپیوتر انجام می‌شود و به اینترنت نیازی ندارد. "
                       "جمله‌های کامل و درست‌نوشته، ترجمهٔ بهتری می‌گیرند.")
    tip.setWordWrap(True)
    lay.addWidget(tip)

    st = {"busy": False, "again": False, "last": None, "rec": False}
    timer = QTimer(page)
    timer.setSingleShot(True)
    timer.setInterval(900)

    def langs(text):
        d = direction.currentData()
        if d == "en-fa":
            return "en", "fa"
        if d == "fa-en":
            return "fa", "en"
        s_ = core.detect_lang(text) if text.strip() else "en"
        return s_, ("en" if s_ == "fa" else "fa")

    def set_dir(widget, lang):
        widget.setLayoutDirection(Qt.RightToLeft if lang == "fa" else Qt.LeftToRight)
        opt = widget.document().defaultTextOption()
        opt.setTextDirection(Qt.RightToLeft if lang == "fa" else Qt.LeftToRight)
        opt.setAlignment(Qt.AlignRight if lang == "fa" else Qt.AlignLeft)
        widget.document().setDefaultTextOption(opt)

    def refresh_titles():
        a, b = langs(src.toPlainText())
        auto_ = direction.currentData() == "auto"
        empty = not src.toPlainText().strip()
        src_title.setText("متن (تشخیص خودکار زبان)" if auto_ and empty else
                          "متن " + LANG_NAME[a] + (" (خودکار)" if auto_ else ""))
        dst_title.setText("ترجمه" if auto_ and empty else "ترجمهٔ " + LANG_NAME[b])
        set_dir(src, a)
        set_dir(dst, b)
        n = len(src.toPlainText().split())
        count.setText(fa_digits(f"{n} کلمه") if n else "")

    def refresh_state(*_):
        has = bool(core.installed_mt_models())
        banner.setVisible(not has)
        ms = eng.mt_state
        name = core.MT_MODELS.get(eng.mt.name or cfg.get("mt_model"), {}).get("title", "")
        if not has:
            status.setText("مدل ترجمه نصب نیست")
        elif ms == "loading":
            status.setText("در حال آماده کردن مترجم...")
        elif ms == "error":
            status.setText("مترجم بارگذاری نشد (log.txt)")
        elif st["busy"]:
            status.setText("در حال ترجمه...")
        else:
            status.setText(f"✓ {name}" if ms == "ready" else name)
        go_btn.setEnabled(has and ms != "loading" and not st["busy"])
        mic.setText("تمام شد، ترجمه کن" if st["rec"] else "بگو و ترجمه کن")
        win.refresh_models()

    def run_translate():
        text = src.toPlainText().strip()
        if not text:
            dst.setPlainText("")
            return
        if not core.installed_mt_models():
            win.toast("اول از بخش «مدل‌ها» یک مدل ترجمه دانلود کن", "warning", 3500)
            return
        if eng.mt_state != "ready":
            eng.load_mt(done=run_translate)
            return
        a, b = langs(text)
        if st["busy"]:
            st["again"] = True
            return
        if st["last"] == (text, a, b):
            return
        st["busy"] = True
        refresh_state()

        def done(out):
            st["busy"] = False
            if out is None:
                win.toast("ترجمه انجام نشد (جزئیات در log.txt)", "error", 4000)
            else:
                st["last"] = (text, a, b)
                dst.setPlainText(out)
            refresh_state()
            if st["again"]:
                st["again"] = False
                run_translate()

        eng.translate(text, a, b, done)

    def on_text():
        refresh_titles()
        st["last"] = None if st["last"] and st["last"][0] != src.toPlainText().strip() else st["last"]
        if live.isChecked() and eng.mt_state == "ready" and len(src.toPlainText()) < 3000:
            timer.start()
        if not src.toPlainText().strip():
            dst.setPlainText("")

    def on_dir(_i=None):
        cfg["mt_direction"] = direction.currentData()
        eng.save()
        st["last"] = None
        refresh_titles()
        if src.toPlainText().strip():
            run_translate()

    def do_swap():
        a, b = langs(src.toPlainText())
        out = dst.toPlainText()
        if direction.currentData() != "auto":
            direction.setCurrentIndex(list(DIR_TEXT).index(f"{b}-{a}"))
        if out:
            src.setPlainText(out)

    def do_copy():
        if dst.toPlainText():
            QApplication.clipboard().setText(dst.toPlainText())
            win.toast("ترجمه کپی شد", "success", 1500)

    def do_paste():
        t = QApplication.clipboard().text()
        if t:
            src.setPlainText(t)
            run_translate()

    def do_mic():
        if st["rec"]:
            st["rec"] = False
            d = direction.currentData()
            lang = {"en-fa": "en", "fa-en": "fa"}.get(d)
            eng.stop_voice(lang)
            status.setText("در حال نوشتن گفتار...")
            refresh_state()
            return

        def got(text):
            st["rec"] = False
            refresh_state()
            if not text:
                win.toast("چیزی نشنیدم", "warning", 1800)
                return
            cur = src.toPlainText().strip()
            src.setPlainText((cur + " " + text).strip() if cur else text)
            run_translate()

        if eng.start_voice(got):
            st["rec"] = True
            if not core.installed_mt_models():
                pass
            elif eng.mt_state != "ready":
                eng.load_mt()
            refresh_state()

    timer.timeout.connect(run_translate)
    src.textChanged.connect(on_text)
    direction.currentIndexChanged.connect(on_dir)
    swap.clicked.connect(do_swap)
    copy.clicked.connect(do_copy)
    paste.clicked.connect(do_paste)
    clear.clicked.connect(lambda: src.setPlainText(""))
    go_btn.clicked.connect(lambda: (st.update(last=None), run_translate()))
    mic.clicked.connect(do_mic)
    live.checkedChanged.connect(lambda v: (cfg.update(mt_live=bool(v)), eng.save()))
    eng.mtChanged.connect(refresh_state)

    from PySide6.QtGui import QShortcut, QKeySequence
    for seq in ("Ctrl+Return", "Ctrl+Enter"):
        QShortcut(QKeySequence(seq), src, activated=lambda: (st.update(last=None), run_translate()))

    page.refresh_state = refresh_state
    page.src, page.dst = src, dst
    page.run_translate = run_translate
    refresh_titles()
    refresh_state()
    return area


def build_about(win):
    area, lay = page_shell("about", "درباره", "information")
    card = CardWidget()
    cl = QHBoxLayout(card)
    cl.setContentsMargins(20, 20, 20, 20)
    logo = QLabel()
    logo.setPixmap(QIcon(core.resource("icon.ico")).pixmap(64, 64))
    cl.addWidget(logo)
    cl.addSpacing(12)
    col = QVBoxLayout()
    col.setSpacing(4)
    col.addWidget(SubtitleLabel("تایپینو"))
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
                           "رابط کاربری: Qt و QFluentWidgets (GPLv3) — ایموجی‌ها: Microsoft Fluent Emoji (MIT)")
    credits.setWordWrap(True)
    lay.addWidget(credits)
    lay.addStretch(1)
    return area


class BarChart(QWidget):
    def __init__(self):
        super().__init__()
        self.data = []
        self.setMinimumHeight(190)

    def set_data(self, data):
        self.data = data
        self.update()

    def paintEvent(self, _e):
        from qfluentwidgets import themeColor
        DAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه"]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.data:
            return
        dark = isDarkTheme()
        txt = QColor(220, 220, 220) if dark else QColor(60, 60, 60)
        grid = QColor(255, 255, 255, 18) if dark else QColor(0, 0, 0, 14)
        w, h = self.width(), self.height()
        top, bottom = 22, 30
        mx = max(1, max(v for _d, v in self.data))
        n = len(self.data)
        slot = w / n
        bw = min(46, slot * 0.55)
        p.setPen(QPen(grid, 1))
        for i in range(4):
            y = top + (h - top - bottom) * i / 3
            p.drawLine(0, int(y), w, int(y))
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        acc = themeColor()
        for i, (d, v) in enumerate(reversed(self.data)):   # right-to-left: today on the right
            idx = n - 1 - i
            x = w - (i + 1) * slot + (slot - bw) / 2
            bh = (h - top - bottom) * v / mx
            c = QColor(acc)
            if idx != n - 1:
                c.setAlpha(150)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, h - bottom - max(bh, 3), bw, max(bh, 3)), 6, 6)
            p.setPen(txt)
            label = "امروز" if idx == n - 1 else DAYS[d.weekday()]
            p.drawText(QRectF(x - 20, h - bottom + 6, bw + 40, 20), Qt.AlignHCenter, label)
            if v:
                p.drawText(QRectF(x - 20, h - bottom - bh - 20, bw + 40, 18), Qt.AlignHCenter, fa_digits(v))


def build_stats(win):
    eng = win.engine
    area, lay = page_shell("stats", "آمار", "bar_chart")
    row1 = QHBoxLayout()
    row1.setSpacing(12)
    c_total = StatCard("trophy", "همهٔ کلمات", "۰")
    c_saved = StatCard("stopwatch", "زمان صرفه‌جویی‌شده", "۰")
    row2 = QHBoxLayout()
    row2.setSpacing(12)
    c_streak = StatCard("fire", "روزهای پیاپی", "۰")
    c_count = StatCard("microphone", "دفعات ضبط", "۰")
    row1.addWidget(c_total)
    row1.addWidget(c_saved)
    row2.addWidget(c_streak)
    row2.addWidget(c_count)
    lay.addLayout(row1)
    lay.addLayout(row2)
    chart_card = CardWidget()
    cl = QVBoxLayout(chart_card)
    cl.setContentsMargins(20, 16, 20, 16)
    head = QHBoxLayout()
    head.addWidget(Emoji("calendar", 26))
    head.addWidget(SubtitleLabel("هفت روز گذشته"))
    head.addStretch(1)
    cl.addLayout(head)
    chart = BarChart()
    cl.addWidget(chart)
    lay.addWidget(chart_card)
    tip = CaptionLabel(f"زمان صرفه‌جویی‌شده با فرض تایپ {fa_digits(core.TYPING_WPM)} کلمه در دقیقه حساب می‌شود.")
    tip.setWordWrap(True)
    lay.addWidget(tip)
    lay.addStretch(1)

    def refresh():
        st = eng.stats
        c_total.set_value(fa_digits(f"{st.total('words'):,}".replace(",", "٬")))
        m = st.saved_minutes()
        c_saved.set_value(fa_digits(f"{int(m // 60)} ساعت و {int(m % 60)} دقیقه" if m >= 60 else f"{int(m)} دقیقه"))
        c_streak.set_value(fa_digits(f"{st.streak()} روز"))
        c_count.set_value(fa_digits(st.total("count")))
        chart.set_data(st.last7())
    win.refresh_stats = refresh
    refresh()
    return area


def build_dictionary(win):
    eng = win.engine
    cfg = eng.cfg
    area, lay = page_shell("dictionary", "واژه‌نامه", "books")
    note = BodyLabel("اسم‌ها و کلمه‌هایی را که درست نوشته نمی‌شوند اینجا اضافه کن. ستون دوم به مدل هم معرفی می‌شود تا "
                     "از اول درست بشنود؛ اگر باز اشتباه نوشت، اشتباهش را در ستون اول بنویس تا خودکار درست شود.")
    note.setWordWrap(True)
    lay.addWidget(note)
    form = CardWidget()
    fl = QHBoxLayout(form)
    fl.setContentsMargins(16, 14, 16, 14)
    to_ed = LineEdit()
    to_ed.setPlaceholderText("درستش (مثلاً: محمد قاسمی)")
    from_ed = LineEdit()
    from_ed.setPlaceholderText("اشتباهی که می‌نویسد (اختیاری)")
    add_btn = PrimaryPushButton(FIF.ADD if hasattr(FIF, "ADD") else FIF.ACCEPT, "افزودن")
    fl.addWidget(to_ed, 1)
    fl.addWidget(from_ed, 1)
    fl.addWidget(add_btn)
    lay.addWidget(form)
    box = QVBoxLayout()
    box.setSpacing(6)
    lay.addLayout(box)
    empty = CaptionLabel("هنوز کلمه‌ای اضافه نکردی.")
    lay.addWidget(empty)
    import ui_tools
    ui_tools.add_snippets(win, lay)
    lay.addStretch(1)

    def render():
        while box.count():
            w = box.takeAt(0).widget()
            if w:
                w.deleteLater()
        for e in cfg.get("dictionary", []):
            c = SimpleCardWidget()
            h = QHBoxLayout(c)
            h.setContentsMargins(16, 10, 10, 10)
            h.addWidget(Emoji("check_mark_button", 20))
            h.addSpacing(6)
            h.addWidget(StrongBodyLabel(e["to"]))
            if e.get("from"):
                cap = CaptionLabel(f"به جای «{e['from']}»")
                h.addSpacing(10)
                h.addWidget(cap)
            h.addStretch(1)
            b = TransparentToolButton(FIF.DELETE)
            b.clicked.connect(lambda _=False, e=e: remove(e))
            h.addWidget(b)
            box.addWidget(c)
        empty.setVisible(not cfg.get("dictionary"))

    def add():
        to, fr = to_ed.text().strip(), from_ed.text().strip()
        if not to:
            to_ed.setFocus()
            return
        cfg.setdefault("dictionary", []).append({"from": fr, "to": to})
        eng.save()
        to_ed.clear()
        from_ed.clear()
        render()
        win.toast("اضافه شد", "success", 1500)

    def remove(e):
        if e in cfg.get("dictionary", []):
            cfg["dictionary"].remove(e)
            eng.save()
        render()

    add_btn.clicked.connect(add)
    to_ed.returnPressed.connect(add)
    from_ed.returnPressed.connect(add)
    render()
    return area


class WhatsNewDialog(MessageBoxBase):
    def __init__(self, parent, version):
        super().__init__(parent)
        self.widget.setLayoutDirection(Qt.RightToLeft)
        head = QHBoxLayout()
        head.addWidget(Emoji("party_popper", 44))
        head.addSpacing(8)
        head.addWidget(TitleLabel("چه چیزی تازه است؟"))
        head.addStretch(1)
        self.viewLayout.addLayout(head)
        self.viewLayout.addWidget(CaptionLabel(fa_digits(f"تایپینو نسخهٔ {version}")))
        self.viewLayout.addSpacing(6)
        for line in core.CHANGELOG.get(version, ["بهبودهای کوچک و رفع اشکال"]):
            row = QHBoxLayout()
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
    area, lay = page_shell("update", "به‌روزرسانی", "counterclockwise_arrows_button")
    card = CardWidget()
    cl = QVBoxLayout(card)
    cl.setContentsMargins(20, 18, 20, 18)
    cl.setSpacing(8)
    top = QHBoxLayout()
    top.addWidget(Emoji("package", 44))
    top.addSpacing(8)
    col = QVBoxLayout()
    col.setSpacing(2)
    win.upd_title = SubtitleLabel("تایپینو به‌روز است")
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
    c = SettingCard(emo("calendar"), "بررسی خودکار", "هر بار که تایپینو اجرا می‌شود، بی‌صدا نسخهٔ جدید را چک می‌کند")
    c.hBoxLayout.setContentsMargins(16, 0, 16, 0)
    c.iconLabel.setFixedSize(24, 24)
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
            win.upd_title.setText("تایپینو به‌روز است")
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
                    win.upd_bar_text.setText("تایپینو چند ثانیه بسته می‌شود و با نسخهٔ جدید دوباره باز می‌شود.")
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
    t = cfg.get("theme", "dark")
    setTheme({"light": Theme.LIGHT, "dark": Theme.DARK}.get(t, Theme.AUTO), lazy=True)
    color = ACCENTS.get(cfg.get("accent", "violet"), ACCENTS["violet"])[1]
    if color is None:
        try:
            if sys.platform == "win32":
                from qframelesswindow.utils import getSystemAccentColor
                c = getSystemAccentColor()
                if c.isValid():
                    setThemeColor(c)
                    return
        except Exception:
            pass
        color = "#0067C0"
    setThemeColor(color)


# ================================================================ main window
class MainWindow(FluentWindow):
    def __init__(self, engine, tray_mode=False):
        super().__init__()
        self.engine = engine
        self.setWindowTitle("تایپینو")
        self.setWindowIcon(QIcon(core.resource("icon.ico")))
        self.resize(1000, 720)
        self.setMinimumWidth(820)

        self.home = build_home(self)
        self.stats_page = build_stats(self)
        self.dict_page = build_dictionary(self)
        self.settings = build_settings(self)
        self.models = build_models(self)
        self.translate_page = build_translate(self)
        self.about = build_about(self)
        self.update_page = build_update(self)
        import ui_yt
        self.yt_page = ui_yt.build_downloader(self)
        import ui_song
        self.song_page = ui_song.build_songfinder(self)
        import ui_tools
        self.convert_page = ui_tools.build_converter(self)
        self.assist_page = ui_tools.build_assistant(self)
        self.addSubInterface(self.home, emo("house"), "خانه")
        self.addSubInterface(self.translate_page, emo("globe_with_meridians"), "مترجم")
        self.addSubInterface(self.yt_page, emo("clapper_board"), "دانلودر یوتیوب")
        self.addSubInterface(self.song_page, emo("headphone"), "آهنگ‌یاب")
        self.addSubInterface(self.convert_page, emo("package"), "مبدل فایل")
        self.addSubInterface(self.assist_page, emo("speech_balloon"), "دستیار صوتی")
        self.addSubInterface(self.stats_page, emo("bar_chart"), "آمار")
        self.addSubInterface(self.dict_page, emo("books"), "واژه‌نامه")
        self.addSubInterface(self.models, emo("robot"), "مدل‌ها")
        self.addSubInterface(self.update_page, emo("counterclockwise_arrows_button"), "به‌روزرسانی",
                             NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.settings, emo("gear"), "تنظیمات", NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.about, emo("information"), "درباره", NavigationItemPosition.BOTTOM)
        # dashboard look: our own white rounded side panel on the right instead of the Fluent navigation
        import ui_theme
        from qfluentwidgets import setCustomStyleSheet
        self.hBoxLayout.setDirection(QBoxLayout.RightToLeft)
        self.navigationInterface.hide()
        self.sidebar = ui_theme.Sidebar(core.VERSION)
        for page, e_, t_, bottom in ((self.home, "house", "داشبورد", False),
                                     (self.translate_page, "globe_with_meridians", "مترجم", False),
                                     (self.yt_page, "clapper_board", "دانلودر یوتیوب", False),
                                     (self.song_page, "headphone", "آهنگ‌یاب", False),
                                     (self.convert_page, "package", "مبدل فایل", False),
                                     (self.assist_page, "speech_balloon", "دستیار صوتی", False),
                                     (self.stats_page, "bar_chart", "آمار", False),
                                     (self.dict_page, "books", "واژه‌نامه", False),
                                     (self.models, "robot", "مدل‌ها", False),
                                     (self.settings, "gear", "تنظیمات", True),
                                     (self.about, "information", "درباره", True)):
            self.sidebar.add(page, e_, t_, bottom)
        self.sidebar.pageClicked.connect(self.switchTo)
        self.sidebar.card_btn.clicked.connect(lambda: self.switchTo(self.update_page))
        side_wrap = QWidget()
        swl = QVBoxLayout(side_wrap)
        swl.setContentsMargins(0, 44, 16, 16)
        swl.addWidget(self.sidebar)
        self.hBoxLayout.insertWidget(0, side_wrap)
        self.titleBar.raise_()             # keep minimise / maximise / close above the side panel
        self.stackedWidget.currentChanged.connect(lambda _i: self._on_page())
        setCustomStyleSheet(self.stackedWidget, "StackedWidget{border:none;background:transparent}",
                            "StackedWidget{border:none;background:transparent}")
        try:
            self.setMicaEffectEnabled(False)
        except Exception:
            pass
        self.setCustomBackgroundColor(ui_theme.BG_LIGHT, ui_theme.BG_DARK)
        self.resize(1320, 840)
        self.setMinimumWidth(900)
        self.sidebar.set_current(self.home)

        self.stackedWidget.currentChanged.connect(
            lambda _i: self.engine.load_mt() if self.stackedWidget.currentWidget() is self.translate_page
            and core.installed_mt_models() and self.engine.mt_state in ("none", "error") else None)
        self.overlay = Overlay(engine)
        engine.stateChanged.connect(self.on_state)
        engine.notify.connect(self.on_notify)
        engine.transcribed.connect(self.on_transcribed)
        engine.modelChanged.connect(lambda _n: self.refresh_status())
        engine.hotkeyChanged.connect(lambda _n: self.refresh_status())
        engine.ytTriggered.connect(lambda: self.yt.from_clipboard())
        engine.liveText.connect(self.overlay.show_live)
        engine.commandHeard.connect(self.run_command)
        self.timers = []

        self.tray = Tray(self)
        self.tray.show()

        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)
        self.refresh_status()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "titleBar"):
            self.titleBar.raise_()

    def showEvent(self, e):
        super().showEvent(e)
        self.titleBar.raise_()

    def run_command(self, text):
        import assistant
        if hasattr(self, "assist_test_btn"):
            self.assist_test_btn.setText("امتحان با صدا")
        r = assistant.parse(text)
        if r.action == "timer":
            secs, label = r.data["secs"], r.data.get("label", "")
            t = QTimer(self)
            t.setSingleShot(True)

            def ring(t=t, label=label, secs=secs):
                msg = "⏰ وقت تمام شد" + (f": {label}" if label else f" ({assistant._dur(secs)})")
                for i in range(3):
                    QTimer.singleShot(i * 700, lambda: core.beep("start"))
                self.overlay.show_msg(msg, "#7C6CF2", 9000)
                self.tray.showMessage("تایمر تایپینو", msg, QSystemTrayIcon.Information, 9000)
                if t in self.timers:
                    self.timers.remove(t)
            t.timeout.connect(ring)
            t.start(int(secs * 1000))
            self.timers.append(t)
        elif r.ok and r.action not in ("say", None):
            assistant.execute(r)
        color = "#2EA043" if r.ok else "#E8912D"
        self.overlay.show_msg(r.text, color, 4500 if r.action == "say" else 2600)
        if self.isActiveWindow():
            self.toast(r.text, "success" if r.ok else "warning", 3000)
        if text.strip():
            log_ = self.engine.cfg.setdefault("assistant_log", [])
            log_.append({"said": text.strip(), "result": r.text, "ok": r.ok, "time": time.strftime("%Y-%m-%d %H:%M")})
            self.engine.cfg["assistant_log"] = log_[-30:]
            self.engine.save()
            if hasattr(self, "render_assistant"):
                self.render_assistant()

    def open_files_for_convert(self, paths):
        paths = [p for p in paths if p and os.path.exists(p)]
        if not paths:
            return
        self.show_window()
        self.switchTo(self.convert_page)
        self.convert_add_files(paths)

    def _on_page(self):
        page = self.stackedWidget.currentWidget()
        self.sidebar.set_current(page)
        if page is self.home and hasattr(self, "refresh_home_side"):
            self.refresh_home_side()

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
        self.dot.set(STATE_TEXT.get(s, s), STATE_COLOR.get(s, "#8A8A8A"))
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
        self.sidebar.set_update(bool(getattr(self, "pending_update_tab", False)))
        self.test_btn.setEnabled(s in ("ready", "recording"))
        name = eng.tr.name
        self.stat_model.set_value(core.MODELS.get(name, {}).get("title", name or "—"))
        self.stat_key.set_value(k)
        self.refresh_models()
        self.tray.refresh()

    # ---------- engine events
    def on_state(self, s):
        self.refresh_status()
        if s == "recording" and self.engine.command_mode:
            self.overlay.show_msg("دستیار گوش می‌دهد... دستور را بگو", "#7C6CF2")
        elif s == "recording":
            self.overlay.show_msg("در حال گوش دادن...", STATE_COLOR["recording"])
        elif s == "busy":
            self.overlay.show_msg("در حال نوشتن...", STATE_COLOR["busy"])
        elif s == "loading":
            self.overlay.show_msg("تایپینو در حال آماده شدن...", STATE_COLOR["loading"])
        elif s == "ready" and self.overlay.isVisible() and not self.overlay.hide_timer.isActive():
            self.overlay.hide()

    def on_notify(self, text, kind, ms):
        color = {"success": "#2EA043", "warning": "#E8912D", "error": "#D13438"}.get(kind, "#3B6FD6")
        self.overlay.show_msg(text, color, ms)
        if self.isActiveWindow():
            self.toast(text, kind, ms)

    def on_transcribed(self, item, pasted):
        self.overlay.hide()
        self.refresh_stats()
        self.stat_words.set_value(fa_digits(self.engine.stats.today()))
        if self.engine.cfg.get("keep_history", True):
            self.add_history_card(item)
        if not pasted:
            self.toast(item["text"], "success", 6000)

    def badge_update(self):
        self.tray.showMessage("نسخهٔ جدید تایپینو آماده است",
                              "داشبورد ← به‌روزرسانی ← دانلود و نصب", QSystemTrayIcon.Information, 6000)
        if self.isVisible():
            InfoBar.info("", "نسخهٔ جدید تایپینو آماده است؛ از بخش «به‌روزرسانی» نصبش کن.",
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
                self.tray.showMessage("تایپینو هنوز روشن است",
                                      "کنار ساعت ویندوز منتظر کلید میانبر است. برای خروج، روی آیکون راست‌کلیک کن.",
                                      QSystemTrayIcon.Information, 5000)
            return
        self.quit_app()

    def quit_app(self):
        self._quitting = True
        self.engine.unbind()
        for j in getattr(getattr(self, "yt", None), "jobs", []):
            if j.get("dl") and j["state"] == "running":
                j["dl"].cancel()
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
        txt = f"تایپینو — {STATE_TEXT.get(s, s)}"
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

    convert_files = []
    if "--convert" in sys.argv:
        convert_files = sys.argv[sys.argv.index("--convert") + 1:]
    if not ui_selftest:
        sock = QLocalSocket()
        sock.connectToServer(IPC_NAME)
        if sock.waitForConnected(300):
            sock.write(("convert\n" + "\n".join(convert_files)).encode("utf-8") if convert_files else b"show")
            sock.waitForBytesWritten(300)
            return 0
        QLocalServer.removeServer(IPC_NAME)

    load_fonts(app)
    import ui_theme
    ui_theme.patch_cards()
    cfg = core.load_config()
    apply_theme(cfg)
    engine = Engine(cfg, core.History(), core.Stats())
    win = MainWindow(engine, tray_mode)

    if ui_selftest:
        win.show()
        def snap():
            win.song_show_hits([
                {"title": "سردی دستامو نبین این من تب دارو نبین شایان یو", "page": "https://music-fa.com", "cover": "",
                 "source": "موزیکفا", "kind": "musicfa", "verify": 1.0, "offset": 47.0, "speed": 1.0},
                {"title": "Shayan Yo - Tab Dar | Visualizer", "page": "https://www.youtube.com", "cover": "",
                 "source": "یوتیوب", "kind": "youtube", "verify": 0.12}],
                "قرار ما که این نبود چقدر دلار رفیق شدی دستامو نبین این من تب دار و نبین",
                "پیدا شد ✓ صدای این آهنگ با فایل تو یکی است:")
            eng = win.engine
            # demo data for the collection views
            for i, (t_, a_) in enumerate([("Monkeys Spinning Monkeys", "Kevin MacLeod"), ("دلم گرفته", "سیروان خسروی"),
                                          ("هوای گریه", "همایون شجریان"), ("چشم‌های خیس من", "محسن یگانه"),
                                          ("Sneaky Snitch", "Kevin MacLeod")]):
                eng.cfg.setdefault("song_recent", []).append({"title": t_, "artist": a_, "query": f"{a_} - {t_}",
                                                              "cover": "", "links": {}, "found": f"2026-12-2{i} 10:00:00"})
                eng.cfg.setdefault("yt_recent", []).append({"title": f"ویدیوی نمونهٔ {i + 1} — {t_}", "path": "",
                                                            "quality": "1080", "url": "", "time": f"2026-12-2{i} 10:00:00"})
            for t_ in ("سلام، امروز می‌خواهم یک برنامه جدید برای تبدیل گفتار به متن بنویسم که کاملا آفلاین کار کند.",
                       "لطفا فایل گزارش را تا فردا صبح برای مدیر پروژه بفرستید.", "جلسه ساعت سه بعد از ظهر است."):
                eng.history.add(t_, 5.2, 0.3)
            win.add_history_card(None)
            win.yt.render("yt")
            win.song_render_found()
            win.yt.pump = lambda: None
            win.yt.notify = lambda *a, **k: None
            job = win.yt.add("https://example.invalid/x.mp3", "audio", {"title": "سیروان خسروی دلم گرفته"},
                             "/tmp", group="song", extra={"subtitle": "موزیکفا"})
            job["state"] = "running"
            job["dl"] = None
            win.yt._status(job, 42.0, "1.2MiB/s", "00:12", "دانلود صدا")
            win.yt.render("song")
            win.convert_add_files(["/tmp/ct/a.png", "/tmp/ct/b.webp", "/tmp/ct/v.mp4"][:2])
            win.run_command("ساعت چنده")
            win.run_command("تایمر ده دقیقه برای چای")
            win.run_command("فتوشاپ رو باز کن")
            for page in (win.convert_page, win.assist_page, win.home, win.yt_page, win.song_page, win.translate_page, win.stats_page, win.dict_page, win.settings, win.models, win.about, win.update_page):
                win.switchTo(page)
                t = time.time()
                while time.time() - t < 0.8:
                    app.processEvents()
                win.grab().save(f"{ui_selftest}-{page.objectName()}.png")
                if page in (win.home, win.yt_page, win.song_page, win.models):
                    inner = page.widget()
                    from PySide6.QtGui import QPixmap as _QP
                    pm = _QP(inner.size())
                    pm.fill(QColor(32, 32, 32))
                    inner.render(pm)
                    pm.save(f"{ui_selftest}-{page.objectName()}-full.png")
            setTheme(Theme.LIGHT)
            app.processEvents()
            win.switchTo(win.home)
            t = time.time()
            while time.time() - t < 0.8:
                app.processEvents()
            win.grab().save(f"{ui_selftest}-home-light.png")
            setTheme(Theme.DARK)
            win.sync_theme_btn()
            t = time.time()
            while time.time() - t < 0.8:
                app.processEvents()
            win.grab().save(f"{ui_selftest}-home-dark.png")
            setTheme(Theme.LIGHT)
            win.sync_theme_btn()
            from PySide6.QtGui import QFontInfo
            for wdg in (win.state_label, win.hint_label, win.test_btn, win.stat_words.val):
                log(f"font check {type(wdg).__name__}: {QFontInfo(wdg.font()).family()}")
            if core.installed_mt_models():
                setTheme(Theme.DARK)
                win.switchTo(win.translate_page)
                tp = win.translate_page
                tp.src.setPlainText("Typino now has an offline translator. It works without the internet.\n"
                                    "You can type, paste or simply speak.")
                tp.run_translate()
                t = time.time()
                while time.time() - t < 60 and not tp.dst.toPlainText():
                    app.processEvents()
                    time.sleep(0.05)
                t = time.time()
                while time.time() - t < 0.8:
                    app.processEvents()
                log(f"ui translate: {tp.dst.toPlainText()!r}")
                win.grab().save(f"{ui_selftest}-translate-filled.png")
                win.switchTo(win.models)
                t = time.time()
                while time.time() - t < 0.6:
                    app.processEvents()
                win.models.verticalScrollBar().setValue(10000)
                app.processEvents()
                win.grab().save(f"{ui_selftest}-models-mt.png")
            engine.state = "recording"
            win.overlay.show_live("سلام، امروز می‌خواهم یک برنامهٔ جدید برای تبدیل گفتار به متن بنویسم")
            t = time.time()
            while time.time() - t < 0.4:
                app.processEvents()
            win.overlay.grab().save(f"{ui_selftest}-live.png")
            win.overlay.hide()
            engine.state = "ready"
            import ui_yt
            pk = ui_yt.Picker(win.yt, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", autoload=False)
            pk.show_centered()
            pk.loaded({"title": "نمونهٔ ویدیو برای تست دانلودر تایپینو", "uploader": "Typino", "duration": 754,
                       "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                       "qualities": [("2160", "4K (2160p)", 812000000), ("1080", "1080p (Full HD)", 210000000),
                                     ("720", "720p (HD)", 98000000), ("audio", "فقط صدا (MP3)", 12000000)]}, b"")
            t = time.time()
            while time.time() - t < 0.6:
                app.processEvents()
            pk.grab().save(f"{ui_selftest}-ytpicker.png")
            pk.close()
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
    def on_conn():
        conn = server.nextPendingConnection()
        data = b""
        if conn is not None and conn.waitForReadyRead(800):
            data = bytes(conn.readAll())
        msg = data.decode("utf-8", "replace")
        if msg.startswith("convert\n"):
            win.open_files_for_convert(msg.split("\n")[1:])
        else:
            win.show_window()
    server.newConnection.connect(on_conn)
    win._server = server

    if not tray_mode:
        win.show_window()
    engine.bind_hotkey()
    engine.bind_yt_hotkey()
    engine.bind_assistant_hotkey()
    if convert_files:
        QTimer.singleShot(600, lambda: win.open_files_for_convert(convert_files))
    engine.load_model()
    if cfg.get("check_updates", True):
        QTimer.singleShot(8000, lambda: win.check_update(True))
    return app.exec()
