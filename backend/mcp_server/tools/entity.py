"""
Entity module MCP tools for CompassX EAM.

Provides tools for defining and managing entity types (metadata, display names,
icons, lifecycle metrics) and the custom field registry (data types, validation,
relationships, select options, delete-blocker safeguards).
"""

import re
from typing import Dict, Any, Optional, List
from sqlalchemy.orm.attributes import flag_modified
from backend.mcp_server.context import get_db_session
from backend.models.entity_type import EntityTypeDefinition, EntityTypeVersion
from backend.models.entities import DynamicEntity, DynamicEntityEvent
from backend.models.field_registry import EntityField, FIELD_TYPES
from backend.services.choice_fields import (
    CHOICE_REGISTRY,
    align_layout,
    clean_options,
    layout_item_for_field,
    normalize_registry_type,
)
from backend.models.workflow import WorkflowDefinition, GateInstance
from backend.models.forms import EntityForm
from backend.models.conditions import ConditionDefinition, ConditionVersion
from backend.models.base import generate_uuid, utc_now
from backend.services.list_fill import labels_filling, stop_filling

VALID_FIELD_TYPES = FIELD_TYPES
RESERVED_FIELD_NAMES = {
    "id", "entity_type", "status", "workflow_version", "workflow_states",
    "version_label", "last_event_id", "created_at", "updated_at", "_workflow_status",
}


def _slugify(name: str) -> str:
    cleaned = re.sub(r'[^a-zA-Z0-9_]+', '_', name.strip().lower())
    cleaned = re.sub(r'_+', '_', cleaned).strip('_')
    return cleaned


def _field_slug(name: str) -> str:
    cleaned = re.sub(r'[^a-z0-9_]+', '_', name.strip().lower())
    cleaned = re.sub(r'_+', '_', cleaned).strip('_')
    return cleaned


def _humanize(name: str) -> str:
    return " ".join(w.capitalize() for w in name.split("_") if w)


def _delete_field_blockers(db, entity_type: str, field_name: str) -> List[str]:
    blockers: List[str] = []
    fname_lower = field_name.strip().lower()

    form = db.query(EntityForm).filter(EntityForm.entity_type == entity_type.lower()).first()
    if form and form.layout:
        for it in form.layout:
            if it.get("isHeader") or it.get("isGroup") or it.get("is_header") or it.get("is_group"):
                continue
            names = {
                str(it.get("id") or "").strip().lower(),
                str(it.get("i") or "").strip().lower(),
                str(it.get("fieldName") or it.get("field_name") or "").strip().lower(),
            }
            i_val = str(it.get("i") or "").strip().lower()
            if i_val.startswith("field:"):
                names.add(i_val[6:])
            if fname_lower in names:
                label = it.get("label") or it.get("fieldName") or it.get("field_name") or it.get("i") or "form item"
                blockers.append(f"Form layout item '{label}'")
                break

        for label in labels_filling(form.layout, fname_lower):
            blockers.append(f"Form layout item '{label}' fills it from a list")

    for wf in db.query(WorkflowDefinition).filter(WorkflowDefinition.entity_type == entity_type.lower()).all():
        defn_str = str(wf.definition or {})
        if f"'{fname_lower}'" in defn_str or f'"{fname_lower}"' in defn_str:
            blockers.append(f"Workflow '{wf.version_label}'")

    for cond in db.query(ConditionDefinition).filter(ConditionDefinition.entity_type == entity_type.lower()).all():
        cond_str = str(cond.definition or {})
        if f"'{fname_lower}'" in cond_str or f'"{fname_lower}"' in cond_str:
            blockers.append(f"Condition '{cond.label}'")

    return blockers


