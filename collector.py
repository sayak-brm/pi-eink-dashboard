"""Collect the e-ink dashboard data on an always-on (or mostly on) computer and push it to the Pi. See README.md.

collector.py            collect and push (what the scheduled task runs)
collector.py --dry-run  collect only; writes data.json in the state folder
--config FILE           settings to use; else the EINK_CONFIG variable, else config.json next to this file
Exit code: 0 pushed, 1 push failed, 2 collector error. A failed source shows as "no data" on the Pi and in the log.
A source that is not in the config is skipped, and its screen is left out.
"""
import json, os, re, socket, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import quota as ai

HERE = os.path.dirname(os.path.abspath(__file__))
REMOTE = "/opt/eink-dashboard"     # also in pi/eink-dashboard.service
TOAST_AFTER = 3           # failed pushes in a row before one Windows notification
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CONFIG = CFG = None       # set by setup()
STATE = os.path.join(HERE, "state")
TZ, TZ_NAME = timezone.utc, "UTC"

def setup(path=None):
    """Read the config. Relative paths in it start at the config file's folder."""
    global CONFIG, CFG, STATE, TZ, TZ_NAME
    if not path:
        path = (sys.argv[sys.argv.index("--config") + 1] if "--config" in sys.argv
                else os.environ.get("EINK_CONFIG") or os.path.join(HERE, "config.json"))
    CONFIG = os.path.abspath(os.path.expanduser(path))
    with open(CONFIG, encoding="utf-8-sig") as f: CFG = json.load(f)
    STATE = local(CFG.get("state_dir", "state"))
    off = CFG.get("display", {}).get("utc_offset", "+00:00")
    TZ, TZ_NAME = datetime.strptime(off, "%z").tzinfo, CFG.get("display", {}).get("tz_name", off)
    return CFG

def local(path):
    return os.path.normpath(os.path.join(os.path.dirname(CONFIG), os.path.expanduser(path)))

def state(name):
    return os.path.join(STATE, name)

def log(msg):
    os.makedirs(STATE, exist_ok=True)
    p = state("collector.log")
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(TZ):%Y-%m-%d %H:%M:%S} {TZ_NAME} {msg}\n")
    if os.path.getsize(p) > 300_000:
        with open(p, encoding="utf-8") as f: tail = f.readlines()[-1000:]
        with open(p, "w", encoding="utf-8") as f: f.writelines(tail)

def run(cmd, timeout, data=None):
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        out, err = p.communicate(data, timeout)
    except subprocess.TimeoutExpired:
        # Our own child and what it started (a .cmd wrapper starts another process that would keep the pipes open).
        if os.name == "nt": subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        else: p.kill()
        raise RuntimeError(f"no answer in {timeout} s") from None
    if p.returncode:
        raise RuntimeError(f"exit {p.returncode}: {(err.decode(errors='replace').strip().splitlines() or ['no message'])[-1][:120]}")
    return out.decode("utf-8", errors="replace")

