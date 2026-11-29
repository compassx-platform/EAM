import json
from datetime import datetime, time as dt_time
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.orm import Session
from backend.models.field_registry import EntityField
from backend.models.forms import EntityForm
from backend.services.list_service import get_latest_published

class FieldValidationError(Exception):
    def __init__(self, message: str, field_name: str = None):
        super().__init__(message)
        self.message = message
        self.field_name = field_name

TEXT_LIKE = {"text", "long_text", "email", "phone", "url"}
DATE_LIKE = {"date", "datetime"}
# Single-choice types validated against the field's option set.
SELECT_VALUE_TYPES = {"select", "selection", "dropdown"}


def _reference_entries(val: Any, multiple: bool) -> List[Tuple[str, str]]:
    """Ids stored on a reference field. Asset values may also carry a site id."""
    raw = val
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return []
        if text[0] in "[{":
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                raw = text
        else:
            raw = text
    rows = raw if isinstance(raw, list) else [raw]
    if not multiple and len(rows) > 1:
        rows = rows[:1]
    entries: List[Tuple[str, str]] = []
    for item in rows:
        if isinstance(item, dict):
            ident = item.get("asset_id") or item.get("id") or item.get("classstructure_id") or item.get("company") or item.get("person_id")
            site = item.get("site_id") or ""
            if ident and str(ident).strip():
                entries.append((str(ident).strip(), str(site).strip()))
        elif item is not None and str(item).strip():
            entries.append((str(item).strip(), ""))
    return entries


def _require_reference(db: Session, field_name: str, target: str, ident: str, site_id: str) -> None:
    if target == "person":
        from backend.models.person import Person
        person = db.query(Person).filter(Person.person_id == ident.strip().upper()).first()
        if not person:
            raise FieldValidationError(f"Referenced person '{ident}' does not exist", field_name=field_name)
        if person.status != "ACTIVE":
            raise FieldValidationError(f"Referenced person '{ident}' is not ACTIVE", field_name=field_name)
        return
    if target == "person_group":
        from backend.models.person import PersonGroup
        group = db.query(PersonGroup).filter(PersonGroup.group_name == ident.strip().upper()).first()
        if not group:
            raise FieldValidationError(f"Referenced person group '{ident}' does not exist", field_name=field_name)
        return
    if target == "asset":
        from backend.models.asset_hierarchy import Asset
        query = db.query(Asset).filter(Asset.asset_id == ident.strip())
        if site_id:
            query = query.filter(Asset.site_id == site_id.strip())
        if query.first() is None:
            raise FieldValidationError(f"Referenced asset '{ident}' does not exist", field_name=field_name)
        return
    if target == "classification":
        from backend.models.classification import Classification
        row = db.query(Classification).filter(Classification.classstructure_id == ident.strip().upper()).first()
        if row is None:
            raise FieldValidationError(f"Referenced classification '{ident}' does not exist", field_name=field_name)
        return
    if target == "company":
        from backend.models.organization import CompanyOrg
        row = db.query(CompanyOrg).filter(CompanyOrg.company == ident.strip().upper()).first()
        if row is None:
            raise FieldValidationError(f"Referenced company '{ident}' does not exist", field_name=field_name)
        return
    if target:
        from backend.models.entities import DynamicEntity
        row = db.query(DynamicEntity).filter(
            DynamicEntity.entity_type == target,
            DynamicEntity.id == ident.strip(),
        ).first()
        if not row:
            raise FieldValidationError(f"Referenced {target} '{ident}' does not exist", field_name=field_name)

def _valid_options(field: EntityField, db: Session, form_item: Optional[dict] = None) -> List[str]:
    """Options for a select-style field — resolved from the form layout item first
    (the form builder is now the source of choice configuration), falling back to
    the legacy registry inline list or published list."""
    if form_item:
        list_key = form_item.get("optionsList") or form_item.get("options_list")
        if list_key:
            published = get_latest_published(db, str(list_key).strip().lower())
            if published:
                return [str(item) for item in (published.items or [])]
        opts = form_item.get("options") or form_item.get("select_options")
        if opts is not None:
            return [str(o).strip() for o in opts if str(o).strip()]
    if field.option_list_key:
        published = get_latest_published(db, field.option_list_key)
        if published:
            return [str(item) for item in (published.items or [])]
    return field.select_options or []

