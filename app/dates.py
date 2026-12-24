"""Extract dated expressions without inventing wall times or timezone offsets."""

import calendar
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

MONTHS = {
    name.lower(): i for names in (calendar.month_name, calendar.month_abbr) for i, name in enumerate(names) if name
}
ZONES = {
    "America/New_York": "et est edt eastern 东部 美东",
    "America/Los_Angeles": "pt pst pdt pacific 太平洋 美西",
    "America/Chicago": "ct central 中部",
    "America/Denver": "mt mountain 山地",
    "Asia/Shanghai": "北京时间",
    "UTC": "utc gmt",
}
PATTERN = re.compile(
    r"(?:(?P<month>\b(?:" + "|".join(MONTHS) + r"))\.?\s+(?P<day>\d{1,2})(?:th|nd|rd|st)?(?:,?\s+(?P<year>\d{4}))?"
    r"|(?:(?P<y>\d{4})\s*[-/年]\s*)?(?P<m>\d{1,2})\s*[-/月]\s*(?P<d>\d{1,2})\s*日?"
    r"|(?P<relative>today|tomorrow|今天|明天|后天))"
    # Optional weekday and calendar separator, as Chinese calendar invites write them.
    r"(?:(?:\s*[(（]?\s*(?:星期|周)[一二三四五六日天]\s*[)）]?)?(?:\s*[⋅·])?"
    r"(?:,?\s*(?:at\s+|T|[-–]\s*)?)(?P<part>上午|下午|中午|晚上)?\s*(?P<clock>noon|\d{1,2}(?::\d\d|\s*点(?:\d+分)?)?)(?:\s*(?P<ampm>am|pm))?"
    # Calendar invites: "4:00 PM - 5:00 PM (EST)"; the slot starts at the first clock.
    r"(?:\s*[-–]\s*(?:上午|下午|中午|晚上)?\s*\d{1,2}(?::\d\d|\s*点(?:\d+分)?)?\s*(?:am|pm)?)?"
    r"(?:\s*[(（]?\s*(?:北美|美国)?(?P<zone>eastern|pacific|central|mountain|[ep][sd]t|[epcm]t|utc|gmt|北京时间|美东|美西|东部|太平洋|中部|山地)(?: time|(?:标准|夏令)?时间)?[)）]?)?)?",
    re.IGNORECASE,
)


def dates(text, received, tz):
    local = ZoneInfo(tz)
    base = datetime.fromisoformat(received).astimezone(local)
    result = []
    for match in PATTERN.finditer(text):
        p = match.groupdict()
        row = {
            "raw": match[0].strip(),
            "zone": p["zone"],
            "utc": None,
            "at": None,
            "date": None,
            "position": match.start(),
        }
        result.append(row)
        try:
            if p["relative"]:
                day = base.date() + timedelta(days={"today": 0, "今天": 0, "后天": 2}.get(p["relative"].lower(), 1))
            else:
                year = p["year"] or p["y"]
                month = MONTHS[p["month"].lower()] if p["month"] else int(p["m"])
                day = base.date().replace(
                    year=int(year or base.year),
                    month=month,
                    day=int(p["day"] or p["d"]),
                )
                if not year and (base.date() - day).days > 180:
                    day = day.replace(year=day.year + 1)
            row["date"] = str(day)
            if not p["clock"]:
                continue
            z = (p["zone"] or "").lower()
            zone = next((ZoneInfo(k) for k, v in ZONES.items() if z in v.split()), None)
            if not zone:
                continue
            clock = p["clock"].lower().replace("noon", "12:00").replace("点", ":").replace("分", "")
            h, _, minute = clock.partition(":")
            h = int(h)
            half = (p["ampm"] or p["part"] or "").lower()
            if half:
                if not 1 <= h <= 12:
                    continue
                h = h % 12 + 12 * (half in ("pm", "下午", "晚上"))
            wall = datetime(day.year, day.month, day.day, h, int(minute or 0), tzinfo=zone)
            if wall.utcoffset() != wall.replace(fold=1).utcoffset():
                continue
            if z in ("est", "edt", "pst", "pdt") and wall.tzname().lower() != z:
                continue
            row.update(
                utc=wall.astimezone(UTC).isoformat(),
                at=wall.astimezone(local).isoformat(),
            )
        except ValueError:
            continue
    return result + relative(text, base)