def ssh_pi():
    pi = CFG["pi"]
    key = ["-i", local(pi["key_file"]), "-o", "IdentitiesOnly=yes"] if pi.get("key_file") else []
    return ["ssh", *key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", pi["host"]]

def paseo(*args):
    return json.loads(run([os.path.expanduser(CFG["paseo"]["command"]), *args, "--json"], 90))

# ---- sources ----------------------------------------------------------------------------------
def short(title, replace):
    t = re.sub(r"\*\*|`|\([^)]*\)", "", title)
    for word, new in replace.items(): t = re.sub(rf"\b{re.escape(word)}\b", lambda _: new, t)
    return re.split(r"[:;,.]\s", re.sub(r"\s+", " ", t).strip())[0][:40].strip()

def waiting(cfg):
    """Open rows of a Markdown table; examples/tasks.md shows the format."""
    with open(local(cfg["file"]), encoding="utf-8") as f: text = f.read()
    if "\n## Open" not in text or "\n## Closed" not in text:
        raise ValueError("task list sections not found")
    rows = []
    for line in text.split("\n## Open", 1)[1].split("\n## Closed", 1)[0].splitlines():
        if not line.startswith("| " + cfg["id_prefix"]): continue
        c = [x.strip() for x in line.split("|")]
        # Only asks on the owner, of the wanted kinds; rows matching `exclude` never leave this computer.
        if len(c) < 9 or not re.match(cfg.get("kinds", "."), c[3]) or cfg["owner"] not in c[4]: continue
        if cfg.get("exclude") and re.search(cfg["exclude"], " ".join(c[2:6]), re.I): continue
        rows.append({"id": c[1], "title": c[2], "updated": c[7]})
    if not rows: raise ValueError("no open rows parsed")
    order = {p: i for i, p in enumerate(cfg.get("pinned", []))}
    rows.sort(key=lambda r: r["updated"], reverse=True)
    rows.sort(key=lambda r: order.get(r["id"], 99))
    return {"count": len(rows), "top": [cfg.get("labels", {}).get(r["id"]) or short(r["title"], cfg.get("replace", {})) for r in rows[:2]]}

def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "eink-dashboard/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=15) as r: return json.load(r)

def weatherunion(cfg):
    with open(local(cfg["key_file"]), encoding="utf-8-sig") as f: key = f.read().strip()
    d = get("https://www.weatherunion.com/gw/weather/external/v0/get_locality_weather_data"
            f"?locality_id={cfg['locality_id']}", {"x-zomato-api-key": key})
    w = d.get("locality_weather_data") or {}
    if d.get("message") or w.get("temperature") is None: raise ValueError("no reading from the station")
    return w

def openmeteo(cfg):
    # Use coarse coordinates (one decimal). The time zone must match display.utc_offset.
    return get(f"https://api.open-meteo.com/v1/forecast?latitude={cfg['latitude']}&longitude={cfg['longitude']}"
               "&current=temperature_2m,relative_humidity_2m,precipitation"
               "&hourly=precipitation_probability&daily=temperature_2m_max,temperature_2m_min"
               f"&forecast_days=2&timezone={cfg['timezone'].replace('/', '%2F')}")

def rain_next(om, now, hours=12):
    h = om["hourly"]
    start = now.strftime("%Y-%m-%dT%H:00")
    nxt = [(t, p) for t, p in zip(h["time"], h["precipitation_probability"]) if t >= start and p is not None][:hours]
    if not nxt: return None
    first = next(((t, p) for t, p in nxt if p >= 50), None)
    return {"prob": first[1] if first else max(p for _, p in nxt), "at": first[0][11:16] if first else None}

def weather(wu, om, cfg, now):
    if not (wu or om): return None
    cur = om["current"] if om else {}
    return {"temp": wu["temperature"] if wu else cur["temperature_2m"],
            "humidity": wu["humidity"] if wu else cur["relative_humidity_2m"],
            "raining": bool((wu["rain_intensity"] if wu else cur["precipitation"]) or 0),
            "source": f"now: WeatherUnion, {cfg['weatherunion']['name']}" if wu
                      else "now: Open-Meteo" + (" (WeatherUnion failed)" if cfg.get("weatherunion") else ""),
            "hi": om["daily"]["temperature_2m_max"][0] if om else None,
            "lo": om["daily"]["temperature_2m_min"][0] if om else None,
            "rain": rain_next(om, now) if om else None}

def quota(cfg):
    """cfg: omniroute {url, key_file}, paseo_usage [{name, host?, flag_missing?}], weights, plans."""
    def attempt(name, f):
        try: return f()
        except Exception as e:
            log(f"source quota/{name}: {type(e).__name__}: {str(e)[:160]}"); return None
    usage, om = cfg.get("paseo_usage", []), cfg.get("omniroute")
    with ThreadPoolExecutor(1 + len(usage)) as x:
        omni = x.submit(attempt, "omniroute", lambda: ai.omniroute(om["url"], local(om["key_file"]))) if om else None
        seen = [x.submit(attempt, u["name"], lambda u=u: paseo("usage", "ls", *(["--host", u["host"]] if u.get("host") else []))) for u in usage]
    conns = omni.result() if omni else None
    if conns is None and all(r.result() is None for r in seen): raise ValueError("no quota source answered")
    # When several hosts report one account, the last host in the list wins.
    q = ai.build(*(conns or ([], {})), [r for s in seen for r in s.result() or []], cfg.get("weights", {}), time.time())
    q["missing"] = (["OmniRoute"] if omni and conns is None else []) + \
                   (["Paseo"] if any(u.get("flag_missing", True) and s.result() is None for u, s in zip(usage, seen)) else [])
    for a in q["accounts"]: a["plan"] = a["plan"] or cfg.get("plans", {}).get(a["label"], "")   # plans no source reports
    return q

def deadlines(items):
    for d in items: date.fromisoformat(d["date"])
    return items

def tcp(host, port):
    for i in range(2):
        try:
            socket.create_connection((host, port), 4).close(); return True
        except OSError:
            if i == 0: time.sleep(2)
    return False

def services(cfg):
    """cfg: checks [{name, host, port}], internet [host, ...] (port 443; one answer is enough)."""
    checks, hosts = cfg.get("checks", []), cfg.get("internet", [])
    with ThreadPoolExecutor(8) as x:
        up = list(x.map(lambda s: tcp(s["host"], s["port"]), checks))
        net = not hosts or any(x.map(lambda h: tcp(h, 443), hosts))
    down = [s["name"] for s, ok in zip(checks, up) if not ok]
    return ([] if net else ["Internet down"]) + (["Down: " + ", ".join(down)] if down else [])

def backup_alert(cfg, txt, now):
    """txt: `systemctl show` output of a systemd timer and its service, on a server in the display's time zone."""
    name = cfg["label"]
    v = dict(l.split("=", 1) for l in txt.splitlines() if "=" in l)
    if v.get("ActiveState") != "active": return [f"{name}: timer off"]
    if v.get("ServiceResult") != "success": return [f"{name} failed"]
    m = re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", v.get("LastTriggerUSec", ""))
    last = m.group(0) if m else cfg.get("count_from")       # a new timer has not run yet
    if not last: return [f"{name}: never ran"]
    return [f"{name} late"] if now - datetime.fromisoformat(last).replace(tzinfo=TZ) > timedelta(hours=cfg.get("max_age_hours", 36)) else []

def backup(cfg):
    u = cfg["unit"]
    return backup_alert(cfg, run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", cfg["host"],
        f"systemctl show {u}.timer -p ActiveState -p LastTriggerUSec; "
        f"echo ServiceResult=$(systemctl show {u}.service -p Result --value)"], 30), datetime.now(TZ))

