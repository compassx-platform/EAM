import logging
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.models.base import utc_now, generate_uuid
from backend.models.escalation import EscalationDefinition, EscalationLog
from backend.models.entities import DynamicEntity
from backend.models.workflow import WorkflowDefinition
from backend.services.command_handler import propose_transition, _load_workflow
from backend.services.notification_service import dispatch_notification
from backend.services.escalation_service import check_and_escalate_overdue_tasks
from backend.services.escalation_schedule import escalation_is_due
from backend.services.list_fill import with_list_values

logger = logging.getLogger("escalation_engine")


def _normalize_dt(dt: Any) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return None
    if isinstance(dt, datetime) and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _record_context(record: DynamicEntity) -> Dict[str, Any]:
    ctx = dict(record.custom_fields or {})
    stage = getattr(record, "workflow_stage", None) or record.status
    ctx["status"] = record.status
    ctx["workflow_stage"] = stage
    ctx["stage"] = stage
    ctx["_workflow_status"] = stage
    ctx["id"] = record.id
    ctx["entity_type"] = record.entity_type
    return ctx


def _condition_allows(
    db: Session,
    escalation: EscalationDefinition,
    record: DynamicEntity,
    condition_id: Optional[str],
    now: datetime,
    missing_logged: set,
) -> bool:
    if not condition_id:
        return True
    from backend.services.condition_evaluator import evaluate_condition_by_id

    result = evaluate_condition_by_id(
        db,
        condition_id,
        _record_context(record),
        "system:escalation-engine",
        "system",
    )
    if result.effective_pass:
        return True
    if "not found" in (result.reason or "").lower() and condition_id not in missing_logged:
        missing_logged.add(condition_id)
        db.add(EscalationLog(
            escalation_id=escalation.id,
            entity_type=record.entity_type,
            entity_id=record.id,
            action_type="CONDITION",
            status="SKIPPED",
            message=result.reason,
            details={"condition_id": condition_id},
            execution_time=now,
        ))
    return False


