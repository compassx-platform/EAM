import logging
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.database import get_db
from backend.models.escalation import EscalationDefinition, EscalationLog
from backend.models.base import utc_now
from backend.services.escalation_engine import (
    execute_single_escalation,
    run_all_active_escalations,
)
from backend.services.escalation_schedule import validate_cron
from backend.services.record_number_service import numbers_of

logger = logging.getLogger("escalations_router")
router = APIRouter(prefix="/escalations", tags=["escalations"])


class EscalationPointInput(BaseModel):
    id: Optional[str] = None
    elapsed_hours: float = 0.0
    reference_date_field: str = ""
    filter_status: Optional[List[str]] = None
    condition_id: Optional[str] = None
    actions: List[Dict[str, Any]] = Field(default_factory=list)


class EscalationCreateInput(BaseModel):
    id: Optional[str] = None
    name: str
    description: Optional[str] = ""
    entity_type: str = "*"
    status: str = "ACTIVE"
    applies_to: str = "entity"
    condition_id: Optional[str] = None
    condition_sql: Optional[str] = None
    schedule_cron: Optional[str] = "*/5 * * * *"
    check_interval_seconds: int = 5
    points: List[Dict[str, Any]] = Field(default_factory=list)


class EscalationUpdateInput(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    entity_type: Optional[str] = None
    status: Optional[str] = None
    applies_to: Optional[str] = None
    condition_id: Optional[str] = None
    condition_sql: Optional[str] = None
    schedule_cron: Optional[str] = None
    check_interval_seconds: Optional[int] = None
    points: Optional[List[Dict[str, Any]]] = None


POINT_FIELD_MESSAGE = (
    "Each escalation point needs reference_date_field, elapsed_hours, filter_status, and actions. "
    "reference_date_field is the record date to watch, such as valid_to. "
    "elapsed_hours is added to that date, and 0 means the moment the date is reached. "
    "filter_status is the list of statuses that match, such as [\"SUBMITTED\", \"APPROVED\"]. "
    "actions is a list of objects. "
    "TRANSITION_WORKFLOW uses event, for example EXPIRE. "
    "CHANGE_STATUS uses target_status. "
    "SEND_NOTIFICATION uses title, message, and target_role_id. "
    "UPDATE_FIELD uses field_name and field_value. "
    "REASSIGN_TASK uses target_role_id."
)


def _status_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, list):
        return [str(part).strip() for part in value if str(part).strip()]
    raise HTTPException(status_code=400, detail="filter_status must be a list of statuses")


def _normalize_action(action: Any) -> Dict[str, Any]:
    if not isinstance(action, dict):
        raise HTTPException(status_code=400, detail="Each escalation action must be an object")
    item = dict(action)
    if not item.get("event") and item.get("event_type"):
        item["event"] = item["event_type"]
    if not item.get("target_status") and item.get("status_value"):
        item["target_status"] = item["status_value"]
    return item


