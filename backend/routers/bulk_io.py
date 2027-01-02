"""CSV export, templates, and bulk import for portal master data and records."""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.asset_hierarchy import Asset, Location
from backend.models.classification import Classification
from backend.models.entities import DynamicEntity
from backend.models.entity_type import EntityTypeDefinition
from backend.models.field_registry import EntityField
from backend.models.organization import Site
from backend.models.person import Person
from backend.routers.persons import PERSON_ID_RE
from backend.services.command_handler import CommandError, create_entity
from backend.services.field_validator import FieldValidationError, validate_custom_fields
from backend.services.record_number_service import find_by_number

router = APIRouter(prefix="/api/bulk", tags=["Bulk CSV Import Export"])

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 10000

LOCATION_COLUMNS = [
    "site_id",
    "location_id",
    "parent_location_id",
    "description",
    "type",
    "status",
    "gl_account",
]
ASSET_COLUMNS = [
    "site_id",
    "asset_id",
    "name",
    "location_id",
    "parent_asset_id",
    "description",
    "serial_num",
    "manufacturer",
    "model",
    "status",
]
HIERARCHY_COLUMNS = ["kind"] + LOCATION_COLUMNS + [col for col in ASSET_COLUMNS if col not in LOCATION_COLUMNS]
CLASSIFICATION_COLUMNS = [
    "classification_id",
    "classstructure_id",
    "parent_classstructure_id",
    "description",
    "use_with",
    "status",
]
PERSON_COLUMNS = [
    "person_id",
    "display_name",
    "first_name",
    "last_name",
    "primary_email",
    "phone",
    "site",
    "supervisor_id",
    "status",
]


def _csv_safe(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    if text[:1] in {"=", "+", "-", "@"}:
        return f"'{text}"
    return value


def _csv_unescape(value: str) -> str:
    if len(value) >= 2 and value[0] == "'" and value[1] in {"=", "+", "-", "@"}:
        return value[1:]
    return value


def _csv_response(filename: str, columns: List[str], rows: Iterable[Dict[str, Any]]) -> Response:
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: _csv_safe(row.get(column)) for column in columns})
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _read_csv(upload: UploadFile) -> List[Dict[str, str]]:
    raw = upload.file.read(MAX_CSV_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status_code=400, detail="The CSV file is larger than 5 MB.")
    name = (upload.filename or "").lower()
    if name.endswith(".xlsx") or name.endswith(".xls"):
        raise HTTPException(
            status_code=400,
            detail="Save the spreadsheet as CSV, then import that file. Excel can open the exported CSV directly.",
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="The CSV file has no header row.")
    rows = []
    for row in reader:
        cleaned = {
            (key or "").strip(): _csv_unescape((value or "").strip())
            for key, value in row.items()
            if key
        }
        if any(cleaned.values()):
            cleaned["_line"] = str(reader.line_num)
            rows.append(cleaned)
        if len(rows) > MAX_CSV_ROWS:
            raise HTTPException(status_code=400, detail="The CSV file has more than 10,000 data rows.")
    return rows


def _row_line(row: Dict[str, str], fallback: int) -> int:
    try:
        return int(row.get("_line") or fallback)
    except ValueError:
        return fallback


def _cell(row: Dict[str, str], *names: str) -> str:
    for name in names:
        if row.get(name):
            return row[name]
    return ""


def _walks_into_cycle(start_id: Optional[str], node_id: str, parent_of) -> bool:
    seen = set()
    current = start_id
    while current:
        if current == node_id or current in seen:
            return True
        seen.add(current)
        current = parent_of(current)
    return False


def _result(created: int, updated: int, skipped: int, errors: List[str]) -> Dict[str, Any]:
    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    }


def _record_fields(db: Session, entity_type: str) -> List[str]:
    fields = (
        db.query(EntityField)
        .filter(EntityField.entity_type == entity_type)
        .order_by(EntityField.field_name.asc())
        .all()
    )
    return [field.field_name for field in fields]