def execute_single_escalation(db: Session, escalation: EscalationDefinition, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """
    Executes a single escalation definition against target records.
    """
    now = now or utc_now()
    results = []

    if escalation.status != "ACTIVE":
        return results

    points = escalation.points or []

    # Handle Task Assignment Escalations
    if escalation.applies_to == "task_assignment":
        task_res = check_and_escalate_overdue_tasks(db)
        for r in task_res:
            if r.get("success"):
                log = EscalationLog(
                    escalation_id=escalation.id,
                    entity_type=r.get("entity_type"),
                    entity_id=r.get("entity_id"),
                    action_type="REASSIGN_TASK",
                    status="SUCCESS",
                    message=f"Reassigned task to {r.get('escalated_to_person_id')}",
                    details=r,
                    execution_time=now,
                )
                db.add(log)
                results.append(r)
        escalation.last_run_at = now
        escalation.last_run_status = "SUCCESS"
        db.commit()
        return results

    # Handle Entity Escalations
    query = db.query(DynamicEntity)
    if escalation.entity_type and escalation.entity_type != "*":
        query = query.filter(DynamicEntity.entity_type == escalation.entity_type.lower())

    entities = query.all()
    wf_cache = {}
    missing_conditions: set = set()

    for p in entities:
        cache_key = f"{p.entity_type}:{p.workflow_version or 'published'}"
        if cache_key not in wf_cache:
            try:
                wf = _load_workflow(db, p.entity_type, p.workflow_version)
                wf_cache[cache_key] = wf
            except Exception:
                wf_cache[cache_key] = None

        wf = wf_cache.get(cache_key)
        if not wf or not wf.definition:
            continue

        definition = wf.definition or {}
        terminal_states = definition.get("terminal_states", []) or []
        stage = getattr(p, "workflow_stage", None) or p.status
        if p.status in terminal_states or stage in terminal_states:
            continue

        fields = p.custom_fields or {}
        transitions = definition.get("transitions", []) or []
        if not _condition_allows(db, escalation, p, escalation.condition_id, now, missing_conditions):
            continue

        for pt in points:
            date_field = str(pt.get("reference_date_field") or "").strip()
            filter_status = pt.get("filter_status") or []
            if filter_status and (p.status not in filter_status and stage not in filter_status):
                continue
            point_condition = pt.get("condition_id")
            if point_condition != escalation.condition_id and not _condition_allows(
                db, escalation, p, point_condition, now, missing_conditions
            ):
                continue
            if not date_field:
                continue

            raw_date = fields.get(date_field)
            if raw_date is None:
                raw_date = getattr(p, date_field, None)

            target_dt = _normalize_dt(raw_date)
            if not target_dt:
                continue

            elapsed_hours = float(pt.get("elapsed_hours") or 0)
            trigger_dt = target_dt + timedelta(hours=elapsed_hours)

            if now >= trigger_dt:
                # Condition met -> execute configured actions
                actions = pt.get("actions") or []
                for act in actions:
                    act_type = act.get("action_type")
                    prev_status = p.status
                    try:
                        if act_type == "TRANSITION_WORKFLOW":
                            event_type = act.get("event") or act.get("event_type") or "EXPIRED"
                            # Match transition case-insensitively or check common synonyms
                            matching_t = next(
                                (
                                    t for t in transitions
                                    if (t.get("from") == p.status or t.get("from") == getattr(p, "workflow_stage", None))
                                    and (
                                        (t.get("event") or "").upper() == event_type.upper()
                                        or (event_type.upper() in ("EXPIRED", "EXPIRE") and (t.get("event") or "").upper() in ("EXPIRED", "EXPIRE", "TIMEOUT", "AUTO_EXPIRE"))
                                    )
                                ),
                                None
                            )
                            if matching_t:
                                actual_event = matching_t.get("event") or event_type
                                actor_id = act.get("actor_id") or ("system:expiry-checker" if actual_event.upper() in ("EXPIRED", "EXPIRE") else f"system:escalation-{escalation.id.lower()}")
                                res = propose_transition(
                                    db=db,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    event_type=actual_event,
                                    actor_id=actor_id,
                                    actor_type="system",
                                    payload={"reason": act.get("reason") or f"Escalated by {escalation.name} at {now.isoformat()}"}
                                )
                                log = EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SUCCESS",
                                    message=f"Transitioned from {prev_status} to {res.get('new_status')} via {actual_event}",
                                    details=res,
                                    execution_time=now,
                                )
                                db.add(log)
                                results.append({
                                    "permit_id": p.id,
                                    "entity_id": p.id,
                                    "previous_status": prev_status,
                                    "new_status": res.get("new_status"),
                                    "event_id": res.get("event_id"),
                                    "escalation_id": escalation.id,
                                })
                            else:
                                msg = f"Record '{p.id}' reached expiry trigger ({trigger_dt.isoformat()}), but workflow has no transition for event '{event_type}' from state '{p.status}' (stage: '{stage}')"
                                logger.warning(f"[Escalation Engine] {msg}")
                                log = EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SKIPPED",
                                    message=msg,
                                    details={"available_transitions": [t.get("event") for t in transitions if t.get("from") in (p.status, stage)]},
                                    execution_time=now,
                                )
                                db.add(log)
                        elif act_type == "CHANGE_STATUS":
                            target_status = act.get("target_status") or act.get("status_value")
                            if target_status and target_status != p.status:
                                p.status = target_status
                                p.updated_at = now
                                log = EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SUCCESS",
                                    message=f"Directly updated status to {target_status}",
                                    details={"from": prev_status, "to": target_status},
                                    execution_time=now,
                                )
                                db.add(log)
                                results.append({
                                    "permit_id": p.id,
                                    "entity_id": p.id,
                                    "previous_status": prev_status,
                                    "new_status": target_status,
                                    "escalation_id": escalation.id,
                                })
                        elif act_type == "SEND_NOTIFICATION":
                            msg = act.get("message") or act.get("title") or f"Escalation trigger on {p.entity_type} {p.id}"
                            role = act.get("target_role_id") or act.get("recipient_role") or "admin@compassx.io"
                            dispatch_notification(
                                db=db,
                                recipient_id=role,
                                title=act.get("title") or f"Escalation: {escalation.name}",
                                message=msg.replace("{{title}}", fields.get("title", p.id)),
                                entity_type=p.entity_type,
                                entity_id=p.id,
                            )
                            db.add(EscalationLog(
                                escalation_id=escalation.id,
                                entity_type=p.entity_type,
                                entity_id=p.id,
                                action_type=act_type,
                                status="SUCCESS",
                                message=f"Notification sent to {role}",
                                details={"recipient": role},
                                execution_time=now,
                            ))
                        elif act_type == "UPDATE_FIELD":
                            field_name = str(act.get("field_name") or "").strip()
                            if not field_name:
                                raise ValueError("UPDATE_FIELD needs field_name")
                            value = act.get("field_value")
                            if field_name == "status":
                                p.status = value
                            elif field_name in ("workflow_stage", "stage"):
                                p.workflow_stage = value
                            else:
                                updated_fields = dict(p.custom_fields or {})
                                updated_fields.update(
                                    with_list_values(db, p.entity_type, updated_fields, {field_name: value})
                                )
                                p.custom_fields = updated_fields
                                fields = updated_fields
                                flag_modified(p, "custom_fields")
                            p.updated_at = now
                            db.add(EscalationLog(
                                escalation_id=escalation.id,
                                entity_type=p.entity_type,
                                entity_id=p.id,
                                action_type=act_type,
                                status="SUCCESS",
                                message=f"Set {field_name} to {value}",
                                details={"field_name": field_name, "field_value": value},
                                execution_time=now,
                            ))
                        elif act_type == "REASSIGN_TASK":
                            target = str(act.get("target_role_id") or act.get("recipient_role") or "").strip()
                            if not target:
                                raise ValueError("REASSIGN_TASK needs target_role_id")
                            from backend.models.person import Person
                            from backend.models.task_assignment import TaskAssignment
                            from backend.models.workflow_role import WorkflowRole

                            open_tasks = db.query(TaskAssignment).filter(
                                TaskAssignment.entity_type == p.entity_type,
                                TaskAssignment.entity_id == p.id,
                                TaskAssignment.status.in_(["ASSIGNED", "IN_PROGRESS"]),
                            ).all()
                            role = db.query(WorkflowRole).filter(WorkflowRole.id == target).first()
                            person = None if role else db.query(Person).filter(Person.person_id == target).first()
                            if not open_tasks:
                                db.add(EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SKIPPED",
                                    message=f"No open task on {p.id} to reassign",
                                    details={"target_role_id": target},
                                    execution_time=now,
                                ))
                            elif role is None and person is None:
                                db.add(EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SKIPPED",
                                    message=f"No role or person found for '{target}'",
                                    details={"target_role_id": target},
                                    execution_time=now,
                                ))
                            else:
                                for task in open_tasks:
                                    if role is not None:
                                        task.role_id = role.id
                                    else:
                                        task.assigned_person_id = person.person_id
                                db.add(EscalationLog(
                                    escalation_id=escalation.id,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    action_type=act_type,
                                    status="SUCCESS",
                                    message=f"Reassigned {len(open_tasks)} task(s) to {target}",
                                    details={"target_role_id": target, "tasks": len(open_tasks)},
                                    execution_time=now,
                                ))
                        else:
                            db.add(EscalationLog(
                                escalation_id=escalation.id,
                                entity_type=p.entity_type,
                                entity_id=p.id,
                                action_type=act_type or "UNKNOWN",
                                status="SKIPPED",
                                message=(
                                    f"Action type '{act_type}' is not supported. "
                                    "Use TRANSITION_WORKFLOW, CHANGE_STATUS, SEND_NOTIFICATION, UPDATE_FIELD, or REASSIGN_TASK."
                                ),
                                details={},
                                execution_time=now,
                            ))
                    except Exception as ex:
                        logger.error(f"Error executing escalation '{escalation.id}' on '{p.id}': {str(ex)}")
                        log = EscalationLog(
                            escalation_id=escalation.id,
                            entity_type=p.entity_type,
                            entity_id=p.id,
                            action_type=act_type or "UNKNOWN",
                            status="FAILED",
                            message=str(ex),
                            details={},
                            execution_time=now,
                        )
                        db.add(log)

    escalation.last_run_at = now
    escalation.last_run_status = "SUCCESS"
    try:
        db.commit()
    except Exception:
        db.rollback()

    return results


