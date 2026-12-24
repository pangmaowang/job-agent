"""Work out the dates a question mentions, in Chinese or English, so the model never has to."""

import re
from datetime import date, timedelta

ZH = {c: i for i, c in enumerate("一二三四五六日")} | {"天": 6}
EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
WEEK = r"(?:周|星期|礼拜)"
NUMBER = r"(\d{1,2})"
PATTERN = re.compile(
    "|".join(
        (
            r"(?P<near>大后天|后天|明天|明晚|今天|今晚|昨天|the day after tomorrow|tomorrow|tonight|today|yesterday)",
            rf"(?P<zhday>(?P<zhweek>(?<!一)下下个?|下个?|这个?|本|上个?)?{WEEK}(?P<zhname>[一二三四五六日天]))",
            r"(?P<zhend>(?P<endweek>(?<!一)下下个?|下个?|这个?|本)?周末)",
            rf"(?P<zhwhole>(?P<wholeweek>(?<!一)下下个?|下个?|这个?|本|上个?){WEEK})(?!末)",
            r"\b(?P<enday>(?:(?P<enweek>this|next|last)\s+)?(?P<enname>" + "|".join(EN) + r"))\b",
            r"\b(?P<enwhole>(?P<enwholeweek>this|next)\s+(?P<enunit>weekend|week))\b",
            r"(?P<zhlast>(?P<lastmonth>下个?月|这个?月|本月)?的?(?:月底|最后一天))",
            r"(?P<zhdate>(?:(?P<year>\d{4})\s*年\s*)?(?:(?P<month>\d{1,2})\s*月|(?P<relmonth>下个?月|这个?月|本月))?\s*(?P<day>\d{1,2})\s*[号日])",
            r"\b(?P<endate>(?P<enmonth>"
            + "|".join(MONTHS)
            + r")\s+(?P<enmday>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<enyear>\d{4}))?)\b",
        )
    ),
    re.IGNORECASE,
)
NEAR = {
    "大后天": 3, "后天": 2, "明天": 1, "明晚": 1, "今天": 0, "今晚": 0, "昨天": -1,
    "the day after tomorrow": 2, "tomorrow": 1, "tonight": 0, "today": 0, "yesterday": -1,
}  # fmt: skip


def weeks(word):
    """How many weeks away a Chinese or English week word is; None when it is missing."""
    if not word:
        return None
    word = word.lower()
    if word.startswith("下下"):
        return 2
    if word.startswith("下") or word == "next":
        return 1
    return -1 if word.startswith("上") or word == "last" else 0


def month_start(today, shift):
    n = today.year * 12 + today.month - 1 + shift
    return date(n // 12, n % 12 + 1, 1)


def safe(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def resolve(m, today):
    """(start, end) for one match, or None when it is not a real date."""
    g = m.groupdict()
    monday = today - timedelta(days=today.weekday())
    if g["near"]:
        day = today + timedelta(days=NEAR[g["near"].lower()])
        return day, day
    if g["zhday"] or g["enday"]:
        which = ZH[g["zhname"]] if g["zhday"] else EN.index(g["enname"].lower())
        shift = weeks(g["zhweek"] or g["enweek"])
        day = monday + timedelta(days=which + 7 * (shift or 0))
        if shift is None and day < today:  # a bare weekday means the coming one
            day += timedelta(days=7)
        return day, day
    if g["zhend"] or (g["enwhole"] and g["enunit"].lower() == "weekend"):
        start = monday + timedelta(days=5 + 7 * (weeks(g["endweek"] or g["enwholeweek"]) or 0))
        return start, start + timedelta(days=1)
    if g["zhwhole"] or g["enwhole"]:
        start = monday + timedelta(days=7 * weeks(g["wholeweek"] or g["enwholeweek"]))
        return start, start + timedelta(days=6)
    if g["zhlast"]:
        shift = 1 if (g["lastmonth"] or "").startswith("下") else 0
        day = month_start(today, shift + 1) - timedelta(days=1)
        return day, day
    if g["zhdate"]:
        n = int(g["day"])
        if g["month"]:
            year = int(g["year"] or today.year)
            day = safe(year, int(g["month"]), n)
            if day and not g["year"] and (today - day).days > 60:
                day = safe(year + 1, int(g["month"]), n)
        else:
            shift = 1 if (g["relmonth"] or "").startswith("下") else 0
            if not g["relmonth"] and n < today.day:
                shift = 1
            first = month_start(today, shift)
            day = safe(first.year, first.month, n)
        return (day, day) if day else None
    month = MONTHS.index(g["enmonth"].lower()) + 1
    day = safe(int(g["enyear"] or today.year), month, int(g["enmday"]))
    if day and not g["enyear"] and (today - day).days > 60:
        day = safe(today.year + 1, month, int(g["enmday"]))
    return (day, day) if day else None


def dates_in(ask, today):
    """Lines such as "下周三 = 2026-12-30 (Wed)" for every date expression in the question."""
    lines = []
    for m in PATTERN.finditer(ask):
        span = resolve(m, today)
        if not span:
            continue
        a, b = span
        line = f"{m[0].strip()} = {a} ({a:%a})" + (f" to {b} ({b:%a})" if b != a else "")
        if line not in lines:
            lines.append(line)
    return lines
