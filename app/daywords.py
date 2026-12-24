"""Work out the dates a question mentions, in Chinese or English, so the model never has to."""

import re
from datetime import date, timedelta

ZH = {c: i for i, c in enumerate("一二三四五六日")} | {"天": 6}
EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
ZHMONTH = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")
ORDER = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": 5} | {c: n for n, c in enumerate("一二三四", 1)}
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
            r"\b(?P<enwhole>(?P<enwholeweek>this|next|last)\s+(?P<enunit>weekend|week))\b"
            rf"(?!\s+(?:of|in)\s+{MONTH}\b)",
            r"(?P<zhlast>(?P<lastmonth>下个?月|这个?月|本月)?的?(?:月底|最后一天))",
            r"(?P<zhdate>(?:(?P<year>\d{4})\s*年\s*)?(?:(?P<month>\d{1,2})\s*月|(?P<relmonth>下个?月|这个?月|本月))?\s*(?P<day>\d{1,2})\s*[号日])",
            rf"\b(?P<endate>(?P<enmonth>{MONTH})\.?"
            r"\s+(?P<enmday>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<enyear>\d{4}))?)\b",
            # A whole month or a part of one. "May" alone is too often the verb, so English needs a word before it.
            r"(?P<zhspan>(?:(?P<spanyear>\d{4})\s*年\s*)?(?:(?P<spanmonth>\d{1,2}|十[一二]?|(?<!十)[一二三四五六七八九])\s*月"
            r"|(?P<spanrel>下个?|这个?|本|上个?)月)份?的?(?P<zhpart>上旬|中旬|下旬|初|底|最后一天|第[一二三四][周个](?:星期|礼拜)?)?)",
            r"\b(?P<enspan>(?:(?P<enorder>first|second|third|fourth|last)\s+week\s+(?:of|in)|(?P<enpart>early|mid|late)"
            r"|in|of|during|since|from|for|until|before|after|by)[\s-]+"
            rf"(?P<enspanmonth>{MONTH})(?:,?\s+(?P<enspanyear>\d{{4}}))?)\b(?!\.?\s+\d)",
            r"\b(?P<enrel>(?P<enrelword>this|next|last)\s+month)\b",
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


def month_near(today, month, year=None):
    """The first of that month. Without a year: the latest one that starts at most four months ahead."""
    if year:
        return safe(int(year), month, 1)
    return max(
        d for y in (-1, 0, 1) if (d := safe(today.year + y, month, 1)) and d <= today + timedelta(days=120)
    )  # fmt: skip


def part_of(first, order=None, part=None):
    """(start, end) of the month that starts on first, or of the asked part of it."""
    end = month_start(first, 1) - timedelta(days=1)
    if order == 5:
        return end - timedelta(days=6), end
    if order:
        return first + timedelta(days=7 * order - 7), first + timedelta(days=7 * order - 1)
    if part in ("底", "最后一天"):
        return end, end
    if part in ("初", "上旬", "early"):
        return first, first.replace(day=10)
    if part in ("中旬", "mid"):
        return first.replace(day=11), first.replace(day=20)
    return first.replace(day=21) if part in ("下旬", "late") else first, end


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
    if g["zhspan"]:
        if g["spanrel"]:
            first = month_start(today, weeks(g["spanrel"]))
        else:
            n = g["spanmonth"]
            n = int(n) if n.isdigit() else ZHMONTH.index(n) + 1
            first = month_near(today, n, g["spanyear"]) if 1 <= n <= 12 else None
        part = g["zhpart"] or ""
        return first and part_of(first, ORDER[part[1]] if part.startswith("第") else None, part)
    if g["enspan"]:
        first = month_near(today, MONTHS.index(g["enspanmonth"][:3].lower()) + 1, g["enspanyear"])
        return part_of(first, ORDER.get((g["enorder"] or "").lower()), (g["enpart"] or "").lower())
    if g["enrel"]:
        return part_of(month_start(today, weeks(g["enrelword"])))
    month = MONTHS.index(g["enmonth"][:3].lower()) + 1
    day = safe(int(g["enyear"] or today.year), month, int(g["enmday"]))
    if day and not g["enyear"] and (today - day).days > 60:
        day = safe(today.year + 1, month, int(g["enmday"]))
    return (day, day) if day else None


def dates_in(ask, today):
    """Lines such as "next Wednesday = 2026-12-30 (Wed)" for every date expression in the question."""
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
