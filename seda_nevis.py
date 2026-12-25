# -*- coding: utf-8 -*-
"""
صدانویس — تبدیل گفتار فارسی به متن روی ویندوز
کلید میانبر را نگه دارید، حرف بزنید، رها کنید؛ متن همان‌جا که مکان‌نما هست تایپ می‌شود.
کاملاً آفلاین، با مدل Whisper (faster-whisper).
سازنده: محمد قاسمی — تلگرام @ccphort
"""
import json
import os
import queue
import sys
import threading
import time
import traceback

APP_NAME = "SedaNevis"
APP_TITLE = "صدانویس"
VERSION = "1.0.0"
SAMPLE_RATE = 16000

# ---------------------------------------------------------------- paths
def base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir():
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(root, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


LOG_PATH = os.path.join(data_dir(), "log.txt")
CONFIG_PATH = os.path.join(data_dir(), "config.json")


def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


DEFAULTS = {
    "hotkey": "f9",          # کلید نگه‌داشتن برای ضبط
    "mode": "hold",          # hold = نگه دار و حرف بزن ، toggle = یک بار بزن شروع، دوباره بزن پایان
    "model": "large-v3-turbo",
    "beam_size": 5,
    "add_space": True,       # یک فاصله بعد از هر جمله
    "show_overlay": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"save_config: {e}")


def models_root():
    return os.path.join(base_dir(), "models")


def available_models():
    root = models_root()
    out = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            if os.path.isfile(os.path.join(root, name, "model.bin")):
                out.append(name)
    return out


# ---------------------------------------------------------------- text cleanup
ARABIC_TO_PERSIAN = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه",
    "٤": "۴", "٥": "۵", "٦": "۶",
})


def clean_text(text):
    t = text.strip().translate(ARABIC_TO_PERSIAN)
    t = t.replace(" ,", "،").replace(",", "،").replace("?", "؟").replace(";", "؛")
    while "  " in t:
        t = t.replace("  ", " ")
    return t


# Prompt nudges Whisper toward Persian script with punctuation.
INITIAL_PROMPT = "سلام. این یک متن فارسی است، با نقطه‌گذاری درست و نیم‌فاصله."


