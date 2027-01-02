"""Short record numbers: the setting of each record type, the next number, and finding a record by it."""

import re
from string import ascii_uppercase
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Optional

from sqlalchemy import String, cast, func, insert, text, update
from sqlalchemy.orm import Session

from backend.models.base import generate_uuid, utc_now
from backend.models.entities import DynamicEntity, DynamicEntityEvent
from backend.models.entity_type import EntityTypeDefinition
from backend.models.record_number import RecordNumberSeries

FIRST_NUMBER = 1001
LARGEST_NUMBER = 999_999_999
NUMBERED_EVENT = "RECORD_NUMBERED"
BATCH = 500
LONG_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class RecordNumberError(Exception):
    """The setting cannot be saved. The message is shown to the person."""


class RecordNumber(NamedTuple):
    number: str  # e.g. 'WO-1001'
    seq: int  # e.g. 1001


def _key(entity_type: str) -> str:
    return entity_type.strip().lower()


def take_next_number(db: Session, entity_type: str) -> Optional[RecordNumber]:
    """Take the next number of a record type, or None when that type is not numbered.

    The database adds one and returns the result in a single statement, and holds the
    counter until the caller commits or rolls back. Two people who save together
    therefore get different numbers, and a save that fails gives its number back.
    """
    row = db.execute(
        update(RecordNumberSeries)
        .where(RecordNumberSeries.entity_type == _key(entity_type))
        .values(last_number=RecordNumberSeries.last_number + 1)
        .returning(RecordNumberSeries.prefix, RecordNumberSeries.last_number)
    ).first()
    if row is None:
        return None
    return RecordNumber(number=f"{row.prefix}{row.last_number}", seq=row.last_number)


def find_by_number(db: Session, typed: str) -> List[DynamicEntity]:
    """The records a person means by 'WO-1001', 'wo 1001', or '1001', or by the long ID.

    Only a number without its prefix can match more than one record, one in each record type.
    """
    typed = typed.strip()
    by_long_id = db.get(DynamicEntity, typed.lower()) if typed else None
    if by_long_id:
        return [by_long_id]

    # Prefixes hold no digits, so the number is whatever follows the letters
    parts = re.fullmatch(r"([A-Z]*)([0-9]{1,9})", re.sub(r"[^A-Z0-9]", "", typed.upper()))
    if not parts:
        return []
    letters, seq = parts[1], int(parts[2])
    query = db.query(DynamicEntity).filter(DynamicEntity.record_seq == seq)
    if letters:
        query = query.filter(func.replace(DynamicEntity.record_number, "-", "") == f"{letters}{seq}")
    return query.all()


def numbers_of(db: Session, record_ids: Iterable[Optional[str]]) -> Dict[str, str]:
    """The short ID of each of these records that has one, by long ID."""
    wanted = {record_id for record_id in record_ids if record_id}
    if not wanted:
        return {}
    rows = db.query(DynamicEntity.id, DynamicEntity.record_number).filter(
        DynamicEntity.id.in_(wanted), DynamicEntity.record_number.isnot(None)
    )
    return {row.id: row.record_number for row in rows}


def number_of(db: Session, record_id: Optional[str]) -> Optional[str]:
    return numbers_of(db, [record_id]).get(record_id)


def linked_numbers(db: Session, records: Iterable[DynamicEntity]) -> Dict[str, str]:
    """The short IDs of the records that these records point at, by long ID.

    A link is stored as the long ID, so a screen needs this to show the short one.
    """
    linked = set()
    for record in records:
        for value in (record.custom_fields or {}).values():
            # A picture is stored as a very long text and never holds a link
            if isinstance(value, (str, list)) and len(value) <= 10_000:
                linked.update(LONG_ID.findall(str(value)))
    return numbers_of(db, linked)


def _clean_prefix(value: str) -> str:
    """Letters and dashes only, so the number always starts at the first digit."""
    prefix = (value or "").strip().upper()
    if len(prefix) > 20 or not re.fullmatch(r"[A-Z]+(-[A-Z]+)*-?", prefix):
        raise RecordNumberError("A prefix is up to 20 letters and dashes, and starts with a letter. For example, WO-.")
    return prefix


def _prefix_owner(db: Session, entity_type: str, prefix: str) -> Optional[str]:
    """Another record type that uses this prefix now, or has records numbered with it.

    Dashes are ignored because people can leave them out when they search.
    """
    letters = prefix.replace("-", "")
    for series in db.query(RecordNumberSeries).filter(RecordNumberSeries.entity_type != entity_type):
        if series.prefix.replace("-", "") == letters:
            return series.entity_type
    row = (
        db.query(DynamicEntity.entity_type)
        .filter(
            DynamicEntity.entity_type != entity_type,
            DynamicEntity.record_seq.isnot(None),
            func.replace(DynamicEntity.record_number, "-", "") == letters + cast(DynamicEntity.record_seq, String),
        )
        .first()
    )
    return row[0] if row else None


