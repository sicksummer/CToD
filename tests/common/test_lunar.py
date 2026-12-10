from datetime import date

import pytest

from ctod.common.lunar import FIRST_DAY, LAST_DAY, LunarCalendar, LunarDate, day_label, full_text, lunar_date

# Expected values from the Hong Kong Observatory's conversion tables.


@pytest.mark.parametrize("day, expected", [
    (date(2026, 2, 17), LunarDate(2026, 1, 1, False)),
    (date(2026, 12, 4), LunarDate(2026, 10, 26, False)),
    (date(2025, 7, 25), LunarDate(2025, 6, 1, True)),
    (date(2033, 12, 22), LunarDate(2033, 11, 1, True)),
    (FIRST_DAY, LunarDate(1901, 1, 1, False)),
    (date(1901, 2, 18), None),
    (date(2101, 1, 1), None),
])
def test_lunar_date(day, expected):
    assert lunar_date(day) == expected
    assert LAST_DAY == date(2100, 12, 31) and lunar_date(LAST_DAY) is not None


@pytest.mark.parametrize("day, expected", [
    (date(2026, 2, 16), ("除夕", "festival")),  # 腊月 of 2025 has 29 days
    (date(2026, 2, 17), ("春节", "festival")),
    (date(2026, 3, 3), ("元宵", "festival")),
    (date(2026, 8, 19), ("七夕", "festival")),
    (date(2026, 9, 25), ("中秋", "festival")),
    (date(2026, 12, 22), ("冬至", "term")),
    (date(2026, 1, 5), ("小寒", "term")),
    (date(2026, 12, 9), ("冬月", "month")),
    (date(2025, 7, 25), ("闰六月", "month")),
    (date(2028, 6, 27), ("初五", "day")),  # 端午 is not kept in a leap month (闰五月)
    (date(2026, 12, 4), ("廿六", "day")),
    (date(1900, 1, 1), ("", "")),
])
def test_day_label(day, expected):
    assert day_label(day) == expected


def test_full_text_and_qml_api():
    assert full_text(date(2026, 2, 17)) == "农历丙午马年正月初一"
    assert full_text(date(1984, 2, 2)) == "农历甲子鼠年正月初一"
    assert full_text(date(2033, 12, 22)) == "农历癸丑牛年闰冬月初一"
    assert full_text(date(2101, 1, 1)) == ""
    lunar = LunarCalendar()
    assert lunar.dayLabel(2026, 9, 25) == {"text": "中秋", "kind": "festival"}
    assert lunar.fullText(2026, 12, 4) == "农历丙午马年十月廿六"
