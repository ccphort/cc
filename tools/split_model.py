"""Split a CTranslate2 model folder into release assets + <name>.json manifest."""
import hashlib, json, os, sys

src, name, out = sys.argv[1:4]
PART = 190 * 1024 * 1024
files = []
for fn in sorted(os.listdir(src)):
    path = os.path.join(src, fn)
    size = os.path.getsize(path)
    parts = []
    with open(path, "rb") as f:
        i = 0
        while True:
            data = f.read(PART)
            if not data and i:
                break
            asset = f"{name}.{fn}.{i:03d}"
            with open(os.path.join(out, asset), "wb") as o:
                o.write(data)
            parts.append({"name": asset, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            i += 1
            if len(data) < PART:
                break
    files.append({"path": fn, "size": size, "parts": parts})
with open(os.path.join(out, f"{name}.json"), "w") as f:
    json.dump({"name": name, "files": files}, f, indent=1)
print(name, sum(x["size"] for x in files))