def _prefix_ideas(display_name: str) -> Iterator[str]:
    """'PM Schedule' gives PM, 'Permit to Work' gives PTW, and 'Incident' gives INC."""
    words = re.findall(r"[A-Za-z]+", display_name)
    letters = "".join(words).upper()[:12] or "REC"
    if not display_name.isupper():
        yield from (word for word in words if word.isupper() and 2 <= len(word) <= 5)
    if len(words) > 1:
        yield "".join(word[0] for word in words).upper()[:6]
    for size in range(min(3, len(letters)), len(letters) + 1):
        yield letters[:size]
    for extra in ascii_uppercase:
        yield letters + extra


def _suggest_prefix(db: Session, entity_type: str, display_name: str) -> str:
    ideas = (f"{idea}-" for idea in _prefix_ideas(display_name))
    return next((idea for idea in ideas if not _prefix_owner(db, entity_type, idea)), "")


def numbering_state(db: Session, entity_type: str, display_name: str) -> Dict[str, Any]:
    """What the Record number setting shows. While it is off, the prefix is a suggestion."""
    key = _key(entity_type)
    series = db.get(RecordNumberSeries, key)
    waiting = db.query(DynamicEntity).filter(DynamicEntity.entity_type == key, DynamicEntity.record_number.is_(None)).count()
    return {
        "enabled": series is not None,
        "prefix": series.prefix if series else _suggest_prefix(db, key, display_name),
        "next_number": series.last_number + 1 if series else FIRST_NUMBER,
        "records_without_number": waiting,
    }


def save_numbering(db: Session, entity_type: str, prefix: str, next_number: Optional[int] = None) -> int:
    """Turn numbering on, or change it, then number every record that has none.

    A number that was given never changes, so a new prefix applies to later records only.
    Without a next number the count carries on, or starts at FIRST_NUMBER.
    Returns how many records were numbered. The caller commits.
    """
    key = _key(entity_type)
    prefix = _clean_prefix(prefix)
    if next_number is not None and not 1 <= next_number <= LARGEST_NUMBER:
        raise RecordNumberError(f"The next number must be between 1 and {LARGEST_NUMBER}.")
    owner = _prefix_owner(db, key, prefix)
    if owner:
        definition = db.get(EntityTypeDefinition, owner)
        name = definition.display_name if definition else owner
        raise RecordNumberError(f"The prefix {prefix} already belongs to {name}. Each record type needs its own prefix.")

    # Every new record touches the counter table first, so locking it lets the ones being
    # saved finish, and makes later ones wait until the older records are numbered.
    # SQLite needs nothing here, because it allows only one writer at a time.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("LOCK TABLE record_number_series IN SHARE ROW EXCLUSIVE MODE"))
    series = db.query(RecordNumberSeries).filter(RecordNumberSeries.entity_type == key).populate_existing().first()
    if series is None:
        series = RecordNumberSeries(entity_type=key, last_number=FIRST_NUMBER - 1)
        db.add(series)
    elif next_number is not None and next_number <= series.last_number:
        raise RecordNumberError(f"Number {series.last_number} is already used, so the next number must be higher.")
    series.prefix = prefix
    if next_number is not None:
        series.last_number = next_number - 1
    db.flush()
    return _number_older_records(db, series)


def start_numbering(db: Session, entity_type: str, display_name: str, prefix: str = "", next_number: Optional[int] = None) -> None:
    """Turn numbering on for a new record type, with a suggested prefix unless one was chosen."""
    prefix = (prefix or "").strip() or _suggest_prefix(db, _key(entity_type), display_name)
    if prefix:
        save_numbering(db, entity_type, prefix, next_number)


def stop_numbering(db: Session, entity_type: str) -> None:
    """Forget the counter of a record type that is being deleted together with its records."""
    db.query(RecordNumberSeries).filter(RecordNumberSeries.entity_type == _key(entity_type)).delete(synchronize_session=False)


def _number_older_records(db: Session, series: RecordNumberSeries) -> int:
    """Number the records that have none, oldest first, and note it in their history.

    A record that someone is changing at this moment is skipped, because that person may be
    waiting for the counter. It stays in records_without_number until the setting is saved again.
    """
    now = utc_now()
    waiting = (
        db.query(DynamicEntity.id, DynamicEntity.status, DynamicEntity.updated_at)
        .filter(DynamicEntity.entity_type == series.entity_type, DynamicEntity.record_number.is_(None))
        .order_by(DynamicEntity.created_at, DynamicEntity.id)
        .with_for_update(skip_locked=True)
        .all()
    )
    for start in range(0, len(waiting), BATCH):
        records, events = [], []
        for record in waiting[start:start + BATCH]:
            series.last_number += 1
            number, event_id = f"{series.prefix}{series.last_number}", generate_uuid()
            records.append({
                "id": record.id,
                "record_number": number,
                "record_seq": series.last_number,
                "last_event_id": event_id,
                # Workflow time limits count from updated_at, so numbering must not move it
                "updated_at": record.updated_at,
            })
            events.append({
                "event_id": event_id,
                "entity_id": record.id,
                "event_type": NUMBERED_EVENT,
                "actor_id": "system:record-numbers",
                "actor_type": "system",
                "transaction_time": now,
                "from_state": record.status,
                "to_state": record.status,
                "payload": {"record_number": number, "record_seq": series.last_number},
            })
        db.execute(update(DynamicEntity), records)
        db.execute(insert(DynamicEntityEvent), events)
    db.flush()
    return len(waiting)
