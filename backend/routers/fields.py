import re
from typing import List, Optional, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.models.field_registry import (
    CATALOG_TARGETS,
    EntityField,
    FIELD_TYPES,
)
from backend.models.forms import EntityForm
from backend.models.workflow import WorkflowDefinition
from backend.models.conditions import ConditionDefinition
from backend.services.list_fill import labels_filling

router = APIRouter(prefix="/fields", tags=["Entity Fields Registry"])

VALID_FIELD_TYPES = FIELD_TYPES

RESERVED_FIELD_NAMES = {
    "id", "entity_type", "status", "workflow_version", "workflow_states",
    "version_label", "last_event_id", "created_at", "updated_at", "_workflow_status",
}

class EntityFieldRequest(BaseModel):
    entity_type: str
    field_name: str
    field_type: str  # 'text' | 'number' | 'date' | 'select' | 'entity_reference'
    label: Optional[str] = None
    required: bool = False
    select_options: Optional[List[str]] = []
    option_list_key: Optional[str] = None
    reference_entity_type: Optional[str] = None
    reference_multiple: bool = False
    autonumber_sequence: Optional[str] = None
    autonumber_level: Optional[str] = None

def _autonumber_binding(field_type: str, sequence: Optional[str], level: Optional[str]):
    name = (sequence or "").strip().upper()
    chosen = (level or "").strip().lower()
    if not name and not chosen:
        return None, None
    if field_type != "text":
        raise HTTPException(status_code=400, detail="Only a text field can follow a number sequence.")
    if not name or chosen not in ("organization", "site"):
        raise HTTPException(status_code=400, detail="Choose a sequence and whether it follows the organization or the site.")
    if not re.match(r"^[A-Z][A-Z0-9_]{0,49}$", name):
        raise HTTPException(status_code=400, detail="Sequence name must start with a letter and use only letters, numbers, and underscores.")
    return name, chosen


def normalize_reference(db: Session, field_type: str, reference_entity_type: Optional[str], reference_multiple: bool):
    """A reference field points at a catalog or an entity type, and stores one or many."""
    if field_type != "entity_reference":
        return None, False
    target = (reference_entity_type or "").strip().lower()
    if not target:
        raise HTTPException(status_code=400, detail="Choose what this reference field points at.")
    if target not in CATALOG_TARGETS:
        from backend.models.entity_type import EntityTypeDefinition
        exists = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == target).first()
        if not exists:
            raise HTTPException(status_code=400, detail=f"Reference target '{target}' does not exist")
    return target, bool(reference_multiple)


def _field_refs_in(obj: Any, field_name: str, refs: List[str], where: str) -> None:
    """Recursively finds explicit ``field`` references to ``field_name`` in a JSON tree."""
    fname_lower = field_name.strip().lower()
    if isinstance(obj, dict):
        f_val = str(obj.get("field") or "").strip().lower()
        rf_val = str(obj.get("relationship_field") or "").strip().lower()
        if f_val == fname_lower or rf_val == fname_lower:
            label = str(obj.get("label") or obj.get("type") or "rule")
            refs.append(f"{where}: {label}")
        for v in obj.values():
            _field_refs_in(v, field_name, refs, where)
    elif isinstance(obj, list):
        for v in obj:
            _field_refs_in(v, field_name, refs, where)

def _delete_blockers(db: Session, entity_type: str, field_name: str) -> List[str]:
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

        for it in form.layout:
            vis = it.get("visibilityCondition") or it.get("visibility_condition")
            if vis:
                vis_refs: List[str] = []
                _field_refs_in(vis, fname_lower, vis_refs, f"Form visibility condition on '{it.get('label') or it.get('i')}'")
                blockers.extend(vis_refs)

    for wf in db.query(WorkflowDefinition).filter(WorkflowDefinition.entity_type == entity_type.lower()).all():
        refs: List[str] = []
        _field_refs_in(wf.definition or {}, fname_lower, refs, f"Workflow '{wf.version_label}'")
        blockers.extend(refs)

    for cond in db.query(ConditionDefinition).filter(ConditionDefinition.entity_type == entity_type.lower()).all():
        refs = []
        _field_refs_in(cond.definition or {}, fname_lower, refs, f"Condition '{cond.label}'")
        blockers.extend(refs)

    return blockers

@router.get("")
def list_fields(entity_type: Optional[str] = Query(None), db: Session = Depends(get_db)):
    query = db.query(EntityField)
    if entity_type:
        query = query.filter(EntityField.entity_type == entity_type.lower())
    fields = query.order_by(EntityField.entity_type, EntityField.field_name).all()
    results = []
    for f in fields:
        d = f.to_dict()
        d["blockers"] = _delete_blockers(db, f.entity_type, f.field_name)
        results.append(d)
    return results

@router.post("")
def create_or_update_field(req: EntityFieldRequest, db: Session = Depends(get_db)):
    if req.field_type not in VALID_FIELD_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid field_type '{req.field_type}'. Allowed types: {VALID_FIELD_TYPES}"
        )

    entity_type = req.entity_type.lower()
    field_name = req.field_name.strip().lower()
    if not field_name or not re.match(r'^[a-z][a-z0-9_]*$', field_name):
        raise HTTPException(
            status_code=400,
            detail="field_name must start with a letter and contain only lowercase letters, numbers and underscores"
        )
    if field_name in RESERVED_FIELD_NAMES:
        raise HTTPException(status_code=400, detail=f"Field name '{field_name}' is reserved by the platform and cannot be used.")

    option_list_key = (req.option_list_key or "").strip().lower() or None
    sequence, level = _autonumber_binding(req.field_type, req.autonumber_sequence, req.autonumber_level)
    reference_entity_type, reference_multiple = normalize_reference(
        db, req.field_type, req.reference_entity_type, req.reference_multiple
    )

    entity_type = req.entity_type.lower()
    req.field_name = field_name

    field = db.query(EntityField).filter(
        EntityField.entity_type == entity_type,
        EntityField.field_name == field_name
    ).first()

    label = (req.label or "").strip() or None
    if field and field.label and not label:
        label = field.label

    if field:
        field.field_type = req.field_type
        field.label = label
        field.required = req.required
        field.select_options = req.select_options if not option_list_key else None
        field.option_list_key = option_list_key
        field.reference_entity_type = reference_entity_type
        field.reference_multiple = reference_multiple
        field.autonumber_sequence = sequence
        field.autonumber_level = level
    else:
        field = EntityField(
            entity_type=entity_type,
            field_name=field_name,
            field_type=req.field_type,
            label=label,
            required=req.required,
            select_options=req.select_options if not option_list_key else None,
            option_list_key=option_list_key,
            reference_entity_type=reference_entity_type,
            reference_multiple=reference_multiple,
            autonumber_sequence=sequence,
            autonumber_level=level,
        )
        db.add(field)

    db.commit()
    db.refresh(field)
    d = field.to_dict()
    d["blockers"] = _delete_blockers(db, field.entity_type, field.field_name)
    return d

@router.delete("/{entity_type}/{field_name}")
def delete_field(entity_type: str, field_name: str, db: Session = Depends(get_db)):
    key = entity_type.lower()
    fname = field_name.strip().lower()
    field = db.query(EntityField).filter(
        EntityField.entity_type == key,
        EntityField.field_name == fname
    ).first()
    if not field:
        raise HTTPException(status_code=404, detail="Field not found")

    blockers = _delete_blockers(db, key, fname)
    if blockers:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete field '{fname}' — it is referenced by: {', '.join(blockers[:8])}"
        )

    db.delete(field)
    db.commit()
    return {"deleted": True, "entity_type": key, "field_name": fname}