def entity_type_list() -> Dict[str, Any]:
    """
    List all registered entity types along with summary metrics
    (fields count, workflow count, form status, and live record count).
    """
    with get_db_session() as db:
        entity_types = db.query(EntityTypeDefinition).order_by(EntityTypeDefinition.display_name.asc()).all()
        results = []
        for et in entity_types:
            item = et.to_dict()
            key = et.name.lower()
            item["field_count"] = db.query(EntityField).filter(EntityField.entity_type == key).count()
            wfs = db.query(WorkflowDefinition).filter(WorkflowDefinition.entity_type == key).all()
            item["workflow_count"] = len(wfs)
            item["has_published_workflow"] = any(w.status == "published" for w in wfs)
            item["condition_count"] = db.query(ConditionDefinition).filter(ConditionDefinition.entity_type == key).count()
            form = db.query(EntityForm).filter(EntityForm.entity_type == key).first()
            item["has_form"] = bool(form and form.layout)
            try:
                item["record_count"] = db.query(DynamicEntity).filter(DynamicEntity.entity_type == key).count()
            except Exception:
                item["record_count"] = 0
            results.append(item)

        return {"success": True, "count": len(results), "entity_types": results}


def entity_type_get(name: str) -> Dict[str, Any]:
    """
    Get detailed definition and configuration of a specific entity type.

    Args:
        name: Slug or name of the entity type (e.g. 'workorder')
    """
    with get_db_session() as db:
        key = name.strip().lower()
        et = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == key).first()
        if not et:
            return {"success": False, "error": f"Entity type '{name}' not found"}

        item = et.to_dict()
        fields = db.query(EntityField).filter(EntityField.entity_type == key).order_by(EntityField.field_name).all()
        item["fields"] = [f.to_dict() for f in fields]
        item["field_count"] = len(fields)
        wfs = db.query(WorkflowDefinition).filter(WorkflowDefinition.entity_type == key).all()
        item["workflow_count"] = len(wfs)
        item["has_published_workflow"] = any(w.status == "published" for w in wfs)
        try:
            item["record_count"] = db.query(DynamicEntity).filter(DynamicEntity.entity_type == key).count()
        except Exception:
            item["record_count"] = 0

        return {"success": True, "entity_type": item}