def _record_columns(fields: List[str]) -> List[str]:
    """The short ID has its own column, unless the company already has a field with that name."""
    return [name for name in ("id", "record_number", "status") if name not in fields] + fields


def _dataset_or_404(dataset: str) -> str:
    key = (dataset or "").strip().lower()
    if key not in {"hierarchy", "locations", "assets", "classifications", "persons", "records"}:
        raise HTTPException(status_code=404, detail=f"Unknown bulk dataset '{dataset}'.")
    return key


@router.get("/{dataset}/template")
def download_template(
    dataset: str,
    entity_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    key = _dataset_or_404(dataset)
    if key == "records":
        entity_key = _require_entity_type(db, entity_type)
        columns = _record_columns(_record_fields(db, entity_key))
        sample = {column: "" for column in columns}
        return _csv_response(f"{entity_key}-template.csv", columns, [sample])
    columns, samples, filename = _static_template(key)
    return _csv_response(filename, columns, samples)


@router.get("/{dataset}/export")
def export_dataset(
    dataset: str,
    entity_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    key = _dataset_or_404(dataset)
    if key == "locations":
        rows = [loc.to_dict() for loc in db.query(Location).order_by(Location.site_id, Location.location_id).all()]
        return _csv_response("locations.csv", LOCATION_COLUMNS, rows)
    if key == "assets":
        rows = [asset.to_dict() for asset in db.query(Asset).order_by(Asset.site_id, Asset.asset_id).all()]
        return _csv_response("assets.csv", ASSET_COLUMNS, rows)
    if key == "hierarchy":
        rows: List[Dict[str, Any]] = []
        for loc in db.query(Location).order_by(Location.site_id, Location.location_id).all():
            item = loc.to_dict()
            item["kind"] = "LOCATION"
            rows.append(item)
        for asset in db.query(Asset).order_by(Asset.site_id, Asset.asset_id).all():
            item = asset.to_dict()
            item["kind"] = "ASSET"
            rows.append(item)
        return _csv_response("asset-hierarchy.csv", HIERARCHY_COLUMNS, rows)
    if key == "classifications":
        rows = []
        for item in db.query(Classification).order_by(Classification.hierarchy_path).all():
            data = item.to_dict(include_attributes=False)
            data["use_with"] = ",".join(data.get("use_with") or [])
            rows.append(data)
        return _csv_response("classifications.csv", CLASSIFICATION_COLUMNS, rows)
    if key == "persons":
        rows = [person.to_dict() for person in db.query(Person).order_by(Person.person_id).all()]
        return _csv_response("persons.csv", PERSON_COLUMNS, rows)
    entity_key = _require_entity_type(db, entity_type)
    fields = _record_fields(db, entity_key)
    rows = []
    for entity in (
        db.query(DynamicEntity)
        .filter(DynamicEntity.entity_type == entity_key)
        .order_by(DynamicEntity.updated_at.desc())
        .all()
    ):
        data = entity.to_dict()
        custom = data.get("custom_fields") or {}
        row = {"id": data.get("id"), "record_number": data.get("record_number"), "status": data.get("status")}
        rows.append({**row, **{name: custom.get(name) for name in fields}})
    return _csv_response(f"{entity_key}-records.csv", _record_columns(fields), rows)


@router.post("/{dataset}/import")
async def import_dataset(
    dataset: str,
    file: UploadFile = File(...),
    entity_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    key = _dataset_or_404(dataset)
    rows = _read_csv(file)
    if key == "locations":
        return _import_locations(db, rows)
    if key == "assets":
        return _import_assets(db, rows)
    if key == "hierarchy":
        location_rows = [
            row for row in rows
            if _cell(row, "kind", "record_type").upper() in {"", "LOCATION"}
            and _cell(row, "location_id")
            and (_cell(row, "kind", "record_type").upper() == "LOCATION" or not _cell(row, "asset_id"))
        ]
        asset_rows = [
            row for row in rows
            if _cell(row, "kind", "record_type").upper() == "ASSET"
            or (_cell(row, "kind", "record_type").upper() != "LOCATION" and _cell(row, "asset_id"))
        ]
        leftover = [
            row for row in rows
            if row not in location_rows and row not in asset_rows
        ]
        loc_result = _import_locations(db, location_rows)
        asset_result = _import_assets(db, asset_rows)
        errors = loc_result["errors"] + asset_result["errors"]
        for row in leftover:
            errors.append(f"Row {_row_line(row, 0)}: set kind to LOCATION or ASSET.")
        return _result(
            loc_result["created"] + asset_result["created"],
            loc_result["updated"] + asset_result["updated"],
            loc_result["skipped"] + asset_result["skipped"] + len(leftover),
            errors,
        )
    if key == "classifications":
        return _import_classifications(db, rows)
    if key == "persons":
        return _import_persons(db, rows)
    return _import_records(db, _require_entity_type(db, entity_type), rows)


def _static_template(key: str) -> Tuple[List[str], List[Dict[str, str]], str]:
    if key == "locations":
        return LOCATION_COLUMNS, [{
            "site_id": "BEDFORD",
            "location_id": "PLANT",
            "parent_location_id": "",
            "description": "Main plant",
            "type": "OPERATING",
            "status": "OPERATING",
            "gl_account": "",
        }], "locations-template.csv"
    if key == "assets":
        return ASSET_COLUMNS, [{
            "site_id": "BEDFORD",
            "asset_id": "PUMP-01",
            "name": "Feed pump",
            "location_id": "PLANT",
            "parent_asset_id": "",
            "description": "",
            "serial_num": "",
            "manufacturer": "",
            "model": "",
            "status": "OPERATING",
        }], "assets-template.csv"
    if key == "hierarchy":
        return HIERARCHY_COLUMNS, [
            {
                "kind": "LOCATION",
                "site_id": "BEDFORD",
                "location_id": "PLANT",
                "parent_location_id": "",
                "description": "Main plant",
                "type": "OPERATING",
                "status": "OPERATING",
            },
            {
                "kind": "ASSET",
                "site_id": "BEDFORD",
                "asset_id": "PUMP-01",
                "name": "Feed pump",
                "location_id": "PLANT",
                "status": "OPERATING",
            },
        ], "asset-hierarchy-template.csv"
    if key == "classifications":
        return CLASSIFICATION_COLUMNS, [{
            "classification_id": "PUMP",
            "classstructure_id": "",
            "parent_classstructure_id": "",
            "description": "Pumps",
            "use_with": "ASSET,LOCATIONS",
            "status": "ACTIVE",
        }], "classifications-template.csv"
    return PERSON_COLUMNS, [{
        "person_id": "JANE.DOE",
        "display_name": "Jane Doe",
        "first_name": "Jane",
        "last_name": "Doe",
        "primary_email": "jane.doe@example.com",
        "phone": "",
        "site": "",
        "supervisor_id": "",
        "status": "ACTIVE",
    }], "persons-template.csv"


def _require_entity_type(db: Session, entity_type: Optional[str]) -> str:
    key = (entity_type or "").strip().lower()
    if not key:
        raise HTTPException(status_code=400, detail="entity_type is required for record import and export.")
    exists = db.query(EntityTypeDefinition).filter(EntityTypeDefinition.name == key).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Unknown entity type '{entity_type}'.")
    return key


def _import_locations(db: Session, rows: List[Dict[str, str]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[str] = []
    pending = [(_row_line(row, index), row) for index, row in enumerate(rows, start=2)]
    while pending:
        progressed = False
        next_pending = []
        for line, row in pending:
            site_id = _cell(row, "site_id").upper()
            location_id = _cell(row, "location_id").upper()
            if not site_id or not location_id:
                errors.append(f"Row {line}: site_id and location_id are required.")
                skipped += 1
                progressed = True
                continue
            site = db.query(Site).filter(Site.site_id == site_id).first()
            if not site:
                errors.append(f"Row {line}: site '{site_id}' does not exist.")
                skipped += 1
                progressed = True
                continue
            parent_id = _cell(row, "parent_location_id").upper() or None
            if parent_id == location_id:
                errors.append(f"Row {line}: location cannot be its own parent.")
                skipped += 1
                progressed = True
                continue
            if parent_id:
                parent = db.query(Location).filter(Location.site_id == site_id, Location.location_id == parent_id).first()
                if not parent:
                    next_pending.append((line, row))
                    continue
                if _walks_into_cycle(
                    parent_id,
                    location_id,
                    lambda current: (
                        db.query(Location)
                        .filter(Location.site_id == site_id, Location.location_id == current)
                        .first()
                        or Location()
                    ).parent_location_id,
                ):
                    errors.append(f"Row {line}: parent location '{parent_id}' would create a cycle.")
                    skipped += 1
                    progressed = True
                    continue
            existing = db.query(Location).filter(Location.site_id == site_id, Location.location_id == location_id).first()
            try:
                with db.begin_nested():
                    if existing:
                        existing.description = _cell(row, "description") or existing.description
                        if parent_id:
                            existing.parent_location_id = parent_id
                        if _cell(row, "type"):
                            existing.type = _cell(row, "type").upper()
                        if _cell(row, "status"):
                            existing.status = _cell(row, "status").upper()
                        if _cell(row, "gl_account"):
                            existing.gl_account = _cell(row, "gl_account")
                    else:
                        db.add(Location(
                            location_id=location_id,
                            site_id=site_id,
                            org_id=site.org_id,
                            parent_location_id=parent_id,
                            description=_cell(row, "description") or None,
                            type=(_cell(row, "type") or "OPERATING").upper(),
                            status=(_cell(row, "status") or "OPERATING").upper(),
                            gl_account=_cell(row, "gl_account") or None,
                        ))
                    db.flush()
                    if existing:
                        updated += 1
                    else:
                        created += 1
                progressed = True
            except Exception as exc:
                errors.append(f"Row {line}: {exc}")
                skipped += 1
                progressed = True
        if not progressed:
            for line, row in next_pending:
                errors.append(
                    f"Row {line}: parent location '{_cell(row, 'parent_location_id')}' was not found in site '{_cell(row, 'site_id')}'."
                )
                skipped += 1
            break
        pending = next_pending
    db.commit()
    return _result(created, updated, skipped, errors)


def _import_assets(db: Session, rows: List[Dict[str, str]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[str] = []
    pending = [(_row_line(row, index), row) for index, row in enumerate(rows, start=2)]
    while pending:
        progressed = False
        next_pending = []
        for line, row in pending:
            site_id = _cell(row, "site_id").upper()
            asset_id = _cell(row, "asset_id").upper()
            name = _cell(row, "name")
            if not site_id or not asset_id or not name:
                errors.append(f"Row {line}: site_id, asset_id, and name are required.")
                skipped += 1
                progressed = True
                continue
            site = db.query(Site).filter(Site.site_id == site_id).first()
            if not site:
                errors.append(f"Row {line}: site '{site_id}' does not exist.")
                skipped += 1
                progressed = True
                continue
            parent_id = _cell(row, "parent_asset_id").upper() or None
            if parent_id == asset_id:
                errors.append(f"Row {line}: asset cannot be its own parent.")
                skipped += 1
                progressed = True
                continue
            if parent_id:
                parent = db.query(Asset).filter(Asset.site_id == site_id, Asset.asset_id == parent_id).first()
                if not parent:
                    next_pending.append((line, row))
                    continue
                if _walks_into_cycle(
                    parent_id,
                    asset_id,
                    lambda current: (
                        db.query(Asset)
                        .filter(Asset.site_id == site_id, Asset.asset_id == current)
                        .first()
                        or Asset()
                    ).parent_asset_id,
                ):
                    errors.append(f"Row {line}: parent asset '{parent_id}' would create a cycle.")
                    skipped += 1
                    progressed = True
                    continue
            location_id = _cell(row, "location_id").upper() or None
            if location_id:
                location = db.query(Location).filter(Location.site_id == site_id, Location.location_id == location_id).first()
                if not location:
                    errors.append(f"Row {line}: location '{location_id}' was not found in site '{site_id}'.")
                    skipped += 1
                    progressed = True
                    continue
            existing = db.query(Asset).filter(Asset.site_id == site_id, Asset.asset_id == asset_id).first()
            try:
                with db.begin_nested():
                    if existing:
                        existing.name = name
                        if location_id:
                            existing.location_id = location_id
                        if parent_id:
                            existing.parent_asset_id = parent_id
                        existing.description = _cell(row, "description") or existing.description
                        existing.serial_num = _cell(row, "serial_num") or existing.serial_num
                        existing.manufacturer = _cell(row, "manufacturer") or existing.manufacturer
                        existing.model = _cell(row, "model") or existing.model
                        if _cell(row, "status"):
                            existing.status = _cell(row, "status").upper()
                    else:
                        db.add(Asset(
                            asset_id=asset_id,
                            site_id=site_id,
                            org_id=site.org_id,
                            location_id=location_id,
                            parent_asset_id=parent_id,
                            name=name,
                            description=_cell(row, "description") or None,
                            serial_num=_cell(row, "serial_num") or None,
                            manufacturer=_cell(row, "manufacturer") or None,
                            model=_cell(row, "model") or None,
                            status=(_cell(row, "status") or "OPERATING").upper(),
                        ))
                    db.flush()
                    if existing:
                        updated += 1
                    else:
                        created += 1
                progressed = True
            except Exception as exc:
                errors.append(f"Row {line}: {exc}")
                skipped += 1
                progressed = True
        if not progressed:
            for line, row in next_pending:
                errors.append(
                    f"Row {line}: parent asset '{_cell(row, 'parent_asset_id')}' was not found in site '{_cell(row, 'site_id')}'."
                )
                skipped += 1
            break
        pending = next_pending
    db.commit()
    return _result(created, updated, skipped, errors)


def _rebuild_classification_paths(db: Session) -> None:
    items = db.query(Classification).all()
    by_id = {item.classstructure_id: item for item in items}

    def path_for(node: Classification, seen: set[str]) -> str:
        if node.classstructure_id in seen:
            return node.classification_id
        seen.add(node.classstructure_id)
        parent_id = node.parent_classstructure_id
        if parent_id and parent_id in by_id:
            return f"{path_for(by_id[parent_id], seen)} \\ {node.classification_id}"
        return node.classification_id

    for item in items:
        item.hierarchy_path = path_for(item, set())


def _import_classifications(db: Session, rows: List[Dict[str, str]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[str] = []
    pending = [(_row_line(row, index), row) for index, row in enumerate(rows, start=2)]
    while pending:
        progressed = False
        next_pending = []
        for line, row in pending:
            classification_id = _cell(row, "classification_id").upper()
            description = _cell(row, "description")
            if not classification_id or not description:
                errors.append(f"Row {line}: classification_id and description are required.")
                skipped += 1
                progressed = True
                continue
            parent_id = _cell(row, "parent_classstructure_id").upper() or None
            classstructure_id = _cell(row, "classstructure_id").upper() or (
                f"{parent_id}_{classification_id}" if parent_id else f"CS_{classification_id}"
            )
            if parent_id and parent_id == classstructure_id:
                errors.append(f"Row {line}: classification cannot be its own parent.")
                skipped += 1
                progressed = True
                continue
            if parent_id:
                parent = db.query(Classification).filter(Classification.classstructure_id == parent_id).first()
                if not parent:
                    next_pending.append((line, row))
                    continue
                if _walks_into_cycle(
                    parent_id,
                    classstructure_id,
                    lambda current: (
                        db.query(Classification)
                        .filter(Classification.classstructure_id == current)
                        .first()
                        or Classification()
                    ).parent_classstructure_id,
                ):
                    errors.append(f"Row {line}: parent classification '{parent_id}' would create a cycle.")
                    skipped += 1
                    progressed = True
                    continue
            use_with = [part.strip().upper() for part in _cell(row, "use_with").split(",") if part.strip()] or ["ASSET", "LOCATIONS"]
            existing = db.query(Classification).filter(Classification.classstructure_id == classstructure_id).first()
            try:
                with db.begin_nested():
                    if existing:
                        existing.description = description
                        if parent_id:
                            existing.parent_classstructure_id = parent_id
                            parent = db.query(Classification).filter(Classification.classstructure_id == parent_id).first()
                            existing.hierarchy_path = (
                                f"{parent.hierarchy_path} \\ {existing.classification_id}"
                                if parent and parent.hierarchy_path
                                else existing.classification_id
                            )
                        if _cell(row, "use_with"):
                            existing.use_with = use_with
                        if _cell(row, "status"):
                            existing.status = _cell(row, "status").upper()
                    else:
                        hierarchy_path = classification_id
                        if parent_id:
                            parent = db.query(Classification).filter(Classification.classstructure_id == parent_id).first()
                            hierarchy_path = (
                                f"{parent.hierarchy_path} \\ {classification_id}"
                                if parent and parent.hierarchy_path
                                else classification_id
                            )
                        db.add(Classification(
                            classstructure_id=classstructure_id,
                            classification_id=classification_id,
                            parent_classstructure_id=parent_id,
                            description=description,
                            hierarchy_path=hierarchy_path,
                            use_with=use_with,
                            status=(_cell(row, "status") or "ACTIVE").upper(),
                        ))
                    db.flush()
                    if existing:
                        updated += 1
                    else:
                        created += 1
                progressed = True
            except Exception as exc:
                errors.append(f"Row {line}: {exc}")
                skipped += 1
                progressed = True
        if not progressed:
            for line, row in next_pending:
                errors.append(f"Row {line}: parent classification '{_cell(row, 'parent_classstructure_id')}' was not found.")
                skipped += 1
            break
        pending = next_pending
    _rebuild_classification_paths(db)
    db.commit()
    return _result(created, updated, skipped, errors)


def _import_persons(db: Session, rows: List[Dict[str, str]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[str] = []
    pending = [(_row_line(row, index), row) for index, row in enumerate(rows, start=2)]
    while pending:
        progressed = False
        next_pending = []
        for line, row in pending:
            display_name = _cell(row, "display_name")
            person_id = _cell(row, "person_id").upper()
            email = _cell(row, "primary_email").lower()
            if not display_name:
                errors.append(f"Row {line}: display_name is required.")
                skipped += 1
                progressed = True
                continue
            if not person_id:
                person_id = (email.split("@")[0] if email else display_name).upper().replace(" ", ".")
            if not PERSON_ID_RE.match(person_id):
                errors.append(f"Row {line}: person_id '{person_id}' is invalid.")
                skipped += 1
                progressed = True
                continue
            supervisor_id = _cell(row, "supervisor_id").upper() or None
            if supervisor_id == person_id:
                errors.append(f"Row {line}: a person cannot supervise themselves.")
                skipped += 1
                progressed = True
                continue
            if supervisor_id:
                supervisor = db.query(Person).filter(Person.person_id == supervisor_id).first()
                if not supervisor:
                    next_pending.append((line, row))
                    continue
                if (supervisor.status or "").upper() != "ACTIVE":
                    errors.append(f"Row {line}: supervisor '{supervisor_id}' is not ACTIVE.")
                    skipped += 1
                    progressed = True
                    continue
            if supervisor_id and _walks_into_cycle(
                supervisor_id,
                person_id,
                lambda current: (
                    db.query(Person).filter(Person.person_id == current).first() or Person()
                ).supervisor_id,
            ):
                errors.append(f"Row {line}: supervisor '{supervisor_id}' would create a cycle.")
                skipped += 1
                progressed = True
                continue
            if email:
                email_owner = (
                    db.query(Person)
                    .filter(Person.primary_email == email, Person.person_id != person_id)
                    .first()
                )
                if email_owner:
                    errors.append(f"Row {line}: email '{email}' is already used by '{email_owner.person_id}'.")
                    skipped += 1
                    progressed = True
                    continue
            existing = db.query(Person).filter(Person.person_id == person_id).first()
            try:
                with db.begin_nested():
                    if existing:
                        existing.display_name = display_name
                        existing.first_name = _cell(row, "first_name") or existing.first_name
                        existing.last_name = _cell(row, "last_name") or existing.last_name
                        existing.primary_email = email or existing.primary_email
                        existing.phone = _cell(row, "phone") or existing.phone
                        existing.site = _cell(row, "site") or existing.site
                        if supervisor_id:
                            existing.supervisor_id = supervisor_id
                        if _cell(row, "status"):
                            existing.status = _cell(row, "status").upper()
                    else:
                        db.add(Person(
                            person_id=person_id,
                            display_name=display_name,
                            first_name=_cell(row, "first_name") or None,
                            last_name=_cell(row, "last_name") or None,
                            primary_email=email or None,
                            phone=_cell(row, "phone") or None,
                            site=_cell(row, "site") or None,
                            supervisor_id=supervisor_id,
                            status=(_cell(row, "status") or "ACTIVE").upper(),
                            created_by="csv-import",
                        ))
                    db.flush()
                    if existing:
                        updated += 1
                    else:
                        created += 1
                progressed = True
            except Exception as exc:
                errors.append(f"Row {line}: {exc}")
                skipped += 1
                progressed = True
        if not progressed:
            for line, row in next_pending:
                errors.append(f"Row {line}: supervisor '{_cell(row, 'supervisor_id')}' was not found.")
                skipped += 1
            break
        pending = next_pending
    db.commit()
    return _result(created, updated, skipped, errors)


def _import_records(db: Session, entity_type: str, rows: List[Dict[str, str]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[str] = []
    reserved = {"id", "status", "entity_type", "workflow_stage", "workflow_version"}
    # The short ID names a record to update. It is never written, because EAM gives it out.
    has_number_column = "record_number" not in _record_fields(db, entity_type)
    if has_number_column:
        reserved.add("record_number")
    for index, row in enumerate(rows, start=2):
        line = _row_line(row, index)
        custom_fields = {
            key: value
            for key, value in row.items()
            if key not in reserved and key != "_line" and value != ""
        }
        record_id = _cell(row, "id")
        record_number = _cell(row, "record_number") if has_number_column else ""
        try:
            if record_id or record_number:
                if record_id:
                    entity = (
                        db.query(DynamicEntity)
                        .filter(DynamicEntity.entity_type == entity_type, DynamicEntity.id == record_id)
                        .first()
                    )
                else:
                    entity = next((r for r in find_by_number(db, record_number) if r.entity_type == entity_type), None)
                if entity:
                    merged = dict(entity.custom_fields or {})
                    merged.update(custom_fields)
                    entity.custom_fields = validate_custom_fields(
                        db=db,
                        entity_type=entity_type,
                        custom_fields=merged,
                        is_create=False,
                    )
                    db.commit()
                    updated += 1
                    continue
                errors.append(f"Row {line}: record '{record_id or record_number}' was not found.")
                skipped += 1
                continue
            create_entity(
                db=db,
                entity_type=entity_type,
                actor_id="csv-import",
                actor_type="human",
                custom_fields=custom_fields,
                commit=True,
            )
            created += 1
        except (CommandError, FieldValidationError) as exc:
            db.rollback()
            message = getattr(exc, "message", str(exc))
            errors.append(f"Row {line}: {message}")
            skipped += 1
        except Exception as exc:
            db.rollback()
            errors.append(f"Row {line}: {exc}")
            skipped += 1
    return _result(created, updated, skipped, errors)
