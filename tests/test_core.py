import calendar
from datetime import date, timedelta

import pendulum
import pytest

from meatballday.core import (
    ValidationError,
    format_date,
    get_day,
    get_month,
    is_today,
    is_valid_day,
    next_occurrence,
    parse_member_id,
    to_ordinal,
)

VALID_DAYS = [(m, d) for m in range(1, 13) for d in range(1, 32) if is_valid_day(m, d)]

# these windows contain 1900 and 2100, which are not leap years, and 2000, which is a
# leap year. also added is some years around now (2026).
BRUTE_FORCE_WINDOWS = [(1899, 1901), (1999, 2001), (2025, 2029), (2099, 2101)]


def _is_valid_date(month: int, day: int) -> bool:
    try:
        date(2000, month, day)
    except ValueError:
        return False
    return True


def _next_dates(start: date, end: date) -> dict[date, dict[tuple[int, int], date]]:
    """Return the next date of each month and day, for each day in the range."""
    table: dict[date, dict[tuple[int, int], date]] = {}
    upcoming: dict[tuple[int, int], date] = {}
    day = end
    while day >= start:
        table[day] = dict(upcoming)
        upcoming[(day.month, day.day)] = day
        # in a year that is not a leap year, the meatball day for february 29th is on
        # the 28th.
        if (day.month, day.day) == (2, 28) and not calendar.isleap(day.year):
            upcoming[(2, 29)] = day
        day -= timedelta(days=1)
    return table


def _pdate(day: date) -> pendulum.Date:
    return pendulum.date(day.year, day.month, day.day)


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (1, "1st"),
        (2, "2nd"),
        (3, "3rd"),
        (4, "4th"),
        (10, "10th"),
        (11, "11th"),
        (12, "12th"),
        (13, "13th"),
        (14, "14th"),
        (20, "20th"),
        (21, "21st"),
        (22, "22nd"),
        (23, "23rd"),
        (29, "29th"),
        (30, "30th"),
        (31, "31st"),
    ],
)
def test_ordinal(n: int, expected: str) -> None:
    assert to_ordinal(n) == expected


def test_format_date_names_month() -> None:
    assert format_date(1, 1) == "January 1st"
    assert format_date(2, 29) == "February 29th"
    assert format_date(12, 22) == "December 22nd"


def test_valid_day_matches_stdlib() -> None:
    for month in range(-3, 16):
        for day in range(-3, 35):
            assert is_valid_day(month, day) == _is_valid_date(month, day), (month, day)


def test_valid_day_count() -> None:
    assert len(VALID_DAYS) == 366


@pytest.mark.parametrize(
    ("month", "day", "expected"),
    [
        ("1", "31", (1, 31)),
        ("2", "29", (2, 29)),
        ("4", "30", (4, 30)),
        ("12", "31", (12, 31)),
        ("02", "09", (2, 9)),
        (" 3", "4 ", (3, 4)),
    ],
)
def test_parse_valid_input(month: str, day: str, expected: tuple[int, int]) -> None:
    parsed_month = get_month(month)
    assert (parsed_month, get_day(day, month=parsed_month)) == expected


@pytest.mark.parametrize(
    ("month", "day", "message"),
    [
        ("2", "30", "30 is out of range 1-29"),
        ("4", "31", "31 is out of range 1-30"),
        ("1", "32", "32 is out of range 1-31"),
        ("1", "0", "0 is out of range 1-31"),
        ("13", "1", "13 is out of range 1-12"),
        ("0", "1", "0 is out of range 1-12"),
        ("-1", "1", "-1 is out of range 1-12"),
        ("x", "1", "x is not a number"),
        ("1", "y", "y is not a number"),
        ("1", "", " is not a number"),
    ],
)
def test_parse_invalid_input(month: str, day: str, message: str) -> None:
    with pytest.raises(ValidationError) as ex:
        get_day(day, month=get_month(month))
    assert str(ex.value) == message