def agents():
    now = datetime.now(timezone.utc)
    bad = 0
    for a in paseo("ls"):
        idle = now - datetime.fromisoformat(a["updatedAt"].replace("Z", "+00:00"))
        # In error in the last day, or "running" with no sign of life for 2 hours.
        bad += (a["status"] == "error" and idle < timedelta(days=1)) or (a["status"] == "running" and idle > timedelta(hours=2))
    return [f"{bad} agent{'s' * (bad > 1)} stuck"] if bad else []

# ---- main -------------------------------------------------------------------------------------
def collect():
    cfg, now = CFG, datetime.now(TZ)
    wx, q = cfg.get("weather") or {}, cfg.get("quota") or {}
    jobs = {"waiting": cfg.get("waiting") and (lambda: waiting(cfg["waiting"])),
            "permissions": cfg.get("paseo") and cfg.get("waiting") and (lambda: len(paseo("permit", "ls"))),
            "weatherunion": wx.get("weatherunion") and (lambda: weatherunion(wx["weatherunion"])),
            "openmeteo": wx.get("openmeteo") and (lambda: openmeteo(wx["openmeteo"])),
            "quota": (q.get("omniroute") or q.get("paseo_usage")) and (lambda: quota(q)),
            "deadlines": cfg.get("deadlines") is not None and (lambda: deadlines(cfg["deadlines"])),
            "services": cfg.get("services") and (lambda: services(cfg["services"])),
            "backup": cfg.get("backup") and (lambda: backup(cfg["backup"])),
            "agents": cfg.get("paseo") and agents}
    jobs = {k: f for k, f in jobs.items() if f}
    res, failed = {}, []
    with ThreadPoolExecutor(max(1, len(jobs))) as x:
        fut = {k: x.submit(f) for k, f in jobs.items()}
        for k, f in fut.items():
            try: res[k] = f.result()
            except Exception as e:
                res[k] = None; failed.append(k)
                log(f"source {k}: {type(e).__name__}: {str(e)[:160]}")
    # No key at all: the source is not configured and the Pi leaves its screen out. null: it failed.
    data = {"ts": time.time()}
    if "waiting" in jobs:
        data["waiting"] = res["waiting"]
        if res["waiting"] and "permissions" in jobs: res["waiting"]["permissions"] = res["permissions"]
    if "weatherunion" in jobs or "openmeteo" in jobs:
        data["weather"] = weather(res.get("weatherunion"), res.get("openmeteo"), wx, now)
    for k in ("quota", "deadlines"):
        if k in jobs: data[k] = res[k]
    data["alerts"] = [a for k in ("services", "backup", "agents") for a in (res.get(k) or [])]
    names = {"services": "services", "backup": (cfg.get("backup") or {}).get("label"), "agents": "agents"}
    unchecked = [n for k, n in names.items() if k in failed]
    if unchecked: data["alerts"].append("Not checked: " + ", ".join(unchecked))
    return data, failed

