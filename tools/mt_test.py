import sys, time
sys.path.insert(0, ".")
import core
t = core.TextTranslator()
t.load_path(sys.argv[1])
for src, tgt, s in [
    ("en", "fa", "I would like to book a table for two people tomorrow evening, if possible."),
    ("en", "fa", "The new update fixes several bugs and makes the app noticeably faster."),
    ("fa", "en", "سلام، امروز هوا خیلی خوب است و من می‌خواهم با ماشین به شمال بروم."),
    ("fa", "en", "لطفاً فایل را تا فردا صبح برای من بفرستید تا بتوانم آن را بررسی کنم."),
]:
    t0 = time.time()
    r = t.translate(s, src, tgt)
    print(src, "->", tgt, f"{time.time()-t0:.1f}s |", s, "=>", r, flush=True)
