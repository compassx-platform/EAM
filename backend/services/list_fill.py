"""Record fields that a form fills from the chosen row of a list.

A form item that holds one choice can carry ``fillFields``, which maps a column of its
list to the entity field that takes the value, such as ``weight`` to ``parcel_weight``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.models.field_registry import EntityField
from backend.models.forms import EntityForm
from backend.models.lists import ListDefinition
from backend.services.list_details import columns_of, find_column
from backend.services.list_service import get_latest_published

# Form widgets that hold one choice, so there is one row to copy from.
SINGLE_CHOICE_WIDGETS = ("dropdown", "select", "selection")

# The field types each kind of column can fill. Dates, choices, and links have rules of their own.
_TARGET_TYPES = {
    "number": ("number", "text", "long_text"),
    "text": ("text", "long_text"),
}


def can_fill(column_type: str, field_type: str) -> bool:
    return field_type in _TARGET_TYPES.get(column_type, ())


def fill_fields_of(item: Any) -> Dict[str, str]:
    """The column keys of a form item and the field each one fills."""
    if not isinstance(item, dict):
        return {}
    raw = item.get("fillFields")
    if raw is None:
        raw = item.get("fill_fields")
    return dict(raw) if isinstance(raw, dict) else {}


def _source_name(item: dict) -> str:
    return str(item.get("fieldName") or item.get("field_name") or item.get("i") or "").strip()


def _list_key(item: dict, field: Optional[EntityField]) -> str:
    """The list a form item shows: its own, or else the one on its field."""
    key = item.get("optionsList") or item.get("options_list") or (field.option_list_key if field else None)
    return (key or "").strip().lower()


def _fields_by_name(db: Session, entity_type: str) -> Dict[str, EntityField]:
    rows = db.query(EntityField).filter(EntityField.entity_type == entity_type).all()
    return {row.field_name: row for row in rows}


def clean_fill_fields(
    db: Session,
    raw: Any,
    *,
    source: EntityField,
    widget: str,
    list_key: Optional[str],
    fields: Dict[str, EntityField],
    taken: set,
) -> Dict[str, str]:
    """The fields a form item fills, by column key. Raises ValueError when a pair cannot work.

    ``taken`` holds the fields that other items of the form already fill, and grows with each call.
    """
    if raw and not isinstance(raw, dict):
        raise ValueError("Give fillFields as pairs of a column and the field it fills.")
    wanted = {
        str(column).strip(): str(target).strip()
        for column, target in (raw or {}).items()
        if target and str(target).strip()
    }
    if not wanted:
        return {}

    name = source.field_name
    if widget not in SINGLE_CHOICE_WIDGETS:
        raise ValueError(f"Field '{name}' does not hold one single choice, so it cannot fill other fields.")
    key = _list_key({"optionsList": list_key}, source)
    published = get_latest_published(db, key) if key else None
    columns = columns_of(published.details) if published else []
    if not columns:
        raise ValueError(f"Field '{name}' cannot fill other fields, because its list has no extra columns.")

    cleaned: Dict[str, str] = {}
    for given, target in wanted.items():
        column = find_column(columns, given)
        if column is None:
            raise ValueError(f"List '{key}' has no column '{given}', so field '{name}' cannot fill '{target}' from it.")
        field = fields.get(target)
        if field is None:
            raise ValueError(f"Field '{name}' cannot fill '{target}', because that field does not exist.")
        if not can_fill(column["type"], field.field_type):
            raise ValueError(
                f"Column '{column['label']}' cannot fill '{target}'. "
                "A number column fills a number or text field, and a text column fills a text field."
            )
        if target in taken or target in cleaned.values():
            raise ValueError(f"Field '{target}' is filled more than once on this form.")
        cleaned[column["key"]] = target
    taken.update(cleaned.values())
    return cleaned


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _same(left: Any, right: Any) -> bool:
    """Whether two values are the same one, such as 20 and "20.0"."""
    if _text(left) == _text(right):
        return True
    try:
        return float(_text(left)) == float(_text(right))
    except ValueError:
        return False


def _working_fills(db: Session, entity_type: str) -> List[Tuple[str, ListDefinition, Dict[str, str]]]:
    """Each choice field that fills others, with its published list and the pairs that can work."""
    form = db.query(EntityForm).filter(EntityForm.entity_type == entity_type).first()
    items = [item for item in ((form.layout or []) if form else []) if fill_fields_of(item)]
    if not items:
        return []

    fields = _fields_by_name(db, entity_type)
    found = []
    for item in items:
        source = fields.get(_source_name(item))
        key = _list_key(item, source)
        published = get_latest_published(db, key) if source and key else None
        if not published:
            continue
        types = {column["key"]: column["type"] for column in columns_of(published.details)}
        pairs = {
            column: target
            for column, target in fill_fields_of(item).items()
            if column in types and target in fields and can_fill(types[column], fields[target].field_type)
        }
        if pairs:
            found.append((source.field_name, published, pairs))
    return found


def with_list_values(
    db: Session,
    entity_type: str,
    before: Optional[Dict[str, Any]],
    sent: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """The values that were sent, plus the ones the form copies from the chosen list rows.

    A field is filled when the choice changes or while the field is empty. Publishing a list
    again therefore leaves existing records alone. A different value sent for the field is
    kept, so an import or an agent can still set its own.
    """
    before = before or {}
    out = dict(sent or {})
    for source, published, pairs in _working_fills(db, (entity_type or "").strip().lower()):
        choice = _text({**before, **out}.get(source))
        changed = choice != _text(before.get(source))
        if choice and choice not in [str(item) for item in published.items or []]:
            continue
        row = ((published.details or {}).get("rows") or {}).get(choice) or {}
        for column, target in pairs.items():
            given = out.get(target)
            value = row.get(column)
            if value is None:
                # The row has nothing for this field, so the value of the earlier choice goes.
                if changed and not _text(given) and _text(before.get(target)):
                    out[target] = None
            elif not _text({**before, **out}.get(target)):
                out[target] = value
            elif changed and (not _text(given) or _same(given, before.get(target))):
                out[target] = value
    return out


def fills_broken_by(db: Session, list_key: str, details: Optional[dict]) -> List[str]:
    """What would stop being filled if the list were published with these columns."""
    published = get_latest_published(db, list_key)
    old = {column["key"]: column for column in columns_of(published.details)} if published else {}
    new = {column["key"]: column["type"] for column in columns_of(details)}
    if not old:
        return []

    broken = []
    for form in db.query(EntityForm).order_by(EntityForm.entity_type).all():
        items = [item for item in form.layout or [] if fill_fields_of(item)]
        fields = _fields_by_name(db, form.entity_type) if items else {}
        for item in items:
            if _list_key(item, fields.get(_source_name(item))) != list_key:
                continue
            for column, target in fill_fields_of(item).items():
                field = fields.get(target)
                if field is None or column not in old or not can_fill(old[column]["type"], field.field_type):
                    continue
                if column in new and can_fill(new[column], field.field_type):
                    continue
                broken.append(
                    f"The '{form.entity_type}' form fills '{field.label or target}' "
                    f"from the column '{old[column]['label']}'."
                )
    return broken


def labels_filling(layout: Any, field_name: str) -> List[str]:
    """The form items that fill this field from their list."""
    return [
        str(item.get("label") or _source_name(item))
        for item in layout or []
        if field_name in fill_fields_of(item).values()
    ]


def stop_filling(item: dict, field_name: str) -> dict:
    """The form item without the pairs that fill this field."""
    pairs = fill_fields_of(item)
    if field_name not in pairs.values():
        return item
    kept = {column: target for column, target in pairs.items() if target != field_name}
    return {**item, "fillFields": kept, "fill_fields": kept}