def entity_type_create(
    name: str,
    display_name: str,
    description: Optional[str] = "",
    icon: Optional[str] = "Layers",
    fields: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Register a new entity type in the platform.

    Optionally initializes field schemas, default form layout, and version history.

    Args:
        name: Unique slug identifier (e.g. 'incident_report')
        display_name: Human readable label (e.g. 'Incident Report')
        description: Explanatory description
        icon: Lucide icon identifier (default 'Layers')
        fields: Optional list of field definitions. One choice is field_type "select"
            plus option_list_key of a published list. Many choices is field_type
            "checkbox_group", or multiple true. Do not paste list items into
            select_options when option_list_key is set. The form is built from
            these fields and keeps the list.
    """
    with get_db_session() as db:
        key = _slugify(name)
        if not key or len(key) < 2:
            return {"success": False, "error": "Entity type identifier must contain at least 2 alphanumeric characters"}

        existing = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == key).first()
        if existing:
            return {"success": False, "error": f"Entity type '{key}' already exists"}

        new_et = EntityTypeDefinition(
            name=key,
            display_name=display_name.strip(),
            description=description.strip() if description else "",
            icon=icon or "Layers",
            is_system=False,
        )
        db.add(new_et)

        if fields:
            layout_items = []
            y = 0
            for f in fields:
                fname = _field_slug(f.get("field_name", ""))
                multiple = f.get("multiple", f.get("allow_multiple"))
                if multiple is not None:
                    multiple = bool(multiple)
                ftype = normalize_registry_type(f.get("field_type", "text"), multiple)
                if ftype not in VALID_FIELD_TYPES:
                    return {"success": False, "error": f"Invalid field_type '{f.get('field_type')}'. Allowed types: {sorted(list(VALID_FIELD_TYPES))}. Use checkbox_group or multiple=true for more than one choice."}
                flabel = f.get("label") or _humanize(fname)
                freq = bool(f.get("required"))
                list_key = (f.get("option_list_key") or "").strip().lower() or None
                foptions = [] if list_key else clean_options(f.get("select_options"))

                db.add(EntityField(
                    entity_type=key,
                    field_name=fname,
                    field_type=ftype,
                    label=flabel,
                    required=freq,
                    select_options=foptions or None,
                    option_list_key=list_key,
                    reference_entity_type=f.get("reference_entity_type"),
                    reference_multiple=bool(f.get("reference_multiple")),
                ))
                item = layout_item_for_field(
                    field_name=fname,
                    field_type=ftype,
                    label=flabel,
                    required=freq,
                    select_options=foptions,
                    option_list_key=list_key,
                    y=y,
                )
                layout_items.append(item)
                y += int(item["h"])

            db.add(EntityForm(
                entity_type=key,
                cols=12,
                row_height=40,
                layout=layout_items,
                sections=[],
            ))
        else:
            db.add(EntityField(entity_type=key, field_name="title", field_type="text", required=True))
            db.add(EntityField(entity_type=key, field_name="description", field_type="text", required=False))
            db.add(EntityForm(
                entity_type=key,
                cols=12,
                row_height=40,
                layout=[
                    {"i": "title", "x": 0, "y": 0, "w": 12, "h": 2, "label": "Title", "fieldType": "text", "required": True},
                    {"i": "description", "x": 0, "y": 2, "w": 12, "h": 3, "label": "Description", "fieldType": "long_text", "required": False},
                ],
                sections=[],
            ))

        db.add(EntityTypeVersion(
            id=generate_uuid(),
            name=key,
            version_number=1,
            version_label="v1",
            display_name=new_et.display_name,
            description=new_et.description,
            icon=new_et.icon,
            fields_snapshot=[f.to_dict() for f in db.query(EntityField).filter(EntityField.entity_type == key).all()],
            created_at=utc_now(),
        ))
        db.commit()
        db.refresh(new_et)

        return {"success": True, "entity_type": new_et.to_dict()}


def _child_links(children: List[Dict[str, Any]]) -> Dict[str, Any]:
    cleaned = []
    for child in children:
        if not isinstance(child, dict):
            return {"error": "Each child is an entity type and a link field."}
        entity_type = str(child.get("entity_type") or "").strip().lower()
        link_field = str(child.get("link_field") or "").strip().lower()
        if not entity_type or not link_field:
            return {"error": "Each child needs an entity type and a link field."}
        cleaned.append({"entity_type": entity_type, "link_field": link_field})
    return {"children": cleaned}


def _list_columns(columns: List[Dict[str, Any]]) -> Dict[str, Any]:
    cleaned = []
    for column in columns:
        if not isinstance(column, dict):
            return {"error": "Each list column has a source and a key."}
        source = str(column.get("source") or "").strip().lower()
        key = str(column.get("key") or "").strip()
        if source not in ("builtin", "field") or not key:
            return {"error": "A list column source is builtin or field, and it needs a key."}
        cleaned.append({"source": source, "key": key})
    return {"columns": cleaned}


def entity_type_update(
    name: str,
    display_name: Optional[str] = None,
    description: Optional[str] = None,
    icon: Optional[str] = None,
    children: Optional[List[Dict[str, Any]]] = None,
    list_columns: Optional[List[Dict[str, Any]]] = None,
    validation_conditions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Update an entity type: its name, the child records edited on it, the records-list
    columns, and the checks that must pass before a record is kept.

    Args:
        name: Slug of the entity type (e.g. 'workorder')
        display_name: New display name
        description: New description
        icon: New icon identifier
        children: Child entities shown on the record, each {entity_type, link_field}
        list_columns: Records-list columns, each {source: builtin|field, key}
        validation_conditions: Condition ids that must pass before a record is saved
    """
    with get_db_session() as db:
        key = name.strip().lower()
        et = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == key).first()
        if not et:
            return {"success": False, "error": f"Entity type '{name}' not found"}

        new_display = display_name.strip() if display_name is not None and display_name.strip() else et.display_name
        new_desc = description.strip() if description is not None else et.description
        new_icon = icon.strip() if icon is not None else et.icon
        new_children = et.children or []
        new_columns = et.list_columns or []
        new_checks = et.validation_conditions or []

        if children is not None:
            parsed = _child_links(children)
            if "error" in parsed:
                return {"success": False, "error": parsed["error"]}
            new_children = parsed["children"]
        if list_columns is not None:
            parsed = _list_columns(list_columns)
            if "error" in parsed:
                return {"success": False, "error": parsed["error"]}
            new_columns = parsed["columns"]
        if validation_conditions is not None:
            if any(not str(item).strip() for item in validation_conditions):
                return {"success": False, "error": "Each check is a condition id."}
            new_checks = [str(item).strip() for item in validation_conditions]

        has_changed = (
            et.display_name != new_display
            or (et.description or "").strip() != (new_desc or "").strip()
            or (et.icon or "").strip() != (new_icon or "").strip()
            or (et.children or []) != new_children
            or (et.list_columns or []) != new_columns
            or (et.validation_conditions or []) != new_checks
        )

        if has_changed:
            new_v = (et.version_number or 1) + 1
            et.version_number = new_v
            et.version_label = f"v{new_v}"
            et.display_name = new_display
            et.description = new_desc
            et.icon = new_icon
            et.children = new_children
            et.list_columns = new_columns
            et.validation_conditions = new_checks

            db.add(EntityTypeVersion(
                id=generate_uuid(),
                name=key,
                version_number=new_v,
                version_label=f"v{new_v}",
                display_name=et.display_name,
                description=et.description,
                icon=et.icon,
                fields_snapshot=[f.to_dict() for f in db.query(EntityField).filter(EntityField.entity_type == key).all()],
                created_at=utc_now(),
            ))
            db.commit()
            db.refresh(et)

        return {"success": True, "entity_type": et.to_dict()}


