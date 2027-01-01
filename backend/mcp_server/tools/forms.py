"""
Forms module MCP tools for CompassX EAM.

Provides tools for inspecting, designing, versioning, and configuring form layouts,
sections, groups, field controls, shared option lists, and stage-form visibility bindings.
"""

from typing import Dict, Any, Optional, List
from sqlalchemy.orm.attributes import flag_modified
from backend.mcp_server.context import get_db_session
from backend.models.forms import EntityForm, FormVersion
from backend.models.field_registry import EntityField
from backend.services.choice_fields import (
    clean_options,
    registry_type_for_widget,
    resolve_choice_source,
    resolve_form_widget,
)
from backend.models.workflow import WorkflowDefinition
from backend.models.base import generate_uuid, utc_now
from backend.services import list_service
from backend.services.list_fill import clean_fill_fields, fill_fields_of


ALLOWED_FIELD_TYPES = [
    "text", "long_text", "number", "email", "phone", "url", "date",
    "datetime", "time", "selection", "checkbox_group", "dropdown",
    "boolean", "table", "checklist", "file", "file_attachment", "attachment",
    "select", "entity_reference",
]
OPTION_REQUIRED_TYPES = ("selection", "checkbox_group", "dropdown", "table")
LIST_REQUIRED_TYPES = ("checklist",)


def _slug_tab_id(value: str) -> str:
    raw = (value or "").strip().lower()
    chars = []
    prev_us = False
    for ch in raw:
        if ch.isalnum():
            chars.append(ch)
            prev_us = False
        elif ch in {" ", "-", "_"} and chars and not prev_us:
            chars.append("_")
            prev_us = True
    return "".join(chars).strip("_")[:50]


def _kept_tab_id(item: Dict[str, Any], previous: Optional[Dict[str, Any]]) -> Optional[str]:
    raw = item.get("tab_id")
    if raw in (None, ""):
        raw = item.get("tabId")
    text = str(raw).strip() if raw not in (None, "") else ""
    if not text and previous:
        prev = previous.get("tab_id") or previous.get("tabId")
        text = str(prev).strip() if prev else ""
    return text or None


def _stamp_tab(payload: Dict[str, Any], tab_id: Optional[str]) -> Dict[str, Any]:
    if tab_id:
        payload["tab_id"] = tab_id
        payload["tabId"] = tab_id
    return payload


def _clean_tab_id(value: Optional[str]) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= 50 and all(ch.isalnum() or ch in "_-" for ch in text):
        return text
    return _slug_tab_id(text)


def _is_tab_marker(item: Dict[str, Any], item_id: str) -> bool:
    marked = bool(item.get("isTab") or item.get("is_tab") or item_id.startswith("tab:"))
    if not marked:
        return False
    return not (
        item.get("fieldName")
        or item.get("field_name")
        or item.get("fieldType")
        or item.get("field_type")
    )


def _tab_label(item: Dict[str, Any], marker: bool) -> str:
    if marker:
        raw = item.get("label") or item.get("tab_title") or item.get("tabTitle") or ""
    else:
        raw = item.get("tab_title") or item.get("tabTitle") or ""
    return str(raw).strip()


def _note_tab(
    ordered: List[Dict[str, Any]],
    index: Dict[str, int],
    previous_tabs: Dict[str, Dict[str, Any]],
    tab_id: str,
    label: str,
    marker: bool,
) -> None:
    if not tab_id:
        return
    if tab_id not in index:
        previous = previous_tabs.get(tab_id, {})
        index[tab_id] = len(ordered)
        ordered.append({
            "id": tab_id,
            "label": label or str(previous.get("label") or tab_id),
            "condition_id": previous.get("condition_id") or None,
            "visibility_condition": previous.get("visibility_condition") or None,
        })
        return
    if marker and label:
        ordered[index[tab_id]]["label"] = label


