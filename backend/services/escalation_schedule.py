"""When an escalation is due.

The background worker polls often. Each escalation runs only after its
minimum interval and only when a new cron minute has opened since the
last run. A manual run does not use this check.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_field(expr: str, low: int, high: int):
    spans = []
    for part in expr.split(","):
        piece = part.strip()
        if not piece:
            continue
        step = 1
        if "/" in piece:
            base, step_text = piece.split("/", 1)
            step = int(step_text)
            if step < 1:
                raise ValueError("cron step must be at least 1")
        else:
            base = piece
        if base == "*":
            start, end = low, high
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(base)
        if start < low or end > high or start > end:
            raise ValueError(f"cron value {piece} is outside {low}-{high}")
        spans.append((start, end, step))
    if not spans:
        raise ValueError("cron field is empty")
    return spans


def _field_matches(expr: str, value: int, low: int, high: int) -> bool:
    for start, end, step in _parse_field(expr, low, high):
        if start <= value <= end and (value - start) % step == 0:
            return True
    return False


def validate_cron(expr: str) -> str:
    """Reject anything other than a 5-field numeric cron expression."""
    text = (expr or "").strip()
    fields = text.split()
    if len(fields) != 5:
        raise ValueError(
            "schedule_cron must be 5 fields: minute hour day month weekday. "
            "Use * * * * * for every minute or */5 * * * * for every 5 minutes."
        )
    ranges = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
    for field, (low, high) in zip(fields, ranges):
        _parse_field(field, low, high)
    return text


def cron_matches(expr: str, moment: datetime) -> bool:
    minute, hour, day, month, weekday = validate_cron(expr).split()
    moment = _as_utc(moment)
    # Cron weekday is 0 or 7 for Sunday. Python Monday is 0.
    cron_weekday = (moment.weekday() + 1) % 7
    weekday_ok = _field_matches(weekday, cron_weekday, 0, 7) or (
        cron_weekday == 0 and _field_matches(weekday, 7, 0, 7)
    )
    day_ok = _field_matches(day, moment.day, 1, 31)
    if day != "*" and weekday != "*":
        day_ok = day_ok or weekday_ok
    else:
        day_ok = day_ok and weekday_ok
    return (
        _field_matches(minute, moment.minute, 0, 59)
        and _field_matches(hour, moment.hour, 0, 23)
        and _field_matches(month, moment.month, 1, 12)
        and day_ok
    )


def escalation_is_due(
    schedule_cron: Optional[str],
    check_interval_seconds: Optional[int],
    last_run_at: Optional[datetime],
    now: datetime,
) -> bool:
    """True when this escalation should run on this poll."""
    now = _as_utc(now)
    last = _as_utc(last_run_at)
    if last is None:
        return True
    interval = check_interval_seconds or 5
    if (now - last).total_seconds() < interval:
        return False
    cron = (schedule_cron or "* * * * *").strip()
    try:
        validate_cron(cron)
    except ValueError:
        return True
    cursor = (last + timedelta(minutes=1)).replace(second=0, microsecond=0)
    end = now.replace(second=0, microsecond=0)
    if cursor > end:
        return False
    if end - cursor > timedelta(days=366):
        cursor = end - timedelta(days=366)
    while cursor <= end:
        if cron_matches(cron, cursor):
            return True
        cursor += timedelta(minutes=1)
    return False


def next_escalation_run(
    schedule_cron: Optional[str],
    check_interval_seconds: Optional[int],
    last_run_at: Optional[datetime],
    now: datetime,
) -> Optional[datetime]:
    """Next time the worker will run this escalation."""
    now = _as_utc(now)
    last = _as_utc(last_run_at)
    if last is None:
        return now
    interval = check_interval_seconds or 5
    earliest = last + timedelta(seconds=interval)
    if earliest < now:
        earliest = now
    cron = (schedule_cron or "* * * * *").strip()
    try:
        validate_cron(cron)
    except ValueError:
        return earliest
    cursor = earliest.replace(second=0, microsecond=0)
    if cursor < earliest:
        cursor += timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        if cron_matches(cron, cursor):
            return cursor
        cursor += timedelta(minutes=1)
    return None