def entity_type_delete(name: str) -> Dict[str, Any]:
    """
    Safely delete an entity type and cleanly cascade cleanup of associated records,
    events, conditions, workflows, forms, and fields.

    Args:
        name: Slug of the entity type
    """
    with get_db_session() as db:
        key = name.strip().lower()
        et = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == key).first()
        if not et:
            return {"success": False, "error": f"Entity type '{name}' not found"}

        # 1. Cleanup associated dynamic records and events
        entity_ids = [r[0] for r in db.query(DynamicEntity.id).filter(DynamicEntity.entity_type == key).all()]
        if entity_ids:
            db.query(DynamicEntityEvent).filter(DynamicEntityEvent.entity_id.in_(entity_ids)).delete(synchronize_session=False)
        db.query(DynamicEntity).filter(DynamicEntity.entity_type == key).delete(synchronize_session=False)

        # 2. Cleanup conditions & condition version history
        cond_ids = [c[0] for c in db.query(ConditionDefinition.id).filter(ConditionDefinition.entity_type == key).all()]
        if cond_ids:
            db.query(ConditionVersion).filter(ConditionVersion.condition_id.in_(cond_ids)).delete(synchronize_session=False)
        db.query(ConditionDefinition).filter(ConditionDefinition.entity_type == key).delete(synchronize_session=False)

        # 3. Cleanup gate instances, workflows, forms, and fields
        db.query(GateInstance).filter(GateInstance.entity_type == key).delete(synchronize_session=False)
        db.query(WorkflowDefinition).filter(WorkflowDefinition.entity_type == key).delete(synchronize_session=False)
        db.query(EntityForm).filter(EntityForm.entity_type == key).delete(synchronize_session=False)
        db.query(EntityField).filter(EntityField.entity_type == key).delete(synchronize_session=False)

        # 4. Delete the entity type definition
        db.delete(et)
        db.commit()

        return {"success": True, "deleted": key}


def entity_fields_list(entity_type: Optional[str] = None) -> Dict[str, Any]:
    """
    List registered custom fields (optionally filtered by entity type) with delete-blocker analysis.

    Args:
        entity_type: Optional entity type slug
    """
    with get_db_session() as db:
        query = db.query(EntityField)
        if entity_type:
            query = query.filter(EntityField.entity_type == entity_type.strip().lower())
        fields = query.order_by(EntityField.entity_type, EntityField.field_name).all()

        results = []
        for f in fields:
            d = f.to_dict()
            d["blockers"] = _delete_field_blockers(db, f.entity_type, f.field_name)
            results.append(d)

        return {"success": True, "count": len(results), "fields": results}


