"""python -B test_collector.py : checks for the config, the task list, alerts and skipped sources (made-up data, no network)."""
import json, os, sys, tempfile
from datetime import datetime
import collector as c
sys.path.insert(0, os.path.join(c.HERE, "pi"))
import dashboard as d

cfg = c.setup(os.path.join(c.HERE, "config.example.json"))
assert c.STATE == os.path.join(c.HERE, "state")
# T-1 is pinned and has a label; T-2 is the newest of the rest; T-4 is not an ask and T-5 is excluded.
assert c.waiting(cfg["waiting"]) == {"count": 3, "top": ["Paint colour: decide", "Book the bike service"]}

show = "ActiveState={}\nLastTriggerUSec={}\nServiceResult={}\n".format
now = datetime(2027, 3, 15, 12, tzinfo=c.TZ)
for txt, want in ((show("active", "Mon 2027-03-15 04:10:00 UTC", "success"), []),
                  (show("active", "Sat 2027-03-13 04:10:00 UTC", "success"), ["Backup late"]),
                  (show("active", "n/a", "success"), ["Backup late"]),
                  (show("inactive", "", "success"), ["Backup: timer off"]),
                  (show("active", "", "exit-code"), ["Backup failed"])):
    assert c.backup_alert(cfg["backup"], txt, now) == want

om = {"hourly": {"time": [f"2027-03-15T{h:02d}:00" for h in range(24)], "precipitation_probability": [90] * 12 + [10, 20, 60] + [0] * 9},
      "current": {"temperature_2m": 20, "relative_humidity_2m": 50, "precipitation": 0},
      "daily": {"temperature_2m_max": [24], "temperature_2m_min": [15]}}
assert c.rain_next(om, now) == {"prob": 60, "at": "14:00"}
assert c.weather(None, om, {}, now)["source"] == "now: Open-Meteo"

# Sources that are not configured are skipped, and their screens are left out.
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "config.json")
    for conf, screens, rotation in (
            ({}, ["waiting"], ["waiting"]),
            ({"deadlines": []}, ["deadlines"], ["deadlines"]),
            ({"waiting": dict(cfg["waiting"], file=os.path.join(c.HERE, "examples", "tasks.md")), "deadlines": cfg["deadlines"]},
             ["waiting", "deadlines"], ["waiting", "deadlines"])):
        with open(p, "w", encoding="utf-8") as f: json.dump(conf, f)
        c.setup(p)
        data, failed = c.collect()
        assert not failed and data["alerts"] == [] and "weather" not in data and "quota" not in data
        assert d.screens(data) == screens and d.rotation(data) == rotation
        for n in screens: d.PAGES[n](data, datetime.fromtimestamp(data["ts"], d.TZ))
assert d.rotation({"waiting": 0, "weather": 0, "quota": 0, "deadlines": 0}) == ["waiting", "weather", "waiting", "limits", "waiting", "deadlines"]
print("all checks pass")
