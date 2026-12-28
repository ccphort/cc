"""CI check for the YouTube downloader engine on Windows (tools install + a real download)."""
import os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ytdl

ev, res = threading.Event(), {}
t0 = time.time()
ytdl.ToolsInstaller(lambda *a: None, lambda ok, m: (res.update(ok=ok, m=m), ev.set())).start()
ev.wait(900)
print("tools", res, round(time.time() - t0), "s", ytdl.ytdlp_version(), flush=True)
assert res.get("ok") and ytdl.tools_ready(), res
out = os.path.abspath("yt-out")
for url, q in (("https://archive.org/details/BigBuckBunny_124", "360"),
               ("https://archive.org/details/BigBuckBunny_124", "audio")):
    ev, r = threading.Event(), {}
    stages = set()
    d = ytdl.Download(url, q, out, {}, lambda p, s, e, st: stages.add(st), lambda ok, m: (r.update(ok=ok, m=m), ev.set()))
    d.start()
    ev.wait(600)
    print(q, r, stages, flush=True)
    assert r.get("ok") and os.path.isfile(r["m"]), r
for url in ("https://www.youtube.com/watch?v=jNQXAC9IVRw",):
    try:
        info = ytdl.probe(url, {})
        print("youtube probe OK:", info["title"], info["qualities"], flush=True)
        ev, r = threading.Event(), {}
        ytdl.Download(url, "720", out, {}, lambda *a: None, lambda ok, m: (r.update(ok=ok, m=m), ev.set())).start()
        ev.wait(600)
        print("youtube download:", r, flush=True)
    except Exception as e:
        print("youtube probe failed (datacenter IPs are often bot-checked):", e, flush=True)
print(os.listdir(out))