def validate_custom_fields(
    db: Session,
    entity_type: str,
    custom_fields: Dict[str, Any],
    is_create: bool = False
) -> Dict[str, Any]:
    """
    Validates custom_fields against registered EntityField schemas and active Form layout.
    Returns the sanitized/normalized custom_fields dict.
    """
    fields = db.query(EntityField).filter(EntityField.entity_type == entity_type.lower()).all()
    field_map = {f.field_name: f for f in fields}

    # Check if a custom form layout exists for this entity type
    form = db.query(EntityForm).filter(EntityForm.entity_type == entity_type.lower()).first()
    has_form_layout = bool(form and form.layout and len(form.layout) > 0)
    form_item_map: Dict[str, dict] = {}
    if has_form_layout:
        for item in form.layout:
            fname = item.get("fieldName") or item.get("field_name") or item.get("i")
            if fname:
                form_item_map[str(fname)] = item

    cleaned_fields = dict(custom_fields or {})

    if has_form_layout:
        # Validate required fields as defined by the active form layout
        for item in form.layout:
            if item.get("isHeader") or item.get("isGroup"):
                continue
            fname = item.get("fieldName") or item.get("field_name") or item.get("i")
            if not fname:
                continue
            is_req = bool(item.get("required"))
            val = cleaned_fields.get(fname)
            if is_req and is_create:
                if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and len(val) == 0):
                    label = item.get("label") or fname
                    raise FieldValidationError(f"Field '{label}' is required for {entity_type}", field_name=fname)
    else:
        # Fall back to entity field registry required flags
        for f in fields:
            val = cleaned_fields.get(f.field_name)
            if f.required and is_create and (val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and len(val) == 0)):
                raise FieldValidationError(f"Field '{f.field_name}' is required for {entity_type}", field_name=f.field_name)

    # Type validation for provided values
    for f in fields:
        val = cleaned_fields.get(f.field_name)
        if val is None or val == "":
            continue

        if f.field_type == "number":
            try:
                cleaned_fields[f.field_name] = float(val) if "." in str(val) else int(val)
            except (ValueError, TypeError):
                raise FieldValidationError(f"Field '{f.field_name}' must be a number, got '{val}'", field_name=f.field_name)

        elif f.field_type == "boolean":
            if isinstance(val, bool):
                cleaned_fields[f.field_name] = val
            elif isinstance(val, str):
                low = val.strip().lower()
                if low in ("true", "yes", "1"):
                    cleaned_fields[f.field_name] = True
                elif low in ("false", "no", "0"):
                    cleaned_fields[f.field_name] = False
                else:
                    cleaned_fields[f.field_name] = bool(val)
            else:
                cleaned_fields[f.field_name] = bool(val)

        elif f.field_type in TEXT_LIKE or f.field_type == "checkbox_group":
            cleaned_fields[f.field_name] = str(val)

        elif f.field_type in SELECT_VALUE_TYPES:
            valid_options = _valid_options(f, db, form_item_map.get(f.field_name))
            if valid_options and str(val) not in valid_options:
                raise FieldValidationError(
                    f"Invalid option '{val}' for field '{f.field_name}'. Allowed: {valid_options}",
                    field_name=f.field_name
                )
            cleaned_fields[f.field_name] = str(val)

        elif f.field_type in DATE_LIKE:
            try:
                if isinstance(val, str):
                    datetime.fromisoformat(val.replace("Z", "+00:00"))
                cleaned_fields[f.field_name] = str(val)
            except ValueError:
                raise FieldValidationError(f"Field '{f.field_name}' must be a valid ISO date, got '{val}'", field_name=f.field_name)

        elif f.field_type == "time":
            try:
                if isinstance(val, str):
                    dt_time.fromisoformat(val)
                cleaned_fields[f.field_name] = str(val)
            except ValueError:
                raise FieldValidationError(f"Field '{f.field_name}' must be a valid time (HH:MM:SS), got '{val}'", field_name=f.field_name)

        elif f.field_type == "entity_reference":
            multiple = bool(getattr(f, "reference_multiple", False))
            entries = _reference_entries(val, multiple)
            if not entries:
                cleaned_fields[f.field_name] = "[]" if multiple else None
                continue
            ref_target = (f.reference_entity_type or "").strip().lower()
            for ident, site_id in entries:
                _require_reference(db, f.field_name, ref_target, ident, site_id)
            cleaned_fields[f.field_name] = val

    _enforce_validation_conditions(db, entity_type, cleaned_fields)
    return cleaned_fields


def _subject_field(definition: Optional[dict]) -> Optional[str]:
    for rule in (definition or {}).get("rules") or []:
        if not isinstance(rule, dict):
            continue
        if "group" in rule:
            found = _subject_field(rule.get("group") or {})
            if found:
                return found
            continue
        field = str(rule.get("field") or "").strip()
        if field:
            return field
    return None


def _enforce_validation_conditions(db: Session, entity_type: str, custom_fields: Dict[str, Any]) -> None:
    """A condition attached to the entity must pass before the record is kept."""
    from backend.models.conditions import ConditionDefinition
    from backend.models.entity_type import EntityTypeDefinition
    from backend.services.condition_evaluator import evaluate_condition

    et = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == entity_type.lower()).first()
    ids = list((et.validation_conditions or []) if et else [])
    if not ids:
        return
    for cid in ids:
        cond = db.query(ConditionDefinition).filter(ConditionDefinition.id == cid).first()
        if not cond:
            continue
        result = evaluate_condition(db, cond, custom_fields, actor_id="", actor_type="human", actor_roles=[])
        if not result.passed:
            raise FieldValidationError(result.label, field_name=_subject_field(cond.definition))
