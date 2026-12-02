from __future__ import annotations

import calendar
import re
from typing import Any

import pendulum

MONTH_NAMES = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

# we check days against a leap year, so february 29th is a valid day.
LEAP_YEAR = 2000

MEMBER_REFERENCE = re.compile(r"<@!?(\d+)>|(\d+)")


class ValidationError(Exception): ...


class NotNumericError(ValidationError):
    def __init__(self, value: str) -> None:
        super().__init__(f"{value} is not a number")


class OutOfRangeError(ValidationError):
    def __init__(self, value: int, start: int, stop: int) -> None:
        super().__init__(f"{value} is out of range {start}-{stop}")


def to_ordinal(n: int) -> str:
    if 11 <= n <= 13:  # noqa: PLR2004
        return f"{n}th"

    suffixes = ["th", "st", "nd", "rd", "th"]
    index = min(n % 10, 4)
    return f"{n}{suffixes[index]}"


def format_date(month: int, day: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {to_ordinal(day)}"


def parse_number(value: str) -> int:
    try:
        return int(value)
    except ValueError as ex:
        raise NotNumericError(value) from ex


def get_month(value: str) -> int:
    month = parse_number(value)
    if month not in range(1, 13):
        raise OutOfRangeError(month, 1, 12)
    return month


def get_day(value: str, *, month: int) -> int:
    day = parse_number(value)
    days = days_in_month(LEAP_YEAR, month)
    if not 1 <= day <= days:
        raise OutOfRangeError(day, 1, days)
    return day


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def is_valid_day(month: int, day: int) -> bool:
    if month not in range(1, 13):
        return False
    return 1 <= day <= days_in_month(LEAP_YEAR, month)


def parse_member_id(value: str) -> int | None:
    """Return the member ID from a mention or an ID. For other text, return None."""
    if match := MEMBER_REFERENCE.fullmatch(value.strip()):
        return int(match[1] or match[2])
    return None


def observed_date(month: int, day: int, *, year: int) -> pendulum.Date:
    """Return the date of the meatball day in `year`.

    In a year that is not a leap year, February 29th moves to February 28th.
    """
    return pendulum.date(year, month, min(day, days_in_month(year, month)))


def is_today(meatball_day: dict[str, Any], today: pendulum.Date) -> bool:
    month, day = meatball_day.get("month"), meatball_day.get("day")
    if month is None or day is None or not is_valid_day(month, day):
        return False
    return observed_date(month, day, year=today.year) == today


def next_occurrence(
    month: int | None,
    day: int | None,
    *,
    after: pendulum.Date,
) -> pendulum.Date | None:
    """Return the date of the first meatball day after `after`.

    If the date does not exist, return None. Old data can contain these dates, for
    example February 30th.
    """
    if month is None or day is None or not is_valid_day(month, day):
        return None

    date = observed_date(month, day, year=after.year)
    if date <= after:
        date = observed_date(month, day, year=after.year + 1)
    return date