def test_get_day_agrees_with_is_valid_day() -> None:
    for month in range(1, 13):
        for day in range(33):
            try:
                get_day(str(day), month=month)
            except ValidationError:
                accepted = False
            else:
                accepted = True
            assert accepted == is_valid_day(month, day), (month, day)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("<@123>", 123),
        ("<@!45>", 45),
        ("67", 67),
        (" 89 ", 89),
        ("Grandma", None),
        ("<@x>", None),
        ("12a", None),
        ("<@123", None),
        ("<#123>", None),
        ("<@&123>", None),
        ("", None),
    ],
)
def test_member_id(value: str, expected: int | None) -> None:
    assert parse_member_id(value) == expected


def test_is_today_compares_month_and_day() -> None:
    today = pendulum.date(2026, 12, 2)
    assert is_today({"month": 12, "day": 2}, today)
    assert is_today({"month": 12, "day": 2, "announced": True}, today)
    assert not is_today({"month": 12, "day": 3}, today)
    assert not is_today({"month": 11, "day": 2}, today)
    assert not is_today({}, today)


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2027, 2, 28), True),
        (date(2027, 3, 1), False),
        (date(2028, 2, 28), False),
        (date(2028, 2, 29), True),
        (date(1900, 2, 28), True),
        (date(2000, 2, 28), False),
    ],
)
def test_is_today_leap_day(today: date, *, expected: bool) -> None:
    assert is_today({"month": 2, "day": 29}, _pdate(today)) == expected


def test_is_today_ignores_impossible_days() -> None:
    assert not is_today({"month": 2, "day": 30}, pendulum.date(2028, 2, 29))
    assert not is_today({"month": 13, "day": 1}, pendulum.date(2028, 1, 1))


@pytest.mark.parametrize(("first", "last"), BRUTE_FORCE_WINDOWS)
def test_next_occurrence_matches_brute_force(first: int, last: int) -> None:
    table = _next_dates(date(first, 1, 1), date(last + 10, 12, 31))
    day = date(first, 1, 1)
    while day <= date(last, 12, 31):
        after = _pdate(day)
        for month, month_day in VALID_DAYS:
            assert (
                next_occurrence(month, month_day, after=after)
                == (table[day][(month, month_day)])
            ), (month, month_day, day)
        day += timedelta(days=1)


@pytest.mark.parametrize(
    ("month", "day", "after", "expected"),
    [
        (2, 29, date(1896, 2, 29), date(1897, 2, 28)),
        (2, 29, date(1899, 3, 1), date(1900, 2, 28)),
        (2, 29, date(1999, 3, 1), date(2000, 2, 29)),
        (2, 29, date(2027, 2, 27), date(2027, 2, 28)),
        (2, 29, date(2027, 2, 28), date(2028, 2, 29)),
        (2, 29, date(2028, 2, 28), date(2028, 2, 29)),
        (2, 29, date(2028, 2, 29), date(2029, 2, 28)),
        (2, 28, date(2028, 2, 27), date(2028, 2, 28)),
        (12, 31, date(2026, 12, 31), date(2027, 12, 31)),
        (1, 1, date(2026, 12, 31), date(2027, 1, 1)),
        (12, 2, date(2026, 12, 1), date(2026, 12, 2)),
        (12, 2, date(2026, 12, 2), date(2027, 12, 2)),
    ],
)
def test_next_occurrence_edge_cases(
    month: int,
    day: int,
    after: date,
    expected: date,
) -> None:
    assert next_occurrence(month, day, after=_pdate(after)) == expected


@pytest.mark.parametrize(
    ("month", "day"),
    [
        (2, 30),
        (2, 31),
        (4, 31),
        (6, 31),
        (9, 31),
        (11, 31),
        (13, 1),
        (0, 1),
        (1, 0),
        (1, 32),
        (-1, 5),
        (None, 1),
        (1, None),
        (None, None),
    ],
)
def test_next_occurrence_of_invalid_day(month: int | None, day: int | None) -> None:
    assert next_occurrence(month, day, after=pendulum.date(2026, 12, 2)) is None
