"""
Bulk load and bulk update tools.

These wrap the single-record tools for the data people load in sets:
assets, locations, people, and entity records. Each row is applied on its
own. A bad row is reported and the other rows still run.
"""

import inspect
from typing import Any, Callable, Dict, List

from backend.mcp_server.tools.asset_hierarchy import (
    asset_create,
    asset_update,
    location_create,
    location_update,
)
from backend.mcp_server.tools.people import people_create, people_update
from backend.mcp_server.tools.records import records_create

MAX_BATCH = 200


def _row_label(item: Dict[str, Any], index: int) -> str:
    for key in ("asset_id", "location_id", "person_id", "display_name", "name"):
        value = item.get(key)
        if value:
            return str(value)
    return f"row {index + 1}"


def _call(action: Callable[..., Dict[str, Any]], item: Dict[str, Any]) -> Dict[str, Any]:
    accepted = inspect.signature(action).parameters
    kwargs = {key: value for key, value in item.items() if key in accepted}
    missing = [
        name
        for name, param in accepted.items()
        if param.default is inspect.Parameter.empty and name not in kwargs
    ]
    if missing:
        return {"success": False, "error": f"Missing {', '.join(missing)}."}
    return action(**kwargs)


def _run(action: Callable[..., Dict[str, Any]], items: List[Dict[str, Any]], noun: str) -> Dict[str, Any]:
    if not isinstance(items, list) or not items:
        return {"success": False, "error": f"Provide the {noun} to load."}
    if len(items) > MAX_BATCH:
        return {"success": False, "error": f"A bulk load accepts at most {MAX_BATCH} {noun}."}

    applied = []
    errors = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({"index": index, "error": "Each row must be an object."})
            continue
        try:
            result = _call(action, item)
        except Exception as exc:
            errors.append({"index": index, "id": _row_label(item, index), "error": str(exc)})
            continue
        if result.get("success"):
            applied.append({"index": index, "id": _row_label(item, index), "result": result})
        else:
            errors.append({"index": index, "id": _row_label(item, index), "error": result.get("error")})

    return {
        "success": len(errors) == 0,
        "applied": len(applied),
        "failed": len(errors),
        "results": applied,
        "errors": errors,
    }


def assets_bulk_create(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Create many assets. Each item uses the same fields as asset_create
    (asset_id, site_id, name, location_id, parent_asset_id, status, and the rest).

    Args:
        items: Asset rows to create
    """
    return _run(asset_create, items, "assets")


def assets_bulk_update(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Update many assets. Each item uses the same fields as asset_update
    and must include site_id and asset_id.

    Args:
        items: Asset rows to update
    """
    return _run(asset_update, items, "assets")


def locations_bulk_create(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Create many locations. Put a parent location earlier in the list than its children.
    Each item uses the same fields as location_create.

    Args:
        items: Location rows to create
    """
    return _run(location_create, items, "locations")


def locations_bulk_update(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Update many locations. Each item uses the same fields as location_update
    and must include site_id and location_id.

    Args:
        items: Location rows to update
    """
    return _run(location_update, items, "locations")


def people_bulk_create(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Create many people. Each item uses the same fields as people_create
    and must include display_name.

    Args:
        items: Person rows to create
    """
    return _run(people_create, items, "people")


def people_bulk_update(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Update many people. Each item uses the same fields as people_update
    and must include person_id.

    Args:
        items: Person rows to update
    """
    return _run(people_update, items, "people")


def records_bulk_create(
    entity_type: str,
    items: List[Dict[str, Any]],
    on_behalf_of: str | None = None,
) -> Dict[str, Any]:
    """
    Create many records of one entity. Each item may include custom_fields,
    payload, and workflow_version. The same person is recorded on every row
    unless a row sets its own on_behalf_of.

    Args:
        entity_type: Entity slug, such as 'workorder'
        items: Record rows to create
        on_behalf_of: Person or user applied when a row does not name one
    """
    prepared = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            prepared.append(item)
            continue
        row = {**item, "entity_type": entity_type}
        if on_behalf_of and "on_behalf_of" not in row:
            row["on_behalf_of"] = on_behalf_of
        prepared.append(row)
    return _run(records_create, prepared, "records")