# ---------------------------------------------------------------- transcriber
class Transcriber:
    def __init__(self):
        self.model = None
        self.name = None
        self.lock = threading.Lock()

    def load(self, name):
        from faster_whisper import WhisperModel
        path = os.path.join(models_root(), name)
        if not os.path.isfile(os.path.join(path, "model.bin")):
            raise FileNotFoundError(path)
        threads = max(4, (os.cpu_count() or 8) // 2)
        with self.lock:
            self.model = WhisperModel(path, device="cpu", compute_type="int8",
                                      cpu_threads=threads, num_workers=1)
            self.name = name
        log(f"model loaded: {name} threads={threads}")

    def transcribe(self, audio, beam_size=5):
        with self.lock:
            segments, _info = self.model.transcribe(
                audio,
                language="fa",
                task="transcribe",
                beam_size=beam_size,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                initial_prompt=INITIAL_PROMPT,
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            return clean_text(" ".join(s.text for s in segments))


# ---------------------------------------------------------------- recorder
class Recorder:
    def __init__(self):
        self.frames = []
        self.stream = None
        self.recording = False

    def start(self):
        import sounddevice as sd
        self.frames = []
        self.recording = True

        def cb(indata, _frames, _time, _status):
            if self.recording:
                self.frames.append(indata.copy())

        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                     dtype="float32", callback=cb)
        self.stream.start()

    def stop(self):
        import numpy as np
        self.recording = False
        try:
            if self.stream:
                self.stream.stop()
                self.stream.close()
        finally:
            self.stream = None
        if not self.frames:
            return np.zeros(0, dtype="float32")
        return np.concatenate(self.frames)[:, 0]


# ---------------------------------------------------------------- typing
def type_text(text):
    """Paste text at the cursor via clipboard, then restore the old clipboard."""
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


# ---------------------------------------------------------------- startup (run with Windows)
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
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
            else:
                winreg.DeleteValue(k, APP_NAME)
    except Exception as e:
        log(f"autostart: {e}")


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        import tkinter as tk
        self.cfg = load_config()
        self.tr = Transcriber()
        self.rec = Recorder()
        self.ui_q = queue.Queue()
        self.state = "loading"   # loading | ready | recording | busy | error
        self.hotkey_hooks = []
        self.tray = None

        self.root = tk.Tk()
        self.root.withdraw()
        self._build_overlay()
        self.root.after(50, self._pump)

    # ---------- overlay (small floating pill)
    def _build_overlay(self):
        import tkinter as tk
        ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.attributes("-topmost", True)
        try:
            ov.attributes("-alpha", 0.93)
        except Exception:
            pass
        ov.configure(bg="#1f1f2e")
        self.ov_label = tk.Label(ov, text="", fg="white", bg="#1f1f2e",
                                 font=("Segoe UI", 13, "bold"), padx=22, pady=10)
        self.ov_label.pack()
        ov.withdraw()
        self.overlay = ov

    def show_overlay(self, text, color="#1f1f2e", hide_after=None):
        if not self.cfg.get("show_overlay", True):
            return
        self.overlay.configure(bg=color)
        self.ov_label.configure(text=text, bg=color)
        self.overlay.update_idletasks()
        w = self.overlay.winfo_reqwidth()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.overlay.geometry(f"+{(sw - w) // 2}+{sh - 140}")
        self.overlay.deiconify()
        self.overlay.lift()
        if hide_after:
            self.root.after(hide_after, self.overlay.withdraw)

    def hide_overlay(self):
        self.overlay.withdraw()

    def ui(self, fn, *a, **kw):
        self.ui_q.put((fn, a, kw))

    def _pump(self):
        try:
            while True:
                fn, a, kw = self.ui_q.get_nowait()
                try:
                    fn(*a, **kw)
                except Exception:
                    log(traceback.format_exc())
        except queue.Empty:
            pass
        self.root.after(30, self._pump)

    # ---------- model
    def load_model_async(self, name=None):
        name = name or self.cfg["model"]
        models = available_models()
        if name not in models and models:
            name = models[0]
        self.state = "loading"
        self.update_tray()
        self.ui(self.show_overlay, "⏳ صدانویس در حال آماده شدن...")

        def work():
            try:
                self.tr.load(name)
                self.cfg["model"] = name
                save_config(self.cfg)
                self.state = "ready"
                hk = self.cfg["hotkey"].upper()
                self.ui(self.show_overlay, f"✅ آماده‌ام — کلید {hk} را نگه دار و حرف بزن",
                        "#1b5e20", 3500)
            except Exception as e:
                log(traceback.format_exc())
                self.state = "error"
                self.ui(self.show_overlay, "❌ مدل پیدا نشد یا بارگذاری نشد (log.txt)",
                        "#b71c1c", 8000)
            self.update_tray()

        threading.Thread(target=work, daemon=True).start()

    # ---------- hotkey
    def bind_hotkey(self):
        import keyboard
        for h in self.hotkey_hooks:
            try:
                keyboard.unhook(h)
            except Exception:
                pass
        self.hotkey_hooks = []
        key = self.cfg["hotkey"]
        if self.cfg["mode"] == "toggle":
            self.hotkey_hooks.append(
                keyboard.on_press_key(key, lambda e: self.toggle(), suppress=True))
            self.hotkey_hooks.append(
                keyboard.on_release_key(key, lambda e: None, suppress=True))
        else:
            self.hotkey_hooks.append(
                keyboard.on_press_key(key, lambda e: self.start_rec(), suppress=True))
            self.hotkey_hooks.append(
                keyboard.on_release_key(key, lambda e: self.stop_rec(), suppress=True))
        log(f"hotkey bound: {key} ({self.cfg['mode']})")

    def toggle(self):
        if self.state == "recording":
            self.stop_rec()
        else:
            self.start_rec()

    def start_rec(self):
        if self.state != "ready":
            if self.state == "loading":
                self.ui(self.show_overlay, "⏳ هنوز در حال آماده شدنم، چند لحظه صبر کن",
                        "#e65100", 2000)
            return
        try:
            self.rec.start()
            self.state = "recording"
            self.rec_started = time.time()
            self.ui(self.show_overlay, "🎙 در حال گوش دادن...", "#c62828")
        except Exception:
            log(traceback.format_exc())
            self.ui(self.show_overlay, "❌ میکروفون پیدا نشد", "#b71c1c", 4000)

    def stop_rec(self):
        if self.state != "recording":
            return
        audio = self.rec.stop()
        self.state = "busy"
        if len(audio) < SAMPLE_RATE * 0.4:
            self.state = "ready"
            self.ui(self.hide_overlay)
            return
        self.ui(self.show_overlay, "✍️ در حال نوشتن...", "#283593")

        def work():
            try:
                t0 = time.time()
                text = self.tr.transcribe(audio, self.cfg.get("beam_size", 5))
                log(f"{len(audio)/SAMPLE_RATE:.1f}s audio -> {time.time()-t0:.1f}s: {text}")
                if text:
                    if self.cfg.get("add_space", True):
                        text += " "
                    type_text(text)
                    self.ui(self.hide_overlay)
                else:
                    self.ui(self.show_overlay, "🤔 چیزی نشنیدم", "#455a64", 1500)
            except Exception:
                log(traceback.format_exc())
                self.ui(self.show_overlay, "❌ خطا در تبدیل (log.txt)", "#b71c1c", 4000)
            self.state = "ready"

        threading.Thread(target=work, daemon=True).start()

    # ---------- change hotkey dialog
    def change_hotkey(self):
        self.ui(self._change_hotkey_dialog)

    def _change_hotkey_dialog(self):
        import tkinter as tk
        import keyboard
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        tk.Label(win, text="کلید جدید را فشار بده...\n(مثلاً F8، F9، Right Ctrl، Caps Lock)",
                 font=("Segoe UI", 12), padx=30, pady=25).pack()
        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"+{(sw - win.winfo_reqwidth()) // 2}+{(sh - win.winfo_reqheight()) // 2}")
        for h in self.hotkey_hooks:
            try:
                keyboard.unhook(h)
            except Exception:
                pass
        self.hotkey_hooks = []

        def grab():
            ev = keyboard.read_event(suppress=False)
            while ev.event_type != "down":
                ev = keyboard.read_event(suppress=False)
            name = ev.name
            if name in ("esc", "escape"):
                name = self.cfg["hotkey"]
            self.cfg["hotkey"] = name
            save_config(self.cfg)
            time.sleep(0.3)
            self.ui(win.destroy)
            self.bind_hotkey()
            self.ui(self.show_overlay, f"✅ کلید جدید: {name.upper()}", "#1b5e20", 2500)
            self.update_tray()

        threading.Thread(target=grab, daemon=True).start()

    # ---------- tray
    def status_text(self):
        return {
            "loading": "در حال آماده شدن...",
            "ready": f"آماده — کلید {self.cfg['hotkey'].upper()}",
            "recording": "در حال ضبط",
            "busy": "در حال نوشتن",
            "error": "خطا — log.txt را ببین",
        }.get(self.state, "")

    def make_icon(self):
        from PIL import Image, ImageDraw
        color = {"ready": (46, 125, 50), "recording": (198, 40, 40),
                 "busy": (40, 53, 147), "error": (120, 120, 120)}.get(self.state, (230, 81, 0))
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=color)
        d.rounded_rectangle((24, 12, 40, 38), radius=8, fill="white")
        d.arc((17, 22, 47, 46), 0, 180, fill="white", width=4)
        d.line((32, 46, 32, 53), fill="white", width=4)
        d.line((23, 53, 41, 53), fill="white", width=4)
        return img

    def update_tray(self):
        if self.tray:
            try:
                self.tray.icon = self.make_icon()
                self.tray.title = f"{APP_TITLE} — {self.status_text()}"
                self.tray.update_menu()
            except Exception:
                pass

    def build_tray(self):
        import pystray
        from pystray import MenuItem as Item, Menu

        def model_item(name):
            label = {"large-v3-turbo": "مدل Turbo (سریع‌تر)",
                     "large-v3": "مدل Large-v3 (دقیق‌تر، کندتر)"}.get(name, name)
            return Item(label, lambda: self.load_model_async(name),
                        checked=lambda _i: self.tr.name == name, radio=True)

        def set_mode(m):
            self.cfg["mode"] = m
            save_config(self.cfg)
            self.bind_hotkey()

        menu = Menu(
            Item(lambda _i: self.status_text(), None, enabled=False),
            Menu.SEPARATOR,
            Item("تغییر کلید میانبر", lambda: self.change_hotkey()),
            Item("حالت: نگه دار و حرف بزن", lambda: set_mode("hold"),
                 checked=lambda _i: self.cfg["mode"] == "hold", radio=True),
            Item("حالت: یک بار بزن، دوباره بزن تمام", lambda: set_mode("toggle"),
                 checked=lambda _i: self.cfg["mode"] == "toggle", radio=True),
            Item("مدل", Menu(lambda: [model_item(n) for n in available_models()])),
            Item("اجرا همراه با ویندوز", lambda: set_autostart(not autostart_enabled()),
                 checked=lambda _i: autostart_enabled()),
            Item("نمایش پیام روی صفحه",
                 lambda: (self.cfg.__setitem__("show_overlay", not self.cfg["show_overlay"]),
                          save_config(self.cfg)),
                 checked=lambda _i: self.cfg["show_overlay"]),
            Menu.SEPARATOR,
            Item(f"صدانویس {VERSION} — سازنده: محمد قاسمی (@ccphort)",
                 lambda: __import__("webbrowser").open("https://t.me/ccphort")),
            Item("خروج", lambda: self.quit()),
        )
        self.tray = pystray.Icon(APP_NAME, self.make_icon(),
                                 f"{APP_TITLE} — {self.status_text()}", menu)
        self.tray.run_detached()

    def quit(self):
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        self.ui(self.root.destroy)

    def run(self):
        self.build_tray()
        self.bind_hotkey()
        self.load_model_async()
        self.root.mainloop()
        os._exit(0)


