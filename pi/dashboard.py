#!/usr/bin/env python3
"""E-ink dashboard for the Pi Zero W (Waveshare 2.13in V4, 250x122).

Renders data.json, which collector.py pushes about every 10 minutes. Holds no credentials and makes no
network calls. settings.json (written by install.py) holds the title, the UTC offset and hidden accounts.

dashboard.py --png DIR [--data FILE] [--settings FILE] [--now ISO] [--scale N]
    writes the screens as PNGs instead (any machine, no display needed)
"""
import json, math, os, signal, subprocess, sys, time, traceback
from datetime import date, datetime, timedelta, timezone
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data.json")
SETTINGS = os.path.join(HERE, "settings.json")
W, H = 250, 122
STALE_MIN = 25            # two missed pushes
STALE_STEP = 15           # minutes between redraws of the stale screen
OLD_WEATHER_MIN = 120     # hide "current" readings after this
FULL_EVERY = 15           # full refresh after this many partial ones
SPLASH = 5                # seconds the boot screen stays
BOOT_WAIT = 60            # seconds to wait for Wi-Fi at boot before saying there is none
ROTATE_180 = True

TZ, TITLE, HIDDEN = timezone.utc, "E-ink dashboard", ()      # defaults; see configure()

def configure(s):
    """s: the `display` part of config.json. hidden_accounts are left off the AI limits pages."""
    global TZ, TITLE, HIDDEN
    TZ = datetime.strptime(s.get("utc_offset", "+00:00"), "%z").tzinfo
    TITLE = s.get("title", TITLE)
    HIDDEN = tuple(s.get("hidden_accounts", ()))

_fonts = {}
def font(size, bold=False):
    k = (size, bold)
    if k not in _fonts:
        n = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        _fonts[k] = ImageFont.truetype(os.path.join(HERE, "fonts", n), size)
    return _fonts[k]

class Page:
    def __init__(self):
        self.im = Image.new("1", (W, H), 255)
        self.d = ImageDraw.Draw(self.im)
        self.d.fontmode = "1"      # no grey edges on a 1-bit panel

    def width(self, s, size, bold=False):
        return self.d.textlength(s, font=font(size, bold))

    def fit(self, s, size, bold, maxw):
        if self.width(s, size, bold) <= maxw:
            return s
        while s and self.width(s + "…", size, bold) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def text(self, x, y, s, size=13, bold=False, fill=0, right=False, maxw=None):
        s = self.fit(s, size, bold, maxw or (x if right else W - x - 2))
        if right:
            x -= self.width(s, size, bold)
        self.d.text((x, y), s, font=font(size, bold), fill=fill)

    def wrap(self, x, y, s, size, lines, step):
        words, line = s.split(), ""
        out = []
        for w in words:
            t = (line + " " + w).strip()
            if self.width(t, size) > W - x - 4 and line:
                out.append(line); line = w
            else:
                line = t
        out.append(line)
        if len(out) > lines:
            out = out[:lines - 1] + [" ".join(out[lines - 1:])]
        for i, l in enumerate(out):
            self.text(x, y + i * step, l, size)

def ago(mins):
    if mins < 60: return f"{mins}m"
    if mins < 48 * 60: return f"{mins // 60}h{mins % 60:02d}"
    return f"{mins // 1440}d"