def entity_field_create(
    entity_type: str,
    field_name: str,
    field_type: str,
    label: Optional[str] = None,
    required: bool = False,
    select_options: Optional[List[str]] = None,
    option_list_key: Optional[str] = None,
    reference_entity_type: Optional[str] = None,
    reference_multiple: bool = False,
    multiple: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Register a new custom field on an entity type.

    One choice from a published list: field_type "select" and option_list_key.
    Many choices: field_type "checkbox_group", or multiple=true. select stores
    one value. multiselect is accepted as checkbox_group.

    Args:
        entity_type: Slug of the entity type (e.g. 'workorder')
        field_name: Lowercase identifier (e.g. 'estimated_cost', 'priority')
        field_type: Data type. Use select for one choice, checkbox_group for many.
        label: Human readable label
        required: Whether the field is mandatory
        select_options: Inline choices. Leave empty when option_list_key is set.
        option_list_key: Published list key. The form uses this list.
        reference_entity_type: Target entity type if field_type is entity_reference
        reference_multiple: When true, a reference field stores many records
        multiple: When true, a choice field stores many values (checkbox_group)
    """
    with get_db_session() as db:
        key = entity_type.strip().lower()
        fname = _field_slug(field_name)

        field_type = normalize_registry_type(field_type, multiple)
        if field_type not in VALID_FIELD_TYPES:
            return {"success": False, "error": f"Invalid field_type '{field_type}'. Allowed types: {sorted(list(VALID_FIELD_TYPES))}. Use checkbox_group or multiple=true for more than one choice."}

        if fname in RESERVED_FIELD_NAMES:
            return {"success": False, "error": f"Field name '{fname}' is reserved by the platform"}

        existing = db.query(EntityField).filter(
            EntityField.entity_type == key,
            EntityField.field_name == fname,
        ).first()

        if existing:
            return {"success": False, "error": f"Field '{fname}' already exists for entity type '{key}'"}

        lbl = (label or _humanize(fname)).strip()
        list_key = option_list_key.strip().lower() if option_list_key else None
        opts = [] if list_key else clean_options(select_options)

        field = EntityField(
            entity_type=key,
            field_name=fname,
            field_type=field_type,
            label=lbl,
            required=bool(required),
            select_options=opts or None,
            option_list_key=list_key,
            reference_entity_type=reference_entity_type.strip().lower() if reference_entity_type else None,
            reference_multiple=bool(reference_multiple),
        )
        db.add(field)
        db.commit()
        db.refresh(field)

        return {"success": True, "field": field.to_dict()}


def _sync_choice_form(db, field: EntityField) -> None:
    """Copy a choice field's list and many-choice widget onto its form item."""
    if field.field_type not in CHOICE_REGISTRY:
        return
    form = db.query(EntityForm).filter(EntityForm.entity_type == field.entity_type).first()
    if not form or not form.layout:
        return
    updated, changed = align_layout(
        form.layout,
        field_name=field.field_name,
        field_type=field.field_type,
        option_list_key=field.option_list_key,
        select_options=field.select_options,
    )
    if changed:
        form.layout = updated
        flag_modified(form, "layout")


def entity_field_update(
    entity_type: str,
    field_name: str,
    field_type: Optional[str] = None,
    label: Optional[str] = None,
    required: Optional[bool] = None,
    select_options: Optional[List[str]] = None,
    option_list_key: Optional[str] = None,
    reference_entity_type: Optional[str] = None,
    reference_multiple: Optional[bool] = None,
    multiple: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Update a registered custom field schema.

    To attach a published list, set option_list_key. The form item picks up
    that list. To allow many choices, set field_type to checkbox_group or
    multiple=true. select stores one value.

    Args:
        entity_type: Slug of the entity type
        field_name: Identifier of the field
        field_type: New field type. select is one choice, checkbox_group is many.
        label: New label
        required: New required flag
        select_options: Inline choices. Ignored when a list key is set.
        option_list_key: Published list key. Replaces inline choices.
        reference_entity_type: New target entity reference
        reference_multiple: Whether a reference field stores one record or many
        multiple: When true, a choice field stores many values (checkbox_group)
    """
    with get_db_session() as db:
        key = entity_type.strip().lower()
        fname = field_name.strip().lower()

        field = db.query(EntityField).filter(
            EntityField.entity_type == key,
            EntityField.field_name == fname,
        ).first()

        if not field:
            return {"success": False, "error": f"Field '{fname}' not found on '{key}'"}

        choice_changed = False
        if field_type is not None or multiple is not None:
            next_type = normalize_registry_type(field_type or field.field_type, multiple)
            if next_type not in VALID_FIELD_TYPES:
                return {"success": False, "error": f"Invalid field_type '{next_type}'. Use checkbox_group or multiple=true for more than one choice."}
            field.field_type = next_type
            choice_changed = True

        if label is not None:
            field.label = label.strip() or None
        if required is not None:
            field.required = bool(required)
        if option_list_key is not None:
            field.option_list_key = option_list_key.strip().lower() or None
            if field.option_list_key:
                field.select_options = None
            choice_changed = True
        if select_options is not None and not field.option_list_key:
            field.select_options = clean_options(select_options)
            choice_changed = True
        elif select_options is not None:
            choice_changed = True
        if reference_entity_type is not None:
            field.reference_entity_type = reference_entity_type.strip().lower() or None
        if reference_multiple is not None:
            field.reference_multiple = bool(reference_multiple)

        if choice_changed:
            _sync_choice_form(db, field)

        db.commit()
        db.refresh(field)

        d = field.to_dict()
        d["blockers"] = _delete_field_blockers(db, key, fname)
        return {"success": True, "field": d}


def _field_item_names(item: Dict[str, Any]) -> set:
    names = {
        str(item.get("id") or "").strip().lower(),
        str(item.get("i") or "").strip().lower(),
        str(item.get("fieldName") or item.get("field_name") or "").strip().lower(),
    }
    i_val = str(item.get("i") or "").strip().lower()
    if i_val.startswith("field:"):
        names.add(i_val[6:])
    return {name for name in names if name}


def _detach_field_from_form(db, entity_type: str, field_name: str) -> None:
    form = db.query(EntityForm).filter(EntityForm.entity_type == entity_type).first()
    if not form or not form.layout:
        return
    kept = []
    for item in form.layout:
        if item.get("isHeader") or item.get("isGroup") or item.get("is_header") or item.get("is_group"):
            kept.append(item)
            continue
        if field_name in _field_item_names(item):
            continue
        kept.append(stop_filling(item, field_name))
    form.layout = kept
    flag_modified(form, "layout")


def entity_field_delete(entity_type: str, field_name: str) -> Dict[str, Any]:
    """
    Delete a custom field. A form that still shows the field is updated so the
    field is removed from the layout. A workflow or condition that uses the field
    still blocks the delete.

    Args:
        entity_type: Slug of the entity type
        field_name: Identifier of the field to delete
    """
    with get_db_session() as db:
        key = entity_type.strip().lower()
        fname = field_name.strip().lower()

        field = db.query(EntityField).filter(
            EntityField.entity_type == key,
            EntityField.field_name == fname,
        ).first()

        if not field:
            return {"success": False, "error": f"Field '{fname}' not found on '{key}'"}

        blockers = _delete_field_blockers(db, key, fname)
        other = [item for item in blockers if not item.startswith("Form layout item")]
        if other:
            return {
                "success": False,
                "error": f"Cannot delete field '{fname}' — it is referenced by: {', '.join(other[:8])}",
                "blockers": other,
            }
        if blockers:
            _detach_field_from_form(db, key, fname)

        db.delete(field)
        db.commit()
        return {"success": True, "deleted_field": fname, "entity_type": key}