# One end of a clock range. The half of the day is required on both ends, so a
# year or an ISO date next to the range is never read as an hour.
CLOCK = (
    r"(?:(上午|下午|中午|晚上)\s*(\d{1,2})(?::(\d\d)|\s*点(?:(\d{1,2})分)?)?"
    r"|(?<![\d:])(\d{1,2})(?::(\d\d))?\s*([ap]m)\b)"
)
SPAN = re.compile(CLOCK + r"\s*[-–]\s*" + CLOCK, re.IGNORECASE)


def span_minutes(raw):
    """Length of a clock range such as "4:00 PM - 5:00 PM", in English or Chinese."""
    found = [m.groups() for m in SPAN.finditer(raw)]
    if len(found) != 1:
        return None
    ends = []
    for part, cn_hour, colon, cn_minute, hour, minute, ampm in (found[0][:7], found[0][7:]):
        half = (ampm or part).lower()
        h, m = int(hour or cn_hour), int(minute or colon or cn_minute or 0)
        if not 1 <= h <= 12 or m > 59:
            return None
        late = half in ("pm", "下午", "晚上") or half == "中午" and h != 11
        ends.append((h % 12 + 12 * late) * 60 + m)
    length = ends[1] - ends[0]
    return length if 0 < length <= 480 else None


NUMBERS = {
    w: i
    for i, w in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
        ]
    )
}
NUMBERS.update({"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10})
RELATIVE = re.compile(
    r"\b(?:within|in the next)\s+(?:(?P<word>[a-z]+)\s*(?:\((?P<paren>\d{1,2})\)\s*)?|(?P<num>\d{1,2})\s+)"
    r"(?P<kind>business\s+|working\s+|calendar\s+)?(?P<unit>days?|hours?)\b"
    r"|(?P<cn>\d{1,2}|[一两二三四五六七八九十])\s*(?:个)?(?P<cnkind>工作日|自然日|天|小时)内",
    re.IGNORECASE,
)


def us_holidays(year):
    """US federal holidays (observed dates)."""

    def nth(month, weekday, n):
        d = datetime(year, month, 1).date()
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)

    def last(month, weekday):
        d = datetime(year, month + 1, 1).date() - timedelta(days=1)
        return d - timedelta(days=(d.weekday() - weekday) % 7)

    fixed = []
    for m, day in ((1, 1), (6, 19), (7, 4), (11, 11), (12, 25)):
        d = datetime(year, m, day).date()
        fixed.append(d + timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0)))
    return set(fixed) | {nth(1, 0, 3), nth(2, 0, 3), last(5, 0), nth(9, 0, 1), nth(10, 0, 2), nth(11, 3, 4)}


def relative(text, base):
    """'within 3 business days' -> end of that day, counted from the mail's local date.

    Business days skip weekends. A federal holiday inside the window is not
    guessed away; the row is flagged so the caller asks the user to confirm.
    """
    out = []
    for m in RELATIVE.finditer(text):
        p = m.groupdict()
        raw = p["paren"] or p["num"] or p["cn"] or (p["word"] or "").lower()
        n = int(raw) if raw.isdigit() else NUMBERS.get(raw)
        if not n or n > 60:
            continue
        unit = (p["unit"] or p["cnkind"] or "").lower()
        business = bool(re.match(r"business|working", p["kind"] or "", re.IGNORECASE)) or unit == "工作日"
        row = {
            "raw": m[0].strip(),
            "zone": None,
            "utc": None,
            "at": None,
            "date": None,
            "position": m.start(),
            "relative": True,
            "holiday": False,
        }
        if unit.startswith("hour") or unit == "小时":
            at = base + timedelta(hours=n)
        else:
            day, left = base.date(), n
            holidays = us_holidays(day.year) | us_holidays(day.year + 1)
            while left:
                day += timedelta(days=1)
                if business and (day.weekday() >= 5 or day in holidays):
                    row["holiday"] |= day in holidays
                    continue
                row["holiday"] |= day in holidays
                left -= 1
            at = base.replace(year=day.year, month=day.month, day=day.day, hour=23, minute=59, second=0, microsecond=0)
        row.update(date=str(at.date()), at=at.isoformat(), utc=at.astimezone(UTC).isoformat())
        out.append(row)
    return out