def age_min(data, now):
    return max(0, int((now.timestamp() - data["ts"]) // 60))

def frame(data, now):
    p = Page()
    p.d.rectangle((0, 0, W, 16), fill=0)
    p.text(4, 1, f"{now:%a} {now.day} {now:%b}", 12, True, 255)
    upd = datetime.fromtimestamp(data["ts"], TZ)
    a = age_min(data, now)
    if a > STALE_MIN:
        p.d.rectangle((92, 2, W - 3, 14), fill=255)
        p.text(W - 6, 2, f"OLD {ago(a)} · from {upd:%H:%M}", 11, True, 0, right=True, maxw=150)
    else:
        p.text(W - 4, 1, f"updated {upd:%H:%M}", 12, False, 255, right=True, maxw=150)
    alerts = list(data.get("alerts") or [])
    if a > STALE_MIN:
        alerts = ["PC off or push failing"]     # old alerts are no longer known to be true
    if alerts:
        p.d.rectangle((0, H - 17, W, H), fill=0)
        n = int(now.timestamp() // 240) % len(alerts)      # several alerts take turns
        count = f"{n + 1}/{len(alerts)} " if len(alerts) > 1 else ""
        p.text(4, H - 16, "! " + count + alerts[n], 12, True, 255)
    return p, (H - 18 if alerts else H)

def rain_text(w):
    r = w.get("rain")
    if not r: return "rain: no data"
    if r.get("at"): return f"Rain ~{r['at']} ({r['prob']}%)"
    return f"rain {r['prob']}%"

def page_waiting(data, now):
    p, bottom = frame(data, now)
    w = data.get("waiting")
    if not w:
        p.text(4, 30, "Waiting on you: no data", 14, True)
    else:
        n = str(w["count"])
        p.text(4, 15, n, 34, True)
        x = 4 + p.width(n, 34, True) + 7
        p.text(x, 20, "waiting on you", 14, True)
        k = w.get("permissions", 0)          # null: the check failed; absent: not configured
        wx = data.get("weather")
        if bottom < H and wx and age_min(data, now) <= OLD_WEATHER_MIN:   # the alert bar covers the weather strip
            t = "" if wx.get("temp") is None else f"{wx['temp']:.0f}°, "
            p.text(x, 37, t + ("raining now" if wx.get("raining") else rain_text(wx)), 12)
            if k: p.text(W - 4, 20, f"+{k}", 14, True, right=True)
        else:
            p.text(x, 37, "agent asks: ?" if k is None else f"+ {k} agent prompt{'s' * (k != 1)}" if k else "no agent prompts" if "permissions" in w else "", 11)
        for i, t in enumerate(w["top"][:2]):
            y = 56 + i * 18
            p.d.rectangle((5, y + 5, 9, y + 9), fill=0)
            p.text(15, y, t, 13)
    if bottom == H and "weather" in data:
        wx = data["weather"]
        p.d.line((4, 97, W - 4, 97), fill=0)
        if wx and age_min(data, now) <= OLD_WEATHER_MIN:
            t = "?" if wx.get("temp") is None else f"{wx['temp']:.0f}°"
            p.text(4, 100, t, 16, True)
            p.text(W - 4, 102, ("Raining now" if wx.get("raining") else rain_text(wx)), 13,
                   bool(wx.get("raining") or (wx.get("rain") or {}).get("at")), right=True, maxw=190)
        else:
            p.text(4, 102, "weather: no fresh data", 12)
    return p.im

def page_weather(data, now):
    p, bottom = frame(data, now)
    wx = data.get("weather")
    if not wx or age_min(data, now) > OLD_WEATHER_MIN:
        p.text(4, 40, "Weather: no fresh data", 14, True)
        return p.im
    p.text(4, 16, "?" if wx.get("temp") is None else f"{wx['temp']:.0f}°", 36, True)
    if wx.get("humidity") is not None: p.text(96, 21, f"humidity {wx['humidity']:.0f}%", 13)
    if wx.get("hi") is not None: p.text(96, 38, f"today {wx['lo']:.0f}° to {wx['hi']:.0f}°", 13)
    p.text(4, 60, "Raining now" if wx.get("raining") else rain_text(wx).capitalize() + ", next 12 h", 14, True)
    p.text(4, 78, wx["source"], 11)
    if bottom == H:
        p.text(4, 92, "rain forecast: Open-Meteo", 11)
    return p.im

ROW = 12                  # height of one AI limits line

def short(win):
    """Window name in as few letters as stay clear: "week Fable" is "Fable", "week" is "wk"."""
    if win.startswith("week "): return win[5:]
    return {"week": "wk", "5 h": "5h", "month": "mo", "Premium req": "prem"}.get(win, win)

def limit_pages(data, now):
    """The AI limits table: one line per account window, as many to a page as fit."""
    probe, bottom = frame(data, now)
    room, q = (bottom - 18) // ROW, data.get("quota")
    if not q:
        probe.text(4, 19, "AI limits", 13, True); probe.text(4, 45, "no data", 14)
        return [probe.im]
    def row(name, win, left, when_, pace, bold=False):
        def draw(p, y):
            p.text(2, y, name, 10, bold, maxw=68)
            p.text(71, y, short(win), 10, maxw=30)
            if left is not None:
                p.d.rectangle((103, y + 2, 137, y + 9), outline=0)
                p.d.rectangle((103, y + 2, 103 + round(34 * left / 100), y + 9), fill=0)
                p.text(171, y, f"{left}%", 10, True, right=True)
            p.text(173, y, when_, 10, maxw=52)
            if pace is not None:
                p.text(W - 2, y, f"{pace:+d}" if pace else "0", 10, pace > 0, right=True, maxw=26)
        return draw
    def when(w):
        if w["state"] == "old": return "old"
        if not w["resets"]: return "-"
        r = datetime.fromtimestamp(w["resets"], TZ)
        days = (r.date() - now.date()).days
        return f"{r:%H:%M}" if days == 0 else f"{r:%a} {r:%H:%M}" if days < 7 else f"{r.day} {r:%b}"
    blocks = []
    for a in q["accounts"]:
        if not a["windows"] or a["label"].startswith(HIDDEN):
            continue
        tag = " ".join(x for x in (a["plan"], "off" if a["off"] else "") if x)
        ws = a["windows"]
        names = [a["label"], tag] if len(ws) > 1 else [f"{a['label']} {tag}".strip()]
        blocks.append([row(names[i] if i < len(names) else "", w["label"],
                           None if w["state"] == "reset" else w["left"],
                           "has reset" if w["state"] == "reset" else when(w),
                           None if w["state"] == "reset" else w["pace"], i == 0 and len(ws) > 1)
                       for i, w in enumerate(ws)])
    if q.get("missing"): blocks.append([row("No answer:", "", None, ", ".join(q["missing"]), None, True)])
    if not blocks: blocks.append([row("No accounts", "", None, "", None)])
    pages, cur = [], []        # an account stays on one page unless it is taller than a page
    for block in blocks:
        if cur and len(cur) + len(block) > room:
            pages.append(cur); cur = []
        for i, r in enumerate(block):
            if len(cur) == room:
                pages.append(cur); cur = []
            cur.append((i == 0, r))
    if cur: pages.append(cur)
    out = []
    for n, rows in enumerate(pages):
        p, _ = frame(data, now)
        if age_min(data, now) <= STALE_MIN:
            p.text(92, 2, f"AI {n + 1}/{len(pages)}", 11, True, 255, maxw=50)
        for j, (starts, r) in enumerate(rows):
            y = 18 + j * ROW
            if starts and j:
                for x in range(3, W - 2, 4): p.d.point((x, y), fill=0)
            r(p, y)
        out.append(p.im)
    return out

def page_deadlines(data, now):
    p, bottom = frame(data, now)
    p.text(4, 19, "Deadlines", 13, True)
    ds = data.get("deadlines")
    if ds is None: p.text(4, 45, "no data", 14); return p.im
    if not ds: p.text(4, 45, "none recorded", 14)
    # Next ones first, then what is overdue.
    items = sorted(((date.fromisoformat(x["date"]) - now.date()).days, x["label"]) for x in ds)
    items = [i for i in items if i[0] >= 0] + [i for i in items if i[0] < 0][::-1]
    for i, (n, label) in enumerate(items[:4]):
        y = 39 + i * 20
        if y + 15 > bottom: break
        s = "today" if n == 0 else f"{n} d" if n > 0 else f"{-n} d late"
        p.text(W - 4, y, s, 13, True, right=True)
        p.text(4, y, label, 13, maxw=W - 16 - p.width(s, 13, True))
    return p.im

DWELL = 30                # seconds per screen (and per AI limits page)
# Waiting on you comes back between the other pages.
PAGES = {"waiting": page_waiting, "weather": page_weather, "limits": limit_pages,
         "deadlines": page_deadlines}
KEYS = {"waiting": "waiting", "weather": "weather", "limits": "quota", "deadlines": "deadlines"}   # screen: its data.json key

def screens(data):
    """Screens whose source is configured (a source that is not configured has no key in data.json)."""
    return [n for n in PAGES if data is None or KEYS[n] in data] or ["waiting"]

def rotation(data):
    names = screens(data)
    others = [n for n in names if n != "waiting"]
    if "waiting" not in names or not others: return names
    return [x for n in others for x in ("waiting", n)]

def load():
    try:
        with open(DATA, encoding="utf-8") as f:
            d = json.load(f)
        float(d["ts"])
        return d
    except (OSError, ValueError, KeyError, TypeError):
        return None

def no_data():
    p = Page()
    p.text(8, 35, "Dashboard ready", 18, True)
    p.text(8, 65, "Waiting for the first update", 13)
    return p.im

def render(name, now, sub=0):
    """Returns (image, number of pages under this name)."""
    d = load()
    if d is None: return no_data(), 1
    try:
        r = PAGES[name](d, now)
        return (r[min(sub, len(r) - 1)], len(r)) if isinstance(r, list) else (r, 1)
    except Exception:
        traceback.print_exc()
        p = Page()
        p.text(8, 35, f"Page error: {name}", 16, True)
        p.text(8, 65, "see: journalctl -u eink-dashboard", 11)
        return p.im, 1

def splash():
    p = Page()
    p.d.rectangle((0, 0, W - 1, H - 1), outline=0)
    p.d.rectangle((3, 3, W - 4, H - 4), outline=0)
    p.text(16, 30, TITLE, 22, True)
    p.text(16, 70, "Starting up", 14)
    return p.im

def no_network():
    """Drawn once and then left alone, so it carries no time or changing data."""
    p = Page()
    p.d.rectangle((0, 0, W, 30), fill=0)
    p.text(8, 5, "No network", 18, True, 255)
    p.text(8, 46, "Wi-Fi is not connected.", 14)
    p.text(8, 72, "The screen is paused until", 13)
    p.text(8, 90, "the network is back.", 13)
    return p.im

def my_ip():
    try:
        return subprocess.check_output(["hostname", "-I"], text=True, timeout=5).split()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "no IP"

def stale_for(data, now):
    """Minutes without data, in steps of STALE_STEP so the screen is seldom redrawn; None while fresh."""
    a = age_min(data, now)
    return a - a % STALE_STEP if a > STALE_MIN else None

def stale(data, now, mins, ip):
    """Replaces the pages while the computer that pushes is off or its pushes fail."""
    p = Page()
    p.d.rectangle((0, 0, 126, 30), fill=0)
    p.text(8, 4, "STALE", 20, True, 255, maxw=110)
    p.text(6, 36, f"for {ago(mins)}", 18, True, maxw=122)
    last = datetime.fromtimestamp(data["ts"], TZ)
    day = "" if last.date() == now.date() else f"{last:%a} "
    p.text(6, 62, f"since {day}{last:%H:%M}", 12, maxw=122)
    p.text(6, 82, ip, 13, True, maxw=122)
    p.text(6, 102, "QR: how to edit >", 11, maxw=122)
    try:
        with Image.open(os.path.join(HERE, "qr.png")) as qr:
            p.im.paste(qr.convert("1"), (W - qr.width - 2, (H - qr.height) // 2))
    except OSError:
        traceback.print_exc()
    return p.im

def online():
    """Link up and a default route. Reads local files only."""
    try:
        with open("/sys/class/net/wlan0/operstate") as f:
            if f.read().strip() != "up": return False
        with open("/proc/net/route") as f:
            return any(r.split()[1] == "00000000" for r in f.readlines()[1:])
    except (OSError, IndexError):
        return False

def run():
    import glob
    lib = glob.glob("/opt/eink/e-Paper/**/waveshare_epd/epd2in13_V4.py", recursive=True)
    if not lib: sys.exit("Waveshare driver not found under /opt/eink/e-Paper")
    sys.path.insert(0, os.path.dirname(os.path.dirname(lib[0])))
    from waveshare_epd import epd2in13_V4
    epd = epd2in13_V4.EPD()
    def stop(*_): raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    last, partials, i, sub, since, asleep = None, FULL_EVERY, 0, 0, None, False
    def show(im):
        nonlocal last, partials, asleep
        raw = im.tobytes()
        if raw == last: return
        buf = epd.getbuffer(im.rotate(180) if ROTATE_180 else im)
        if asleep or partials >= FULL_EVERY:
            epd.init(); epd.displayPartBaseImage(buf); partials, asleep = 0, False
        else:
            epd.displayPartial(buf); partials += 1
        last = raw
    try:
        show(splash())
        booted = time.monotonic()
        time.sleep(SPLASH)
        while not online() and time.monotonic() - booted < BOOT_WAIT:   # Wi-Fi may still be joining
            time.sleep(2)
        while True:
            if not online():
                time.sleep(DWELL)               # ride out a short drop
                if not online():
                    show(no_network())
                    epd.sleep(); asleep = True  # the picture stays with the panel powered off
                    while not online():
                        time.sleep(5)
                    i, sub, since, partials = 0, 0, None, FULL_EVERY
                continue
            d, now = load(), datetime.now(TZ)
            mins = stale_for(d, now) if d else None
            if mins is not None:
                show(stale(d, now, mins, my_ip()))  # redrawn only when the text changes
                time.sleep(15)
                i, sub, since = 0, 0, None
                continue
            names = rotation(d)
            i %= len(names)
            im, n = render(names[i], datetime.now(TZ), sub)
            show(im)
            if since is None: since = time.monotonic()     # count from when the screen is up
            time.sleep(max(0, DWELL - (time.monotonic() - since)))
            since = None
            if sub + 1 < n: sub += 1
            else: i, sub = (i + 1) % len(names), 0
    finally:
        if not asleep: epd.sleep()             # never leave the panel powered

def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

def preview(out):
    scale = int(arg("--scale", 1))
    now = datetime.fromisoformat(arg("--now")).replace(tzinfo=TZ) if arg("--now") else datetime.now(TZ)
    os.makedirs(out, exist_ok=True)
    def save(im, name):
        im.resize((W * scale, H * scale), Image.NEAREST).save(os.path.join(out, name + ".png"))
    save(splash(), "splash"); save(no_network(), "nonetwork")
    d = load()
    if d: save(stale(d, datetime.fromtimestamp(d["ts"] + 7500, TZ), 125, "192.0.2.10"), "stale")   # example address
    for name in screens(d):
        for k in range(render(name, now)[1]):
            save(render(name, now, k)[0], f"{name}{k + 1}")

if __name__ == "__main__":
    DATA, SETTINGS = arg("--data", DATA), arg("--settings", SETTINGS)
    try:
        with open(SETTINGS, encoding="utf-8") as f: s = json.load(f)
        configure(s.get("display", s))         # a whole config.json works too
    except FileNotFoundError:
        pass
    if "--png" in sys.argv: preview(arg("--png"))
    else: run()
