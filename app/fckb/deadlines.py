"""Deadlines under Art. 12(3) GDPR: one month, extendable by two further months.

A month is not 30 days. The deadline ends on the day of the following month with the same
number; if that day does not exist, at the end of that month (Art. 3(2)(c) Regulation 1182/71,
cf. Section 188 BGB). The date the email was sent stands in for its receipt.
"""

import calendar
import datetime

REMINDER_GRACE_DAYS = 14


def add_months(day, months):
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return datetime.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def due(sent_on, extended=False):
    return add_months(sent_on, 3 if extended else 1)


def parse(text):
    try:
        return datetime.date.fromisoformat(str(text))
    except ValueError:
        return None


def today():
    return datetime.date.today()
