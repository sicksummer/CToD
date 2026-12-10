"""Chinese lunar calendar (农历) with solar terms and traditional festivals, always in Chinese.

Covers 1901-02-19 .. 2100-12-31 (see lunar_data.py); other dates have no lunar date.
"""

from bisect import bisect_right
from datetime import date, timedelta
from typing import Dict, List, NamedTuple, Optional, Tuple

from PySide6.QtCore import QObject, Slot

from .lunar_data import FIRST_YEAR, TERMS, YEARS

LAST_DAY = date(2100, 12, 31)

MONTH_NAMES = ("正月", "二月", "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "冬月", "腊月")
DAY_NAMES = ("初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
             "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
             "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十")
TERM_NAMES = ("小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨", "立夏", "小满", "芒种", "夏至",
              "小暑", "大暑", "立秋", "处暑", "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至")
FESTIVALS = {(1, 1): "春节", (1, 15): "元宵", (5, 5): "端午", (7, 7): "七夕", (8, 15): "中秋",
             (9, 9): "重阳", (12, 8): "腊八"}
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
ZODIAC = "鼠牛虎兔龙蛇马羊猴鸡狗猪"


class LunarDate(NamedTuple):
    year: int  # the Gregorian year its new year's day falls in
    month: int  # 1..12
    day: int  # 1..30
    leap: bool  # a leap month (闰月), following the month of the same number


def _month_starts() -> Tuple[List[int], List[Tuple[int, int, bool]]]:
    """Ordinals of the first day of every lunar month, and (year, month, leap) of each."""
    ordinals, months = [], []
    for index, line in enumerate(YEARS):
        year = FIRST_YEAR + index
        new_year, lengths, leap_after = line.split()
        day = date(year, int(new_year[:2]), int(new_year[2:])).toordinal()
        leap_after = int(leap_after)
        month, leap = 1, False
        for length in lengths:
            ordinals.append(day)
            months.append((year, month, leap))
            day += 30 if length == "1" else 29
            if leap:
                month, leap = month + 1, False
            elif month == leap_after:
                leap = True
            else:
                month += 1
    return ordinals, months


_ORDINALS, _MONTHS = _month_starts()
FIRST_DAY = date.fromordinal(_ORDINALS[0])


def lunar_date(day: date) -> Optional[LunarDate]:
    if not FIRST_DAY <= day <= LAST_DAY:
        return None
    ordinal = day.toordinal()
    index = bisect_right(_ORDINALS, ordinal) - 1
    year, month, leap = _MONTHS[index]
    return LunarDate(year, month, ordinal - _ORDINALS[index] + 1, leap)


def solar_term(day: date) -> str:
    """Name of the solar term (节气) on this day, or ""."""
    index = day.year - FIRST_YEAR
    if not 0 <= index < len(TERMS):
        return ""
    days = TERMS[index]
    for half in (0, 1):
        term = (day.month - 1) * 2 + half
        if int(days[2 * term:2 * term + 2]) == day.day:
            return TERM_NAMES[term]
    return ""


def month_name(lunar: LunarDate) -> str:
    return ("闰" if lunar.leap else "") + MONTH_NAMES[lunar.month - 1]


def festival(day: date, lunar: LunarDate) -> str:
    if lunar.leap:
        return ""
    if lunar.month == 12 and day < LAST_DAY:
        following = lunar_date(day + timedelta(days=1))
        if following is not None and (following.month, following.day) == (1, 1):
            return "除夕"
    return FESTIVALS.get((lunar.month, lunar.day), "")


def day_label(day: date) -> Tuple[str, str]:
    """Short text for a calendar cell and its kind: a festival, else a solar term, else the month
    name on its first day, else the day ("festival" / "term" / "month" / "day"); ("", "") without
    a lunar date."""
    lunar = lunar_date(day)
    if lunar is None:
        return "", ""
    name = festival(day, lunar)
    if name:
        return name, "festival"
    name = solar_term(day)
    if name:
        return name, "term"
    if lunar.day == 1:
        return month_name(lunar), "month"
    return DAY_NAMES[lunar.day - 1], "day"


def full_text(day: date) -> str:
    """E.g. "农历丙午马年十月十六"; "" without a lunar date."""
    lunar = lunar_date(day)
    if lunar is None:
        return ""
    cycle = (lunar.year - 4) % 60
    year = STEMS[cycle % 10] + BRANCHES[cycle % 12] + ZODIAC[cycle % 12]
    return f"农历{year}年{month_name(lunar)}{DAY_NAMES[lunar.day - 1]}"


class LunarCalendar(QObject):
    """Exposed to QML as lunarCalendar; months are 1..12."""

    @Slot(int, int, int, result="QVariantMap")
    def dayLabel(self, year: int, month: int, day: int) -> Dict[str, str]:
        text, kind = day_label(date(year, month, day))
        return {"text": text, "kind": kind}

    @Slot(int, int, int, result=str)
    def fullText(self, year: int, month: int, day: int) -> str:
        return full_text(date(year, month, day))