def _final_tabs(
    ordered: List[Dict[str, Any]],
    kept_tabs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not ordered:
        return kept_tabs
    tabs = []
    for position, tab in enumerate(ordered):
        tabs.append({
            "id": tab["id"],
            "label": tab["label"],
            "condition_id": tab.get("condition_id") or None,
            "visibility_condition": tab.get("visibility_condition") or None,
            "is_default": position == 0,
        })
    return tabs


def _layout_item_names(item: Dict[str, Any]) -> set:
    names = set()
    item_id = str(item.get("i") or "").strip()
    if item_id:
        names.add(item_id.lower())
    for key in ("fieldName", "field_name"):
        name = str(item.get(key) or "").strip()
        if name:
            names.add(name.lower())
            names.add(f"field:{name}".lower())
    return names


def _group_keys(item: Dict[str, Any]) -> set:
    keys = set()
    item_id = str(item.get("i") or "").strip()
    if item_id.startswith("group:"):
        keys.add(item_id.lower())
    for key in ("group_id", "groupId"):
        group_id = str(item.get(key) or "").strip()
        if group_id:
            keys.add(group_id.lower())
    return keys


def _published_workflow_states(db, entity_type: str):
    wf = (
        db.query(WorkflowDefinition)
        .filter(
            WorkflowDefinition.entity_type == entity_type.lower(),
            WorkflowDefinition.status == "published",
        )
        .order_by(WorkflowDefinition.created_at.desc(), WorkflowDefinition.version_label.desc())
        .first()
    )
    if not wf:
        return [], None

    definition = wf.definition or {}
    states = [s for s in definition.get("states", []) if isinstance(s, str) and s.strip()]
    initial_state = states[0] if states else None
    for t in definition.get("transitions", []):
        if t.get("from") in (None, "") or t.get("event") in ("CREATED", "CREATE"):
            to_state = t.get("to")
            if isinstance(to_state, str) and to_state.strip():
                initial_state = to_state
                break
    return states, initial_state


def forms_list() -> Dict[str, Any]:
    """
    List all saved entity form layouts with summary metadata.
    """
    with get_db_session() as db:
        forms = db.query(EntityForm).order_by(EntityForm.entity_type).all()
        return {
            "success": True,
            "count": len(forms),
            "forms": [
                {
                    "entity_type": f.entity_type,
                    "version_label": f.version_label,
                    "version_number": f.version_number,
                    "cols": f.cols,
                    "row_height": f.row_height,
                    "item_count": len(f.layout or []),
                    "updated_at": f.updated_at.isoformat() if f.updated_at else None,
                }
                for f in forms
            ],
        }


def forms_get(entity_type: str) -> Dict[str, Any]:
    """
    Retrieve form layout, registered fields, and workflow state bindings for an entity type.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder', 'permit')
    """
    with get_db_session() as db:
        et = entity_type.strip().lower()
        form = db.query(EntityForm).filter(EntityForm.entity_type == et).first()
        fields = (
            db.query(EntityField).filter(EntityField.entity_type == et).order_by(EntityField.field_name).all()
        )
        with_fields = [f.to_dict() for f in fields]
        workflow_states, initial_state = _published_workflow_states(db, et)

        if not form:
            result = {
                "entity_type": et,
                "has_form": False,
                "layout": [],
                "cols": 12,
                "row_height": 40,
                "fields": with_fields,
                "workflow_states": workflow_states,
                "initial_state": initial_state,
            }
            return {
                "success": True,
                "has_form": False,
                "entity_type": et,
                "form": result,
                "fields": with_fields,
                "workflow_states": workflow_states,
                "initial_state": initial_state,
            }

        result = form.to_dict()
        result["has_form"] = True
        result["fields"] = with_fields
        result["workflow_states"] = workflow_states
        result["initial_state"] = initial_state
        return {
            "success": True,
            "has_form": True,
            "entity_type": et,
            "form": result,
            "fields": with_fields,
            "workflow_states": workflow_states,
            "initial_state": initial_state,
        }


def forms_save(
    entity_type: str,
    layout: List[Dict[str, Any]],
    cols: int = 12,
    row_height: int = 40,
) -> Dict[str, Any]:
    """
    Save or update an entity form layout with automatic version snapshotting.

    A choice field uses fieldType "dropdown" for one choice and "checkbox_group"
    for many (multiple=true or fieldType "multiselect" also means many). Attach a
    published list with optionsList set to the list key. If optionsList is omitted
    and the item has no inline options, the field's option_list_key is copied onto
    the form. fieldType "select" is stored as dropdown.

    When the list of a one-choice field has extra columns, that field can fill other
    fields. Set fillFields on its item to the column and the field it fills, such as
    {"Weight": "parcel_weight"}. A number column fills a number or text field, and a
    text column fills a text field. People cannot edit a filled value on the form.
    Without fillFields, the field keeps the ones it has. Pass {} to remove them.

    A tab is a separate page of the form. Add one with forms_tab_create, or
    include tab_id on each layout item. An item marked isTab (or whose id
    starts with tab:) names the tab and is not stored as a field or a group.
    This save keeps a field's existing tab when the layout item does not include one.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder')
        layout: List of form items (each with i, x, y, w, h, label, fieldName, fieldType, optionsList, multiple, fillFields)
        cols: Grid columns (default 12)
        row_height: Grid row height in pixels (default 40)
    """
    with get_db_session() as db:
        et = entity_type.strip().lower()
        if not et:
            return {"success": False, "error": "entity_type is required"}

        fields = {
            f.field_name: f
            for f in db.query(EntityField).filter(EntityField.entity_type == et).all()
        }
        form = db.query(EntityForm).filter(EntityForm.entity_type == et).first()
        previous_by_i = {
            str(existing.get("i")): existing
            for existing in ((form.layout or []) if form else [])
            if isinstance(existing, dict) and existing.get("i")
        }
        kept_tabs = [
            dict(tab) for tab in ((form.tabs or []) if form else [])
            if isinstance(tab, dict) and str(tab.get("id") or "").strip()
        ]
        previous_tabs = {str(tab.get("id")): tab for tab in kept_tabs}
        previous_fills = {
            existing.get("fieldName") or existing.get("field_name"): fill_fields_of(existing)
            for existing in previous_by_i.values()
        }
        ordered_tabs: List[Dict[str, Any]] = []
        tab_index: Dict[str, int] = {}
        known = set(fields)
        used = set()
        filled = set()
        seen = set()
        cleaned = []
        fields_changed = False

        for raw_item in layout:
            item = dict(raw_item)
            i = str(item.get("i", "")).strip()
            if not i or i in seen:
                return {"success": False, "error": f"Duplicate or empty layout item id '{i}'"}
            seen.add(i)

            w = max(1, min(int(item.get("w", 6)), cols))
            h = max(1, int(item.get("h", 1)))
            marker = _is_tab_marker(item, i)
            is_grp = bool(item.get("isGroup") or item.get("is_group") or i.startswith("group:")) and not marker
            is_hdr = bool(item.get("isHeader") or item.get("is_header") or i.startswith("header:")) and not marker
            group_id = (item.get("group_id") or item.get("groupId") or ("" if not is_grp else i)).strip() or None
            group_title = (item.get("group_title") or item.get("groupTitle") or (item.get("label") if is_grp else "") or "").strip() or None
            vis_cond = item.get("visibility_condition") or item.get("visibilityCondition") or None
            tab_id = _clean_tab_id(_kept_tab_id(item, previous_by_i.get(i)))
            if not tab_id and marker and i.startswith("tab:"):
                tab_id = _clean_tab_id(i[4:])
            _note_tab(ordered_tabs, tab_index, previous_tabs, tab_id, _tab_label(item, marker), marker)
            if marker:
                continue

            if is_hdr or is_grp:
                cleaned.append(_stamp_tab({
                    "i": i,
                    "x": max(0, int(item.get("x", 0))),
                    "y": max(0, int(item.get("y", 0))),
                    "w": w,
                    "h": h,
                    "isHeader": is_hdr,
                    "isGroup": is_grp,
                    "label": (item.get("label") or i.replace("header:", "").replace("group:", "").replace("_", " ")).strip() or ("Section" if is_hdr else "Group"),
                    "group_id": group_id,
                    "groupId": group_id,
                    "group_title": group_title,
                    "groupTitle": group_title,
                    "visibility_condition": vis_cond,
                    "visibilityCondition": vis_cond,
                }, tab_id))
                continue

            raw_type = item.get("fieldType") or item.get("field_type")
            if raw_type:
                name = (item.get("fieldName") or item.get("field_name") or i).strip()
                if not name:
                    return {"success": False, "error": f"Field item '{i}' is missing a field name"}
                if name in used:
                    return {"success": False, "error": f"Field '{name}' can only be added to the form once"}
                used.add(name)
                if name not in known:
                    return {"success": False, "error": f"Field '{name}' is not registered for entity type '{et}'"}
                field = fields[name]
                multiple = item.get("multiple") if "multiple" in item else None
                if multiple is not None:
                    multiple = bool(multiple)
                ft = resolve_form_widget(raw_type, field.field_type, multiple)
                if ft not in ALLOWED_FIELD_TYPES:
                    return {"success": False, "error": f"Invalid field_type '{raw_type}'. Allowed types: {ALLOWED_FIELD_TYPES}. Use checkbox_group or multiple=true for more than one choice."}
                if ft == "checkbox_group" and h < 2:
                    h = 2
                upgraded = registry_type_for_widget(ft, field.field_type)
                if upgraded:
                    field.field_type = upgraded
                    fields_changed = True
                if ft in {"dropdown", "selection", "checkbox_group", "checklist"}:
                    options, options_list = resolve_choice_source(
                        item.get("options"),
                        item.get("options_list") or item.get("optionsList"),
                        field.select_options,
                        field.option_list_key,
                    )
                else:
                    options = clean_options(item.get("options"))
                    options_list = (item.get("options_list") or item.get("optionsList") or "").strip().lower() or None

                given_fills = item.get("fillFields", item.get("fill_fields"))
                try:
                    fills = clean_fill_fields(
                        db,
                        previous_fills.get(name) if given_fills is None else given_fills,
                        source=field,
                        widget=ft,
                        list_key=options_list,
                        fields=fields,
                        taken=filled,
                    )
                except ValueError as exc:
                    if given_fills is not None:
                        return {"success": False, "error": str(exc)}
                    fills = {}

                cleaned.append(_stamp_tab({
                    "i": i,
                    "x": max(0, int(item.get("x", 0))),
                    "y": max(0, int(item.get("y", 0))),
                    "w": w,
                    "h": h,
                    "isHeader": False,
                    "isGroup": False,
                    "label": (item.get("label") or name).strip(),
                    "fieldName": name,
                    "fieldType": ft,
                    "required": bool(item.get("required")),
                    "options": options,
                    "options_list": options_list,
                    "optionsList": options_list,
                    "group_id": group_id,
                    "groupId": group_id,
                    "group_title": group_title,
                    "groupTitle": group_title,
                    "visibility_condition": vis_cond,
                    "visibilityCondition": vis_cond,
                    "placeholder": (item.get("placeholder") or "").strip() or None,
                    "show_serial_number": bool(item.get("showSerialNumber") or item.get("show_serial_number")) if ft == "table" else None,
                    "showSerialNumber": bool(item.get("showSerialNumber") or item.get("show_serial_number")) if ft == "table" else None,
                    "input_prefix": (item.get("inputPrefix") or item.get("input_prefix") or "").strip() or None,
                    "inputPrefix": (item.get("inputPrefix") or item.get("input_prefix") or "").strip() or None,
                    "input_suffix": (item.get("inputSuffix") or item.get("input_suffix") or "").strip() or None,
                    "inputSuffix": (item.get("inputSuffix") or item.get("input_suffix") or "").strip() or None,
                    **({"fill_fields": fills, "fillFields": fills} if fills else {}),
                }, tab_id))
                continue

            # Legacy item: references registered field directly
            if i not in known:
                return {"success": False, "error": f"Field '{i}' is not registered for entity type '{et}'"}

            cleaned.append(_stamp_tab({
                "i": i,
                "x": max(0, int(item.get("x", 0))),
                "y": max(0, int(item.get("y", 0))),
                "w": w,
                "h": h,
                "isHeader": False,
                "isGroup": False,
                "label": item.get("label"),
                "group_id": group_id,
                "groupId": group_id,
                "group_title": group_title,
                "groupTitle": group_title,
                "visibility_condition": vis_cond,
                "visibilityCondition": vis_cond,
                "input_prefix": (item.get("inputPrefix") or item.get("input_prefix") or "").strip() or None,
                "inputPrefix": (item.get("inputPrefix") or item.get("input_prefix") or "").strip() or None,
                "input_suffix": (item.get("inputSuffix") or item.get("input_suffix") or "").strip() or None,
                "inputSuffix": (item.get("inputSuffix") or item.get("input_suffix") or "").strip() or None,
            }, tab_id))

        final_tabs = _final_tabs(ordered_tabs, kept_tabs)

        if form:
            has_changed = (
                form.layout != cleaned
                or list(form.tabs or []) != final_tabs
                or form.cols != cols
                or form.row_height != row_height
            )
            if has_changed:
                new_version = (form.version_number or 1) + 1
                form.version_number = new_version
                form.version_label = f"v{new_version}"
                form.layout = cleaned
                form.tabs = final_tabs
                form.cols = cols
                form.row_height = row_height
                form.updated_at = utc_now()
                flag_modified(form, "layout")
                flag_modified(form, "tabs")

                fv = FormVersion(
                    id=generate_uuid(),
                    entity_type=et,
                    version_number=new_version,
                    version_label=f"v{new_version}",
                    layout=cleaned,
                    sections=[],
                    tabs=final_tabs,
                    cols=cols,
                    row_height=row_height,
                    created_at=utc_now(),
                )
                db.add(fv)
            if has_changed or fields_changed:
                db.commit()
                db.refresh(form)
        else:
            form = EntityForm(
                entity_type=et,
                version_number=1,
                version_label="v1",
                layout=cleaned,
                tabs=final_tabs,
                cols=cols,
                row_height=row_height,
            )
            db.add(form)
            fv = FormVersion(
                id=generate_uuid(),
                entity_type=et,
                version_number=1,
                version_label="v1",
                layout=cleaned,
                sections=[],
                tabs=final_tabs,
                cols=cols,
                row_height=row_height,
                created_at=utc_now(),
            )
            db.add(fv)
            db.commit()
            db.refresh(form)

        return {"success": True, "form": form.to_dict()}


def forms_tab_create(
    entity_type: str,
    label: str,
    tab_id: Optional[str] = None,
    field_names: Optional[List[str]] = None,
    is_default: bool = False,
) -> Dict[str, Any]:
    """
    Add one tab to an entity form. A tab is a separate page of the form.
    The form shows a tab strip when it has more than one tab.

    Call this once per tab. Pass the label the person should see, such as
    "B Type of Permit". Pass field_names to put those fields on this tab.
    A name may be the field name (permit_no) or the layout item id
    (field:permit_no or group:A). Naming a group also moves the fields in
    that group. Fields you do not name stay on the first tab.

    This adds the tab to the saved form. It does not rebuild the layout.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder', 'permit')
        label: Tab title shown to the person
        tab_id: Optional id. Derived from the label when omitted.
        field_names: Field names or layout item ids to place on this tab
        is_default: When true, the form opens on this tab
    """
    with get_db_session() as db:
        et = entity_type.strip().lower()
        title = (label or "").strip()
        if not et:
            return {"success": False, "error": "entity_type is required"}
        if not title:
            return {"success": False, "error": "label is required"}

        slug = _slug_tab_id(tab_id or title)
        if not slug:
            return {"success": False, "error": "Could not make a tab id from the label"}

        form = db.query(EntityForm).filter(EntityForm.entity_type == et).first()
        if not form:
            return {
                "success": False,
                "error": f"No form layout found for '{et}'. Save the form before adding a tab.",
            }

        existing = []
        for raw in form.tabs or []:
            if not isinstance(raw, dict):
                continue
            existing_id = str(raw.get("id") or "").strip()
            if not existing_id:
                continue
            existing.append({
                "id": existing_id,
                "label": str(raw.get("label") or existing_id).strip(),
                "condition_id": raw.get("condition_id") or None,
                "visibility_condition": raw.get("visibility_condition") or None,
                "is_default": bool(raw.get("is_default")),
            })
        if any(tab["id"] == slug for tab in existing):
            return {
                "success": False,
                "error": f"Tab '{slug}' already exists on '{et}'. Use a different label or tab_id.",
            }

        layout = [dict(item) for item in (form.layout or []) if isinstance(item, dict)]
        requested = []
        seen_names = set()
        for raw_name in field_names or []:
            text = str(raw_name).strip()
            if text and text.lower() not in seen_names:
                seen_names.add(text.lower())
                requested.append(text)

        matched = set()
        missing = []
        group_keys = set()
        for name in requested:
            needle = name.lower()
            hits = [idx for idx, item in enumerate(layout) if needle in _layout_item_names(item)]
            if not hits:
                missing.append(name)
                continue
            for idx in hits:
                matched.add(idx)
                group_keys.update(_group_keys(layout[idx]))
        if missing:
            return {
                "success": False,
                "error": f"These are not on the form for '{et}': {', '.join(missing)}",
            }
        if group_keys:
            for idx, item in enumerate(layout):
                group_id = str(item.get("group_id") or item.get("groupId") or "").strip().lower()
                if group_id and group_id in group_keys:
                    matched.add(idx)

        for idx in matched:
            layout[idx]["tab_id"] = slug
            layout[idx]["tabId"] = slug

        make_default = bool(is_default) or not existing
        if make_default:
            for tab in existing:
                tab["is_default"] = False
        new_tab = {
            "id": slug,
            "label": title,
            "condition_id": None,
            "visibility_condition": None,
            "is_default": make_default,
        }
        existing.append(new_tab)

        new_version = (form.version_number or 1) + 1
        form.version_number = new_version
        form.version_label = f"v{new_version}"
        form.layout = layout
        form.tabs = existing
        form.updated_at = utc_now()
        flag_modified(form, "layout")
        flag_modified(form, "tabs")

        placed = []
        for idx in sorted(matched):
            item = layout[idx]
            placed.append(item.get("fieldName") or item.get("field_name") or item.get("i"))

        fv = FormVersion(
            id=generate_uuid(),
            entity_type=et,
            version_number=new_version,
            version_label=f"v{new_version}",
            layout=layout,
            sections=list(form.sections or []),
            tabs=existing,
            cols=form.cols,
            row_height=form.row_height,
            created_at=utc_now(),
        )
        db.add(fv)
        db.commit()
        db.refresh(form)

        return {
            "success": True,
            "entity_type": et,
            "version_label": form.version_label,
            "tab": new_tab,
            "tabs": existing,
            "placed": placed,
        }


def forms_get_history(entity_type: str) -> Dict[str, Any]:
    """
    Get version history of form layouts for an entity type.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder')
    """
    with get_db_session() as db:
        et = entity_type.strip().lower()
        versions = (
            db.query(FormVersion)
            .filter(FormVersion.entity_type == et)
            .order_by(FormVersion.version_number.desc(), FormVersion.created_at.desc())
            .all()
        )
        return {
            "success": True,
            "entity_type": et,
            "count": len(versions),
            "versions": [v.to_dict() for v in versions],
        }


def forms_delete(entity_type: str) -> Dict[str, Any]:
    """
    Delete only the form layout and its version history. The entity, its fields, and its records stay.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder')
    """
    with get_db_session() as db:
        et = entity_type.strip().lower()
        form = db.query(EntityForm).filter(EntityForm.entity_type == et).first()
        if not form:
            return {"success": False, "error": f"No form layout found for '{et}'"}

        db.query(FormVersion).filter(FormVersion.entity_type == et).delete(synchronize_session=False)
        db.delete(form)
        db.commit()
        return {"success": True, "deleted_entity_type": et}
