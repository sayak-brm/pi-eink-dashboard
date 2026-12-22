"""python -B sheet.py [--config FILE] : draw every page from the state folder's data.json into test-render.png there (no Pi needed)."""
import json, os, sys
import collector as c
sys.path.insert(0, os.path.join(c.HERE, "pi"))
import dashboard as d
from datetime import datetime
from PIL import Image
d.configure(c.setup().get("display", {}))
with open(c.state("data.json"), encoding="utf-8") as f: b = json.load(f)
n = datetime.fromtimestamp(b["ts"], d.TZ)
pages = []
for name in d.screens(b):
    r = d.PAGES[name](b, n); pages += r if isinstance(r, list) else [r]
s = Image.new("L", (780, -(-len(pages) // 3) * 132 + 4), 128)
for i, p in enumerate(pages): s.paste(p.convert("L"), (i % 3 * 260 + 5, i // 3 * 132 + 5))
s.resize((s.width * 2, s.height * 2), 0).save(c.state("test-render.png"))
print(len(pages), "pages")