def toast(title, body):
    ps = ("$x=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]"
          "::GetTemplateContent(1);$t=$x.GetElementsByTagName('text');"
          f"[void]$t.Item(0).AppendChild($x.CreateTextNode('{title}'));[void]$t.Item(1).AppendChild($x.CreateTextNode('{body}'));"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    run([r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], 20)

def push(payload):
    run(ssh_pi() + [f"cat > {REMOTE}/data.json.new && mv {REMOTE}/data.json.new {REMOTE}/data.json"], 60, payload)

def main():
    os.makedirs(STATE, exist_ok=True)
    flag = state("FAILED.txt")
    data, failed = collect()
    payload = json.dumps(data, ensure_ascii=False).encode()
    with open(state("data.json"), "wb") as f: f.write(payload)
    note = f" (no data: {', '.join(failed)})" if failed else ""
    if "--dry-run" in sys.argv:
        print("collected" + note); return 0
    try:
        push(payload)
    except Exception as e:
        n = 1
        if os.path.exists(flag):
            with open(flag, encoding="utf-8") as f: n = int(f.readline().split()[0]) + 1
        with open(flag, "w", encoding="utf-8") as f:
            f.write(f"{n} pushes to the Pi failed in a row; last {datetime.now(TZ):%Y-%m-%d %H:%M} {TZ_NAME}: {type(e).__name__} {str(e)[:160]}\n")
        log(f"PUSH FAILED ({n} in a row): {type(e).__name__}: {str(e)[:160]}{note}")
        if n == TOAST_AFTER and os.name == "nt":
            try: toast("E-ink dashboard", "The Pi has not taken updates for about 30 minutes.")
            except Exception as t: log(f"notification failed: {type(t).__name__}")
        return 1
    if os.path.exists(flag): os.remove(flag); log("push works again")
    log("pushed" + note)
    return 0

if __name__ == "__main__":
    try: setup(); sys.exit(main())
    except Exception as e:
        log(f"COLLECTOR ERROR: {type(e).__name__}: {str(e)[:200]}")
        if sys.stderr: print(f"collector error: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(2)
