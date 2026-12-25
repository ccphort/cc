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


def main():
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
