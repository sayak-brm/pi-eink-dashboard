"""python -B test_quota.py : checks for the quota merge, pacing, total and paging (made-up data, no network)."""
import json, os, sys
sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "pi")]
import quota as q, dashboard as d
from datetime import datetime, timezone
NOW = 1_800_000_000
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
conn = lambda i, p, on=True, **k: {"id": i, "provider": p, "isActive": on, "email": "who@corp.example", "name": "Secret Name", "providerSpecificData": k}
def cache(used, resets, secs, read=NOW, plan="plus"):
    return {"quotas": {"weekly": {"used": used, "total": 100, "remaining": 100 - used, "resetAt": iso(resets) if resets else None, "windowSeconds": secs}}, "plan": plan, "fetchedAt": iso(read)}
wk = 604800
# Halfway through the week with 70% used: 20 over. A reading an hour old is paced at the time it was read.
b = q.build([conn("a", "codex")], {"a": cache(70, NOW + wk / 2, wk)}, [], {}, NOW)
assert b["accounts"][0]["windows"][0]["pace"] == 20 and b["total"] == {"left": 30, "pace": 20, "skipped": 0}
b = q.build([conn("a", "x")], {"a": cache(50, NOW + 600, 18000, NOW - 3600)}, [], {}, NOW)
assert b["accounts"][0]["windows"][0]["pace"] == 50 - 77
# Rolled over, and no reset time: shown, not in the total.
for resets in (NOW - 10, None):
    b = q.build([conn("a", "codex")], {"a": cache(70, resets, wk, NOW - 7200)}, [], {}, NOW)
    assert b["total"] is None and b["accounts"][0]["windows"]
# The same account from both daemons and OmniRoute counts once, with the live value.
rep = {"id": "codex:W1", "sourceId": "codex", "successfulAt": iso(NOW), "report": {"status": "available", "planLabel": "plus", "windows": [{"id": "weekly", "label": "Weekly", "remainingPct": 10, "resetsAt": iso(NOW + wk / 2), "durationSeconds": wk}]}}
two = [conn("a", "codex", False, workspaceId="W1"), conn("b", "codex", workspaceId="W2")]
b = q.build(two, {"a": cache(70, NOW + wk / 2, wk), "b": cache(50, NOW + wk / 2, wk)}, [rep, dict(rep)], {}, NOW)
assert len(b["accounts"]) == 2 and b["accounts"][0]["off"] and b["accounts"][0]["windows"][0]["left"] == 10 and b["total"]["left"] == 30
b = q.build(two, {"a": cache(70, NOW + wk / 2, wk), "b": cache(50, NOW + wk / 2, wk)}, [rep], {"codex": 3, "codex/plus": 0}, NOW)
assert b["total"] is None
# New, unknown providers appear by themselves; no email, name or id gets through; everything is paged.
many = [conn(f"id-{i}", f"prov{i}", i % 2 == 0) for i in range(12)]
b = q.build(many, {c["id"]: cache(5 * i, NOW + wk / 3, wk, plan="Acme Corp who@corp.example") for i, c in enumerate(many)}, [], {}, NOW)
s = json.dumps(b); assert not any(x in s for x in ("corp", "Acme", "Secret", "id-")) and len(b["accounts"]) == 12
now = datetime.fromtimestamp(NOW, d.TZ)
for alerts in ([], ["x"]): print(len(d.limit_pages({"ts": NOW, "quota": dict(b, missing=["OmniRoute"]), "alerts": alerts}, now)), "pages for 12 accounts")
b = q.build([], {}, [rep], {}, NOW); assert b["total"]["left"] == 10
print("all checks pass")
