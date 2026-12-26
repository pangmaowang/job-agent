"""Read the calendar file (.ics) that comes with an interview mail.

No model and no guessing: a time without a zone we know is left out, for the user to check.
Only the fields below are kept. The description stays in the mail; it often holds passwords.
"""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

LIMIT = 1 << 18  # bytes; a real invitation is a few KB
# Outlook writes Windows names. ponytail: common ones only, any other name is left for the user to check.
WINDOWS = {
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix",
    "Pacific Standard Time": "America/Los_Angeles",
    "Alaskan Standard Time": "America/Anchorage",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris",
    "Central European Standard Time": "Europe/Warsaw",
    "India Standard Time": "Asia/Kolkata",
    "China Standard Time": "Asia/Shanghai",
    "Singapore Standard Time": "Asia/Singapore",
    "Tokyo Standard Time": "Asia/Tokyo",
}
LINE = re.compile(r'([\w-]+)((?:;[^;:"=]+=(?:"[^"]*"|[^;:"]*))*):(.*)')


def moment(params, value):
    """The instant in UTC, or None for a whole day, a missing or unknown zone, or an unclear hour."""
    value = value.strip()
    if not re.fullmatch(r"20\d{6}T\d{6}Z?", value):
        return None
    zone = re.search(r';TZID="?([^";]+)', params, re.IGNORECASE)
    name = "UTC" if value.endswith("Z") else zone[1].strip() if zone else ""
    try:
        wall = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(WINDOWS.get(name, name)))
    except (KeyError, ValueError, OSError):
        return None
    # A clock change skips or repeats this hour.
    if wall.utcoffset() != wall.replace(fold=1).utcoffset():
        return None
    return wall.astimezone(UTC)


def events(text):
    """Every event of one file as (cancelled, uid, start, minutes, title)."""
    found, inside, event, method = [], [], {}, ""
    for line in re.split(r"\r?\n", re.sub(r"\r?\n[ \t]", "", text)):
        if not (m := LINE.match(line)):
            continue
        name, params, value = m[1].upper(), m[2], m[3].strip()
        if name == "BEGIN":
            inside.append(value.upper())
            if inside[-1] == "VEVENT":
                event = {}
        elif name == "END":
            if inside and inside.pop() == "VEVENT":
                start, end = (moment(*event.get(k, ("", ""))) for k in ("DTSTART", "DTEND"))
                minutes = int((end - start).total_seconds() // 60) if start and end else 0
                found.append(
                    (
                        method == "CANCEL" or event.get("STATUS", ("", ""))[1].upper() == "CANCELLED",
                        event.get("UID", ("", ""))[1],
                        start and start.isoformat(),
                        minutes if 0 < minutes <= 480 else None,
                        event.get("SUMMARY", ("", ""))[1][:200],
                    )
                )
        elif name == "METHOD":
            method = value.upper()
        elif inside and inside[-1] == "VEVENT":  # not the alarm or time zone blocks, which reuse these names
            event[name] = (params, value)
    # Somebody's answer to an invitation arranges nothing.
    return [] if method in ("REPLY", "COUNTER", "DECLINECOUNTER", "REFRESH") else found


def summarize(found):
    """One mail, one interview. Several different events leave the time open, for the user to choose."""
    found = [e for e in found if not e[0]] or found  # the new event counts, not the one it replaces
    if not found:
        return None
    cancelled, uid, start, minutes, title = found[0]
    if len({e[1:3] for e in found}) > 1:
        uid, start, minutes = "", None, None
    return {"cancelled": cancelled, "uid": uid, "start": start, "minutes": minutes, "title": title}