# ---------------------------------------------------------------- single instance
def single_instance():
    if os.name != "nt":
        return True
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "SedaNevis_SingleInstance_Mutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def selftest():
    """Load the model and transcribe a sample file (CI check). Writes result to selftest.txt."""
    out = os.path.join(base_dir(), "selftest.txt")
    try:
        import numpy as np
        models = available_models()
        assert models, "no models folder"
        tr = Transcriber()
        tr.load(models[0])
        sample = sys.argv[sys.argv.index("--selftest") + 1] if len(sys.argv) > sys.argv.index("--selftest") + 1 else ""
        if sample and os.path.isfile(sample):
            from faster_whisper import decode_audio
            audio = decode_audio(sample, sampling_rate=SAMPLE_RATE)
        else:
            audio = np.zeros(SAMPLE_RATE, dtype="float32")
        t0 = time.time()
        text = tr.transcribe(audio)
        with open(out, "w", encoding="utf-8") as f:
            f.write(f"OK model={models[0]} secs={time.time()-t0:.1f}\n{text}\n")
        return 0
    except Exception:
        with open(out, "w", encoding="utf-8") as f:
            f.write("FAIL\n" + traceback.format_exc())
        return 1


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if not single_instance():
        return
    try:
        App().run()
    except Exception:
        log(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