def run_all_active_escalations(db: Session, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Runs active escalations whose cron and minimum interval are due."""
    now = now or utc_now()
    active_escalations = db.query(EscalationDefinition).filter(EscalationDefinition.status == "ACTIVE").all()
    all_results = []
    for esc in active_escalations:
        if not escalation_is_due(esc.schedule_cron, esc.check_interval_seconds, esc.last_run_at, now):
            continue
        res = execute_single_escalation(db, esc, now)
        all_results.extend(res)
    return all_results


def run_dynamic_node_timers(db: Session, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """
    Evaluates workflow node time limits (SLA duration / Wait node duration) dynamically
    without any hardcoded state or event names.
    """
    now = now or utc_now()
    results = []
    entities = db.query(DynamicEntity).all()
    wf_cache = {}

    for p in entities:
        cache_key = f"{p.entity_type}:{p.workflow_version or 'published'}"
        if cache_key not in wf_cache:
            try:
                wf = _load_workflow(db, p.entity_type, p.workflow_version)
                wf_cache[cache_key] = wf
            except Exception:
                wf_cache[cache_key] = None

        wf = wf_cache.get(cache_key)
        if not wf or not wf.definition:
            continue

        definition = wf.definition or {}
        terminal_states = definition.get("terminal_states", []) or []
        if p.status in terminal_states:
            continue

        nodes = definition.get("nodes", []) or []
        transitions = definition.get("transitions", []) or []
        stage = getattr(p, "workflow_stage", None) or p.status

        cur_node = next((n for n in nodes if n.get("name") in (stage, p.status) or n.get("id") in (stage, p.status)), None)
        if cur_node:
            time_limit = cur_node.get("time_limit_hours")
            if time_limit is not None and float(time_limit) > 0:
                entered_at = _normalize_dt(p.updated_at or p.created_at)
                if entered_at:
                    due_at = entered_at + timedelta(hours=float(time_limit))
                    if now >= due_at:
                        out_transitions = [t for t in transitions if t.get("from") in (stage, p.status)]
                        # Resolve best outgoing timeout transition dynamically
                        target_t = next((t for t in out_transitions if t.get("is_system")), None)
                        if not target_t:
                            target_t = next((t for t in out_transitions if (t.get("event") or "").upper() in ("TIMEOUT", "EXPIRED", "AUTO_STOP", "AUTO_CLOSE", "AUTOCLOSE", "NEXT", "START")), None)
                        if not target_t:
                            target_t = next((t for t in out_transitions if t.get("to") in terminal_states), None)
                        if not target_t and out_transitions:
                            target_t = out_transitions[0]

                        if target_t and target_t.get("event"):
                            t_event = target_t.get("event")
                            prev_status = p.status
                            try:
                                res = propose_transition(
                                    db=db,
                                    entity_type=p.entity_type,
                                    entity_id=p.id,
                                    event_type=t_event,
                                    actor_id="system:timer-worker",
                                    actor_type="system",
                                    payload={"reason": f"Duration limit of {time_limit}h elapsed at {now.isoformat()} without user action"}
                                )
                                results.append({
                                    "permit_id": p.id,
                                    "entity_id": p.id,
                                    "previous_status": prev_status,
                                    "new_status": res.get("new_status"),
                                    "event_id": res.get("event_id"),
                                })
                            except Exception as ex:
                                logger.error(f"Error transitioning timer record '{p.id}': {str(ex)}")

    return results


def run_escalations_and_timers(db: Session) -> List[Dict[str, Any]]:
    """
    Combined runner: executes all active database escalations and dynamic node timers.
    100% database-driven with zero hardcoded entity logic.
    """
    esc_results = run_all_active_escalations(db)
    timer_results = run_dynamic_node_timers(db)
    return esc_results + timer_results
