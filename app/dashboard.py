"""Numbers for the dashboard. It uses the assistant's lookups, so both always agree."""

from collections import Counter
from datetime import date, timedelta
from math import ceil

from .assistant import STATES

SILENT = 14  # days without news before an application is listed as quiet
DAILY = 45  # up to this many days, one column per day; beyond it, one per week
PLOT = 150  # height of the plot in pixels


def top(value):
    """The smallest clean axis maximum with two to four equal steps, as (maximum, steps)."""
    sizes = [n * 10**k for k in range(5) for n in (1, 2, 5)]
    return min((size * n, n) for size in sizes for n in (2, 3, 4) if size * n >= value)


def columns(days, today):
    """One column per day (or week) from the first application until today."""
    if not days:
        return None
    today = max(today, *days)  # a sender's clock may run ahead
    first, weekly = min(days), (today - min(days)).days >= DAILY
    step = 7 if weekly else 1
    start = first - timedelta(days=first.weekday()) if weekly else first
    slots = [start + timedelta(days=n) for n in range(0, (today - start).days + 1, step)]
    count = Counter((d - start).days // step for d in days)
    high, steps = top(max(count.values()))
    left, slot = 6, 94 / len(slots)  # percent, so the chart follows the page width
    every = ceil(len(slots) / 6)
    bars = []
    for n, day in enumerate(slots):
        size = round(count[n] / high * PLOT)
        bars.append({
            "name": f"{day.month}/{day.day}" + (" 起一周" if weekly else ""),
            "count": count[n],
            "x": round(left + slot * n, 3),
            "middle": round(left + slot * (n + 0.5), 3),
            "slot": round(slot, 3),
            "y": PLOT - size,
            "size": size,
            "tick": n % every == 0,
        })  # fmt: skip
    return {
        "bars": bars,
        "wide": 20 if weekly else 8,
        "unit": "周" if weekly else "天",
        "ticks": [{"value": high * n // steps, "y": PLOT - PLOT * n // steps} for n in range(steps + 1)],
        "plot": PLOT,
    }


def build(desk):
    today = desk.now.date()
    jobs = desk.list_applications()[1]["rows"]
    meetings = desk.list_interviews()[1]["rows"]
    quiet = desk.list_applications(silent_days=SILENT)[1]["rows"]
    for r in quiet:
        r["days"] = (today - date.fromisoformat(r["latest_mail"])).days
    quiet.sort(key=lambda r: -r["days"])
    count = Counter(r["status"] for r in jobs)
    # An answer is anything a person decided: a rejection, a request or an interview.
    answered = sum(any(m["label"] != "receipt" for m in desk.mails.get(a["id"], [])) for a in desk.jobs)
    most = max(count.values(), default=1)
    dated = [date.fromisoformat(r["applied"]) for r in jobs if r["applied"]]
    return {
        "total": len(jobs),
        "answered": answered,
        "rate": round(100 * answered / len(jobs)) if jobs else 0,
        "rejected": count[STATES["rejected"]],
        "coming": sum(m["state"] != "已结束" for m in meetings),
        "quiet": quiet,
        "silent": SILENT,
        "states": [
            {"name": name, "count": count[name], "width": round(88 * count[name] / most, 2)}
            for name in STATES.values()
            if count[name]
        ],
        "chart": columns(dated, today),
        "undated": len(jobs) - len(dated),
        "meetings": meetings,
        "next": next((m for m in meetings if m["state"] == "未开始"), None),
        "jobs": jobs,
        "unlinked": desk.unlinked,
        "doubted": {j["id"]: d for d in desk.doubts for j in d["jobs"]},
        "queued": desk.queued,
    }
