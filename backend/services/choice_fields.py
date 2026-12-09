"""One published list, shown on the form, as one choice or many.

Registry types store the value: ``select`` and ``selection`` store one choice,
``checkbox_group`` stores many. Form widgets are ``dropdown``, ``selection``,
and ``checkbox_group``. A form item saved as ``select`` is the dropdown widget.
``multiselect`` is the checkbox group.
"""

from __future__ import annotations

CHOICE_REGISTRY = {"select", "selection", "checkbox_group"}

_REGISTRY_ALIASES = {
    "dropdown": "select",
    "multiselect": "checkbox_group",
    "multi_select": "checkbox_group",
}
_WIDGET_ALIASES = {
    "select": "dropdown",
    "multiselect": "checkbox_group",
    "multi_select": "checkbox_group",
}


def _token(value: str | None) -> str:
    return (value or "").strip().lower().replace("-", "_")


def normalize_registry_type(field_type: str, multiple: bool | None = None) -> str:
    """Map an agent field type onto a registry type."""
    mapped = _REGISTRY_ALIASES.get(_token(field_type), _token(field_type))
    if multiple is True and mapped in {"select", "selection"}:
        return "checkbox_group"
    if multiple is False and mapped == "checkbox_group":
        return "select"
    return mapped


def normalize_form_widget(field_type: str, multiple: bool | None = None) -> str:
    """Map an agent widget name onto the form widget the builder understands."""
    mapped = _WIDGET_ALIASES.get(_token(field_type), _token(field_type))
    if multiple is True and mapped in {"dropdown", "selection"}:
        return "checkbox_group"
    return mapped


def resolve_form_widget(raw: str | None, registry_type: str | None, multiple: bool | None = None) -> str:
    """Widget to store. ``select`` follows the field: many choices stay a checkbox group."""
    widget = normalize_form_widget(raw or registry_type or "text", multiple)
    if multiple is True:
        return widget
    if registry_type == "checkbox_group" and _token(raw) == "select":
        return "checkbox_group"
    if registry_type == "selection" and _token(raw) == "select":
        return "selection"
    return widget


def clean_options(options) -> list:
    cleaned = []
    for option in options or []:
        text = str(option).strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def resolve_choice_source(item_options, item_list, field_options, field_list):
    """Choices for a form item.

    An explicit list on the item wins. Inline item options win over the field.
    An empty item inherits the field's published list, then the field's own options.
    """
    key = (item_list or "").strip().lower() or None
    if key:
        return [], key
    own = clean_options(item_options)
    if own:
        return own, None
    field_key = (field_list or "").strip().lower() or None
    if field_key:
        return [], field_key
    return clean_options(field_options), None


def widget_size(widget: str) -> tuple[int, int]:
    """Default grid size (height, width) for a form widget."""
    sizes = {
        "selection": (2, 6),
        "checkbox_group": (2, 6),
        "long_text": (3, 12),
        "table": (3, 12),
        "checklist": (4, 12),
        "file": (2, 12),
        "asset": (2, 12),
        "asset_table": (3, 12),
        "safety_plan": (3, 12),
    }
    return sizes.get(widget, (1, 6))


def layout_item_for_field(
    *,
    field_name: str,
    field_type: str,
    label: str,
    required: bool,
    select_options,
    option_list_key,
    y: int,
) -> dict:
    """Form item written when an entity is created with its fields."""
    widget = resolve_form_widget(field_type, field_type, None)
    options, key = resolve_choice_source([], None, select_options, option_list_key)
    height, width = widget_size(widget)
    return {
        "i": f"field:{field_name}",
        "x": 0,
        "y": y,
        "w": width,
        "h": height,
        "fieldName": field_name,
        "fieldType": widget,
        "required": bool(required),
        "label": label,
        "options": options,
        "optionsList": key,
        "options_list": key,
    }


def registry_type_for_widget(widget: str, current: str) -> str | None:
    """Field type implied by a form widget. Only upgrades a single choice to many."""
    if current not in CHOICE_REGISTRY:
        return None
    if widget == "checkbox_group" and current != "checkbox_group":
        return "checkbox_group"
    return None


def _item_is_field(item: dict, field_name: str) -> bool:
    if item.get("isHeader") or item.get("is_header") or item.get("isGroup") or item.get("is_group"):
        return False
    name = (item.get("fieldName") or item.get("field_name") or "").strip()
    item_id = str(item.get("i") or "").strip()
    return name == field_name or item_id == field_name or item_id == f"field:{field_name}"


def align_layout_item(item: dict, *, field_name: str, field_type: str, option_list_key, select_options) -> bool:
    """Point an existing form item at the field's list and many-choice widget."""
    if not _item_is_field(item, field_name):
        return False
    changed = False
    token = _token(item.get("fieldType") or item.get("field_type"))
    if field_type == "checkbox_group" and token in {"", "select", "dropdown", "selection"}:
        widget = "checkbox_group"
    elif field_type == "select" and token in {"select", "checkbox_group"}:
        widget = "dropdown"
    elif field_type == "selection" and token in {"", "select"}:
        widget = "selection"
    else:
        widget = token or resolve_form_widget(field_type, field_type, None)
    if widget and widget != (item.get("fieldType") or ""):
        item["fieldType"] = widget
        changed = True
    options, key = resolve_choice_source(
        item.get("options"),
        item.get("optionsList") or item.get("options_list"),
        select_options,
        option_list_key,
    )
    if item.get("options") != options or (item.get("optionsList") or None) != key:
        item["options"] = options
        item["optionsList"] = key
        item["options_list"] = key
        changed = True
    if widget == "checkbox_group" and int(item.get("h") or 1) < 2:
        item["h"] = 2
        changed = True
    return changed


def align_layout(layout, *, field_name: str, field_type: str, option_list_key, select_options):
    """Return a copied layout and whether a choice field on it changed."""
    changed = False
    updated = []
    for raw in layout or []:
        item = dict(raw) if isinstance(raw, dict) else raw
        if isinstance(item, dict) and align_layout_item(
            item,
            field_name=field_name,
            field_type=field_type,
            option_list_key=option_list_key,
            select_options=select_options,
        ):
            changed = True
        updated.append(item)
    return updated, changed
