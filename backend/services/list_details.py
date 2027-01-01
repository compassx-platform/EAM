"""Extra columns of an options list.

The option names stay in the list's ``items``, so a reader that only needs the names is
not affected. The extra columns and their values are kept beside them in ``details``:

    {"columns": [{"key": "weight", "label": "Weight", "type": "number"}],
     "rows": {"Large": {"weight": 20}}}

Each client chooses the columns, their names, and their number. A column keeps its key when
it is renamed, because forms point at the key. A blank value is left out of its row.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

COLUMN_TYPES = ("text", "number")

# A number the record fields can store. Forms such as 1e-07 are refused.
_PLAIN_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")


def columns_of(details: Optional[dict]) -> List[Dict[str, str]]:
    return list((details or {}).get("columns") or [])


def find_column(columns: List[Dict[str, str]], name: Any) -> Optional[Dict[str, str]]:
    """A column by its key, or else by the name people see."""
    text = str(name).strip()
    for column in columns:
        if column["key"] == text:
            return column
    for column in columns:
        if column["label"].casefold() == text.casefold():
            return column
    return None


def _column_key(label: str, taken: set) -> str:
    base = re.sub(r"[\W_]+", "_", label.casefold()).strip("_")[:40] or "column"
    key = base
    number = 2
    while key in taken:
        key = f"{base}_{number}"
        number += 1
    return key


def _clean_columns(raw: Any, current: Optional[dict]) -> List[Dict[str, str]]:
    """Canonical columns. One that is sent without a key keeps the key it had under that name."""
    if not isinstance(raw or [], list):
        raise ValueError("The columns must be a list.")
    known = {column["label"].casefold(): column for column in columns_of(current)}
    columns: List[Dict[str, str]] = []
    names = set()
    for entry in raw or []:
        given = {"label": entry} if isinstance(entry, str) else entry
        label = str(given.get("label") or "").strip() if isinstance(given, dict) else ""
        if not label:
            raise ValueError("Give every column a name.")
        if label.casefold() in names:
            raise ValueError(f"Two columns are named '{label}'.")
        names.add(label.casefold())
        before = known.get(label.casefold(), {})
        kind = str(given.get("type") or before.get("type") or "text").strip().lower()
        if kind not in COLUMN_TYPES:
            raise ValueError(f"The column '{label}' must hold text or numbers, not '{kind}'.")
        columns.append({
            "key": str(given.get("key") or before.get("key") or "").strip(),
            "label": label,
            "type": kind,
        })

    taken = {column["key"] for column in columns if column["key"]}
    if len(taken) != sum(1 for column in columns if column["key"]):
        raise ValueError("Two columns have the same key.")
    for column in columns:
        if not column["key"]:
            column["key"] = _column_key(column["label"], taken)
            taken.add(column["key"])
    return columns


def _number(value: Any) -> Optional[float]:
    """A plain whole number or decimal, or None."""
    if isinstance(value, bool):
        return None
    text = repr(value) if isinstance(value, float) else str(value).strip()
    if not _PLAIN_NUMBER.fullmatch(text):
        return None
    number = float(text) if "." in text else int(text)
    if isinstance(number, float) and number.is_integer():
        number = int(number)
    return number if _PLAIN_NUMBER.fullmatch(repr(number)) else None


def _clean_row(option: str, raw: Any, columns: List[Dict[str, str]]) -> Dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"Give the values of '{option}' by column name.")
    row: Dict[str, Any] = {}
    for name, value in raw.items():
        column = find_column(columns, name)
        if column is None:
            raise ValueError(f"'{option}' has a value for '{name}', but the list has no such column.")
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if column["type"] == "number":
            number = _number(value)
            if number is None:
                raise ValueError(f"{column['label']} of '{option}' must be a plain number, not '{value}'.")
            row[column["key"]] = number
        elif isinstance(value, (dict, list)):
            raise ValueError(f"{column['label']} of '{option}' must be text.")
        else:
            row[column["key"]] = str(value).strip()
    return row


def clean_details(raw: Any, items: List[str], current: Optional[dict] = None) -> Optional[dict]:
    """Canonical columns and values for these options, or None when there are no columns.

    Without ``columns`` or without ``rows``, the ones the list already has are kept.
    """
    if not isinstance(raw, dict):
        raise ValueError("Give the extra columns as columns and rows.")
    columns = raw.get("columns")
    columns = _clean_columns(columns_of(current) if columns is None else columns, current)
    given = raw.get("rows")
    if not columns:
        if given:
            raise ValueError("Add a column before giving values for it.")
        return None

    if given is None:
        keys = {column["key"] for column in columns}
        given = {
            option: {key: value for key, value in row.items() if key in keys}
            for option, row in ((current or {}).get("rows") or {}).items()
            if option in items
        }
    if not isinstance(given, dict):
        raise ValueError("Give the rows by option name.")

    rows: Dict[str, Dict[str, Any]] = {}
    for name, raw_row in given.items():
        option = str(name).strip()
        if option not in items:
            raise ValueError(f"'{option}' has values, but it is not an option of this list.")
        row = _clean_row(option, raw_row, columns)
        if row:
            rows[option] = row
    return {"columns": columns, "rows": rows}


def keep_details(details: Optional[dict], items: List[str]) -> Optional[dict]:
    """The same columns, without the values of options that are gone."""
    if not columns_of(details):
        return None
    rows = details.get("rows") or {}
    return {
        "columns": columns_of(details),
        "rows": {option: rows[option] for option in items if option in rows},
    }