def prepare_points(points: Optional[List[Dict[str, Any]]], applies_to: str) -> Optional[List[Dict[str, Any]]]:
    """Store points in the shape the runner and the escalation form read."""
    if points is None:
        return None
    prepared: List[Dict[str, Any]] = []
    for raw in points:
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="Each escalation point must be an object")
        item = dict(raw)
        if not str(item.get("reference_date_field") or "").strip():
            for alias in ("reference_date", "date_field", "date"):
                if str(item.get(alias) or "").strip():
                    item["reference_date_field"] = str(item[alias]).strip()
                    break
        if not item.get("filter_status") and item.get("status_filter") is not None:
            item["filter_status"] = item.get("status_filter")
        item["filter_status"] = _status_list(item.get("filter_status"))
        if item.get("elapsed_hours") is None and item.get("offset_minutes") is not None:
            try:
                item["elapsed_hours"] = float(item["offset_minutes"]) / 60.0
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="offset_minutes must be a number") from exc
        if item.get("elapsed_hours") is None:
            item["elapsed_hours"] = 0
        else:
            try:
                item["elapsed_hours"] = float(item["elapsed_hours"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="elapsed_hours must be a number of hours") from exc
        actions = list(item.get("actions") or [])
        if not actions and (item.get("event") or item.get("event_type") or item.get("action")):
            event = item.get("event") or item.get("event_type") or "EXPIRE"
            action_type = item.get("action_type") or "TRANSITION_WORKFLOW"
            if str(item.get("action") or "").lower() in ("notify", "notification"):
                action_type = "SEND_NOTIFICATION"
            actions = [{"action_type": action_type, "event": event}]
        item["actions"] = [_normalize_action(action) for action in actions]
        reference = str(item.get("reference_date_field") or "").strip()
        item["reference_date_field"] = reference
        for leftover in (
            "schedule_cron",
            "check_interval_seconds",
            "condition_sql",
            "status_filter",
            "offset_minutes",
            "reference_date",
            "date_field",
            "date",
            "event_type",
            "action",
            "action_type",
        ):
            item.pop(leftover, None)
        if (applies_to or "entity") != "task_assignment" and not reference:
            raise HTTPException(status_code=400, detail=POINT_FIELD_MESSAGE)
        prepared.append(item)
    return prepared


def _check_schedule(schedule_cron: Optional[str], check_interval_seconds: Optional[int]) -> Optional[str]:
    if check_interval_seconds is not None and int(check_interval_seconds) < 1:
        raise HTTPException(status_code=400, detail="check_interval_seconds must be at least 1")
    if schedule_cron is None:
        return None
    try:
        return validate_cron(schedule_cron)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
def list_escalations(
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Lists all configured escalations with optional filters."""
    query = db.query(EscalationDefinition)
    if entity_type and entity_type != "*":
        query = query.filter(EscalationDefinition.entity_type.in_([entity_type.lower(), "*"]))
    if status:
        query = query.filter(EscalationDefinition.status == status.upper())
    
    records = query.order_by(EscalationDefinition.is_system.desc(), EscalationDefinition.created_at.desc()).all()
    return [r.to_dict() for r in records]


@router.post("")
def create_escalation(
    payload: EscalationCreateInput,
    db: Session = Depends(get_db),
):
    """Creates a new Escalation record."""
    esc_id = (payload.id or payload.name.upper().replace(" ", "_")).strip()
    existing = db.query(EscalationDefinition).filter(EscalationDefinition.id == esc_id).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Escalation with ID '{esc_id}' already exists")

    applies_to = payload.applies_to or "entity"
    schedule_cron = _check_schedule(payload.schedule_cron or "*/5 * * * *", payload.check_interval_seconds)
    rec = EscalationDefinition(
        id=esc_id,
        name=payload.name,
        description=payload.description or "",
        entity_type=payload.entity_type.lower(),
        status=payload.status.upper() if payload.status else "ACTIVE",
        applies_to=applies_to,
        condition_id=payload.condition_id,
        condition_sql=payload.condition_sql,
        schedule_cron=schedule_cron or "*/5 * * * *",
        check_interval_seconds=payload.check_interval_seconds or 5,
        points=prepare_points(payload.points or [], applies_to) or [],
        is_system=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec.to_dict()


def _with_record_numbers(db: Session, logs: List[EscalationLog]) -> List[dict]:
    numbers = numbers_of(db, [log.entity_id for log in logs])
    return [{**log.to_dict(), "record_number": numbers.get(log.entity_id)} for log in logs]


@router.get("/logs")
def list_all_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Returns recent escalation execution logs across the system."""
    logs = db.query(EscalationLog).order_by(desc(EscalationLog.execution_time)).limit(limit).all()
    return _with_record_numbers(db, logs)


@router.post("/run-all")
def run_all(db: Session = Depends(get_db)):
    """Manually triggers a check across all active escalations."""
    results = run_all_active_escalations(db)
    return {
        "executed": True,
        "triggered_count": len(results),
        "results": results,
    }


@router.get("/{escalation_id}")
def get_escalation(escalation_id: str, db: Session = Depends(get_db)):
    """Fetches a specific escalation by ID."""
    rec = db.query(EscalationDefinition).filter(EscalationDefinition.id == escalation_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Escalation '{escalation_id}' not found")
    return rec.to_dict()


@router.put("/{escalation_id}")
def update_escalation(
    escalation_id: str,
    payload: EscalationUpdateInput,
    db: Session = Depends(get_db),
):
    """Updates an existing escalation."""
    rec = db.query(EscalationDefinition).filter(EscalationDefinition.id == escalation_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Escalation '{escalation_id}' not found")

    if payload.name is not None:
        rec.name = payload.name
    if payload.description is not None:
        rec.description = payload.description
    if payload.entity_type is not None:
        rec.entity_type = payload.entity_type.lower()
    if payload.status is not None:
        rec.status = payload.status.upper()
    if payload.applies_to is not None:
        rec.applies_to = payload.applies_to
    if payload.condition_id is not None:
        rec.condition_id = payload.condition_id or None
    if payload.condition_sql is not None:
        rec.condition_sql = payload.condition_sql or None
    if payload.schedule_cron is not None or payload.check_interval_seconds is not None:
        schedule_cron = _check_schedule(
            payload.schedule_cron if payload.schedule_cron is not None else rec.schedule_cron,
            payload.check_interval_seconds if payload.check_interval_seconds is not None else rec.check_interval_seconds,
        )
        if payload.schedule_cron is not None:
            rec.schedule_cron = schedule_cron
    if payload.check_interval_seconds is not None:
        rec.check_interval_seconds = payload.check_interval_seconds
    if payload.points is not None:
        applies_to = payload.applies_to or rec.applies_to or "entity"
        rec.points = prepare_points(payload.points, applies_to) or []

    rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return rec.to_dict()


@router.delete("/{escalation_id}")
def delete_escalation(escalation_id: str, db: Session = Depends(get_db)):
    """Deletes a user-defined escalation."""
    rec = db.query(EscalationDefinition).filter(EscalationDefinition.id == escalation_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Escalation '{escalation_id}' not found")
    if rec.is_system:
        raise HTTPException(status_code=400, detail="System escalations cannot be deleted (deactivate them instead)")

    db.delete(rec)
    db.commit()
    return {"deleted": True, "id": escalation_id}


@router.post("/{escalation_id}/activate")
def toggle_activate_escalation(
    escalation_id: str,
    active: bool = Query(True),
    db: Session = Depends(get_db),
):
    """Activates or deactivates an escalation."""
    rec = db.query(EscalationDefinition).filter(EscalationDefinition.id == escalation_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Escalation '{escalation_id}' not found")

    rec.status = "ACTIVE" if active else "INACTIVE"
    rec.updated_at = utc_now()
    db.commit()
    return {"id": rec.id, "status": rec.status}


@router.post("/{escalation_id}/run")
def run_single(escalation_id: str, db: Session = Depends(get_db)):
    """Manually executes a single escalation immediately."""
    rec = db.query(EscalationDefinition).filter(EscalationDefinition.id == escalation_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Escalation '{escalation_id}' not found")

    results = execute_single_escalation(db, rec)
    return {
        "escalation_id": escalation_id,
        "executed": True,
        "triggered_count": len(results),
        "results": results,
    }


@router.get("/{escalation_id}/logs")
def get_escalation_logs(
    escalation_id: str,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """Fetches execution logs for a specific escalation."""
    logs = (
        db.query(EscalationLog)
        .filter(EscalationLog.escalation_id == escalation_id)
        .order_by(desc(EscalationLog.execution_time))
        .limit(limit)
        .all()
    )
    return _with_record_numbers(db, logs)
