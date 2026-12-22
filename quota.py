"""AI limits: merge OmniRoute connections with `paseo usage`, pace every window, compute a total.

Read-only. Uses only GET /api/providers and GET /api/usage/provider-limits (OmniRoute's cache). Never call
GET /api/usage/{id}: it can refresh login tokens and writes OmniRoute's cache.
Emails, names and ids are used here for matching only; build() returns none of them.
"""
import json, re, urllib.request
from datetime import datetime

NAMES = {"openrouter": "OpenRouter", "aihorde": "AI Horde", "anthropic": "Anthropic API", "copilot": "Copilot"}
OLD_AFTER = 3 * 3600      # mark a reading older than this

def omniroute(base, key_file):
    with open(key_file, encoding="utf-8-sig") as f: key = f.read().strip()
    def get(path):
        req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + key})
        with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)
    return get("/api/providers")["connections"], get("/api/usage/provider-limits")["caches"]

def ts(v):
    return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp() if v else None

def seconds(explicit, text):
    if explicit: return explicit
    for pat, s in ((r"\b5\s?h|five.hour", 18000), (r"weekly|\b7\s?d", 604800), (r"daily", 86400), (r"monthly", 2592000)):
        if re.search(pat, text, re.I): return s
    return None

def label(secs, text, model):
    base = {18000: "5 h", 86400: "day", 604800: "week", 2592000: "month"}.get(secs)
    if not base:
        base = "per min" if re.search("rpm|per minute", text, re.I) else re.sub(r"[^\w $%-]", "", text.replace("_", " "))[:11].strip()
    return f"{base} {model}"[:12] if model else base

def window(text, left, resets, secs, read, now, model=None):
    secs = seconds(secs, text)
    w = {"label": label(secs, text, model), "left": max(0, min(100, round(left))), "resets": resets, "pace": None,
         "secs": secs, "scoped": bool(model), "state": None}
    if resets and resets <= now:
        w["state"] = "reset"                       # the window rolled over after this reading: value unknown
    elif resets and secs:
        # Measured when it was read, so an older reading is not compared with today's clock.
        elapsed = max(0, min(100, 100 * (1 - (resets - read) / secs)))
        w["pace"] = round(100 - left - elapsed)    # + over, - under
    if not w["state"] and now - read > OLD_AFTER: w["state"] = "old"
    return w

def from_cache(e, now):
    read, out = ts(e.get("fetchedAt")) or now, []
    for group in ("quotas", "modelQuotas"):
        for k, q in (e.get(group) or {}).items():
            if q.get("unlimited"): continue
            left = q.get("remainingPercentage")
            if left is None:
                if not q.get("total"): continue
                left = 100 * q["remaining"] / q["total"]
            model = None
            if group == "modelQuotas":
                model = (q.get("claudeQuota") or {}).get("modelDisplayName") or q.get("displayName") or "model"
            out.append(window(f"{k} {q.get('displayName') or ''}" if seconds(None, k) or "rpm" in k else q.get("displayName") or k,
                              left, ts(q.get("resetAt")), q.get("windowSeconds"), read, now, model))
    return out

def from_paseo(r, now):
    read, out = ts(r.get("successfulAt")) or now, []
    for w in r["report"].get("windows", []):
        m = re.match(r"\w+_model_(\w+)", w["id"])
        out.append(window(f"{w['id'].replace('_model', '')} {w['label']}" if seconds(None, w["id"]) else w["label"],
                          w["remainingPct"], ts(w.get("resetsAt")), w.get("durationSeconds"), read, now, m and m[1].capitalize()))
    return out

def plan_name(p):
    """Only known tier words may reach the screen."""
    m = re.search(r"(free|plus|pro|max|team|business|enterprise)(?:[_ ]?(\d+x))?", p or "", re.I)
    return " ".join(x for x in (m[1].capitalize(), m[2]) if x) if m else ""

def same_account(c, r):
    if c["provider"] != r["sourceId"]: return False
    psd = c.get("providerSpecificData") or {}
    rid = r["id"].split(":", 1)[-1]
    if psd.get("workspaceId"): return psd["workspaceId"] == rid
    if psd.get("accountUUID"): return rid == ".".join(x for x in (psd["accountUUID"], psd.get("organizationUUID")) if x)
    return False

def build(connections, caches, reports, weights, now):
    reports = list({r["id"]: r for r in reports}.values())       # both daemons can report one account
    rows, used = [], set()
    for c in sorted(connections, key=lambda c: (c["provider"], c.get("priority") or 99, c["id"])):
        e = caches.get(c["id"]) or {}
        ws, plan = from_cache(e, now), plan_name(e.get("plan"))
        for r in reports:
            if same_account(c, r):
                used.add(r["id"])
                live = from_paseo(r, now)
                if live:           # Paseo reads live; keep OmniRoute only for windows Paseo lacks and that still run
                    have = {w["label"] for w in live}
                    ws = live + [w for w in ws if w["label"] not in have and w["state"] is None]
        rows.append({"provider": c["provider"], "off": not c.get("isActive"), "plan": plan, "windows": ws})
    for r in reports:
        if r["id"] not in used:
            rows.append({"provider": r["sourceId"], "off": False, "plan": plan_name(r["report"].get("planLabel")),
                         "windows": from_paseo(r, now) if r["report"]["status"] == "available" else []})
    count, seen, groups, skipped = {}, {}, {}, 0
    for a in rows: count[a["provider"]] = count.get(a["provider"], 0) + 1
    for a in sorted(rows, key=lambda a: a["provider"]):
        p = a.pop("provider")
        name = NAMES.get(p) or re.sub(r"[^\w -]", "", p)[:12].capitalize()
        seen[p] = seen.get(p, 0) + 1
        a["label"] = f"{name} {seen[p]}" if count[p] > 1 else name
        weight = weights.get(f"{p}/{a['plan'].lower()}", weights.get(p, 1))
        for w in a["windows"]:
            scoped, secs = w.pop("scoped"), w.pop("secs")
            if scoped: continue                     # a sub-limit of a window already counted
            if w["pace"] is None or w["state"] or weight <= 0: skipped += 1; continue
            groups.setdefault((name, secs, w["label"]), []).append((weight, w["left"], w["pace"]))
    out = []
    for (name, _, lab), v in sorted(groups.items()):
        s = sum(x[0] for x in v)
        out.append({"label": f"{name} {lab}", "n": len(v), "left": sum(x[0] * x[1] for x in v) / s, "pace": sum(x[0] * x[2] for x in v) / s})
    total = None
    if out:
        total = {"left": round(sum(g["left"] for g in out) / len(out)), "pace": round(sum(g["pace"] for g in out) / len(out)), "skipped": skipped}
        for g in out: g["left"], g["pace"] = round(g["left"]), round(g["pace"])
    return {"accounts": sorted(rows, key=lambda a: (not a["windows"], a["label"])), "groups": out, "total": total}
