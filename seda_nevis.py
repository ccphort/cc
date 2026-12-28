# -*- coding: utf-8 -*-
"""
صدانویس — تبدیل گفتار فارسی به متن روی ویندوز (آفلاین، Whisper)
سازنده: محمد قاسمی — تلگرام @ccphort
"""
import os
import sys
import time
import traceback

import core


def selftest():
    """Load the model and transcribe a sample file (CI check). Writes result to selftest.txt."""
    out = os.path.join(core.base_dir(), "selftest.txt")
    try:
        import numpy as np
        models = core.installed_models()
        assert models, "no models folder"
        tr = core.Transcriber()
        tr.load(models[0])
        sample = sys.argv[sys.argv.index("--selftest") + 1] if len(sys.argv) > sys.argv.index("--selftest") + 1 else ""
        if sample and os.path.isfile(sample):
            from faster_whisper import decode_audio
            audio = decode_audio(sample, sampling_rate=core.SAMPLE_RATE)
        else:
            audio = np.zeros(core.SAMPLE_RATE, dtype="float32")
        t0 = time.time()
        text = tr.transcribe(audio)
        with open(out, "w", encoding="utf-8") as f:
            f.write(f"OK model={models[0]} secs={time.time()-t0:.1f}\n{text}\n")
        return 0
    except Exception:
        with open(out, "w", encoding="utf-8") as f:
            f.write("FAIL\n" + traceback.format_exc())
        return 1


def mt_selftest():
    """Download the fast translation model (if needed) and translate both ways (CI check)."""
    out = os.path.join(core.base_dir(), "selftest-mt.txt")
    try:
        import threading
        name = "nllb-600m"
        if not core.model_path(name):
            ev, res = threading.Event(), {}
            core.ModelDownloader(name, lambda *a: None,
                                 lambda ok, msg: (res.update(ok=ok, msg=msg), ev.set())).start()
            ev.wait()
            assert res["ok"], res["msg"]
        t = core.TextTranslator()
        t.load(name)
        lines = []
        for s in ("The new update fixes several bugs and makes the app noticeably faster.",
                  "لطفاً فایل را تا فردا صبح برای من بفرستید تا بتوانم آن را بررسی کنم."):
            t0 = time.time()
            lines.append(f"{s} => {t.translate(s)} ({time.time() - t0:.1f}s)")
        with open(out, "w", encoding="utf-8") as f:
            f.write("OK\n" + "\n".join(lines) + "\n")
        return 0
    except Exception:
        with open(out, "w", encoding="utf-8") as f:
            f.write("FAIL\n" + traceback.format_exc())
        return 1


def tg_selftest():
    """Download Telegram's TinyASR Persian model (if needed) and transcribe a sample (CI check)."""
    out = os.path.join(core.base_dir(), "selftest-tg.txt")
    try:
        import threading
        name = "tg-fa"
        if not core.model_path(name):
            ev, res = threading.Event(), {}
            core.ModelDownloader(name, lambda *a: None,
                                 lambda ok, msg: (res.update(ok=ok, msg=msg), ev.set())).start()
            ev.wait()
            assert res["ok"], res["msg"]
        sample = sys.argv[sys.argv.index("--tg-selftest") + 1]
        from faster_whisper import decode_audio
        audio = decode_audio(sample, sampling_rate=core.SAMPLE_RATE)
        tr = core.Transcriber()
        tr.load(name)
        t0 = time.time()
        text = tr.transcribe(audio, 5, True, core.INITIAL_PROMPT)
        assert len(text) > 10, "empty transcript"
        secs = time.time() - t0
        # live typing: stream the sample in 120 ms pieces; capture previews and pasted sentences
        box, previews = [], []
        typer = core.LiveTyper(core.load_config(), on_preview=previews.append, paste=box.append)
        sess = tr.stream(5, core.INITIAL_PROMPT)
        t1 = time.time()
        first = None
        for i in range(0, len(audio), 1920):
            typer.handle(sess.push(audio[i:i + 1920]))
            if first is None and any(previews):
                first = i / core.SAMPLE_RATE
        typer.handle(sess.finish())
        sess.close()
        live = "".join(box).strip()
        assert len(live) > 10, "live typing produced nothing"
        with open(out, "w", encoding="utf-8") as f:
            f.write(f"OK model={name} secs={secs:.2f}\n{text}\n"
                    f"LIVE first_word_at={first}s total={time.time()-t1:.2f}s for {len(audio)/core.SAMPLE_RATE:.1f}s audio\n{live}\n")
        return 0
    except Exception:
        with open(out, "w", encoding="utf-8") as f:
            f.write("FAIL\n" + traceback.format_exc())
        return 1


def song_selftest():
    """Recognize a known song file with Shazam (CI check)."""
    out = os.path.join(core.base_dir(), "selftest-song.txt")
    try:
        import songid
        path = sys.argv[sys.argv.index("--song-selftest") + 1]
        t0 = time.time()
        r = songid.recognize(songid.load_file(path), core.load_config())
        assert r, "no match"
        lines = [f"OK {r['title']} — {r['artist']} ({time.time()-t0:.1f}s)", str(r['links'])]
        try:
            hits = songid.search_by_lyrics("اشکام پایین میاد رو گونم شاید سرنوشت ما همین بود بی تو من تنها بمونم",
                                           core.load_config())
            lines.append("LYRICS: " + " | ".join(f"{h['source']}: {h['title']}" for h in hits[:3]))
        except Exception as e:
            lines.append(f"LYRICS FAIL {e!r}")
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return 0
    except Exception:
        with open(out, "w", encoding="utf-8") as f:
            f.write("FAIL\n" + traceback.format_exc())
        return 1


def main():
    if "--song-selftest" in sys.argv:
        sys.exit(song_selftest())
    if "--tg-selftest" in sys.argv:
        sys.exit(tg_selftest())
    if "--mt-selftest" in sys.argv:
        sys.exit(mt_selftest())
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    try:
        import ui
        if "--ui-selftest" in sys.argv:
            sys.exit(ui.run(ui_selftest=sys.argv[sys.argv.index("--ui-selftest") + 1]))
        sys.exit(ui.run(tray_mode="--tray" in sys.argv))
    except SystemExit:
        raise
    except Exception:
        core.log(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
