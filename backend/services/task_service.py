from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional, List
from sqlalchemy.orm import Session
from backend.models.task_assignment import TaskAssignment
from backend.models.workflow_role import WorkflowRole
from backend.services.role_resolver import resolve_workflow_role
from backend.models.base import generate_uuid, utc_now


def _lookup_for_person(resolution: Dict[str, Any], person: Dict[str, Any]) -> Dict[str, Any]:
    """A People role can hold many people, so each task keeps the lookup result of its own person only."""
    if resolution.get("role_type") != "PERSON":
        return resolution
    email = person.get("primary_email")
    return {**resolution, "resolved_persons": [person], "resolved_emails": [email] if email else []}


def create_task_assignments_for_state(
    db: Session,
    entity_type: str,
    entity_id: str,
    state_name: str,
    definition: Dict[str, Any],
    custom_fields: Dict[str, Any],
    workflow_version: Optional[str] = None,
) -> List[TaskAssignment]:
    """
    Inspects the workflow definition to determine if the target state is a Task node.
    If so, resolves its configured WorkflowRole and generates TaskAssignment rows.
    """
    nodes = definition.get("nodes", []) or []
    task_node = next((n for n in nodes if n.get("name") == state_name and n.get("kind") == "task"), None)
    if not task_node:
        return []

    from backend.services.human_workflow import node_role_ids

    role_ids = node_role_ids(task_node)
    instructions = task_node.get("task_instructions") or task_node.get("instructions") or task_node.get("description")
    time_limit_hours = task_node.get("time_limit_hours")

    now = utc_now()
    due_date = now + timedelta(hours=int(time_limit_hours)) if time_limit_hours else None

    created_assignments: List[TaskAssignment] = []
    seen_recipients: set = set()

    def _add_assignment(
        assigned_role_id: Optional[str],
        person_id: Optional[str],
        email: Optional[str],
        resolution: Dict[str, Any],
    ) -> None:
        recipient_key = (person_id or "").upper() or (email or "").lower()
        if recipient_key and recipient_key in seen_recipients:
            return
        if recipient_key:
            seen_recipients.add(recipient_key)
        assignment = TaskAssignment(
            id=generate_uuid(),
            entity_type=entity_type.lower(),
            entity_id=str(entity_id),
            workflow_version=workflow_version,
            node_id=state_name,
            state_name=state_name,
            role_id=assigned_role_id,
            assigned_person_id=person_id,
            assigned_email=email,
            status="ASSIGNED",
            instructions=instructions,
            time_limit_hours=int(time_limit_hours) if time_limit_hours else None,
            due_date=due_date,
            resolution_trace=resolution,
            created_at=now,
        )
        db.add(assignment)
        created_assignments.append(assignment)

    if role_ids:
        for assigned_role_id in role_ids:
            resolution = resolve_workflow_role(
                db=db,
                role_id=assigned_role_id,
                custom_fields=custom_fields,
            )
            resolved_persons = resolution.get("resolved_persons", [])
            resolved_emails = resolution.get("resolved_emails", [])
            if resolved_persons:
                for p in resolved_persons:
                    _add_assignment(
                        assigned_role_id, p.get("person_id"), p.get("primary_email"), _lookup_for_person(resolution, p)
                    )
            elif resolved_emails:
                for email in resolved_emails:
                    _add_assignment(assigned_role_id, None, email, resolution)
            else:
                _add_assignment(
                    assigned_role_id,
                    None,
                    None,
                    resolution,
                )
    else:
        _add_assignment(None, None, None, {"note": "Task node without assigned role"})
    db.flush()

    # Dispatch in-app notification for each assignment
    try:
        from backend.services.notification_service import dispatch_notification
        from backend.services.record_number_service import number_of
        shown_id = number_of(db, entity_id) or entity_id
        for a in created_assignments:
            recipient = a.assigned_person_id or a.assigned_email
            if recipient:
                instr_text = f" Instructions: {a.instructions}" if a.instructions else ""
                due_text = f" (Due: {a.due_date.strftime('%Y-%m-%d %H:%M UTC')})" if a.due_date else ""
                dispatch_notification(
                    db=db,
                    recipient_id=recipient,
                    title=f"Task Assigned: {a.state_name}",
                    message=f"You have been assigned to task '{a.state_name}' on {entity_type.upper()} '{shown_id}'.{instr_text}{due_text}",
                    category="task_assigned",
                    entity_type=entity_type,
                    entity_id=entity_id,
                    link_url=f"/records/{entity_id}?type={entity_type}",
                    sender_id="system:workflow-engine",
                    auto_commit=False,
                )
    except Exception as notif_err:
        pass

    db.flush()
    return created_assignments


def complete_task_assignments_for_state(
    db: Session,
    entity_type: str,
    entity_id: str,
    from_state: str,
    actor_id: str,
) -> int:
    """Marks existing active task assignments for from_state as COMPLETED."""
    active_assignments = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.entity_type == entity_type.lower(),
            TaskAssignment.entity_id == str(entity_id),
            TaskAssignment.state_name == from_state,
            TaskAssignment.status.in_(["ASSIGNED", "IN_PROGRESS"]),
        )
        .all()
    )
    now = utc_now()
    count = 0
    for a in active_assignments:
        a.status = "COMPLETED"
        a.completed_by = actor_id
        a.completed_at = now
        count += 1
    db.flush()
    return count
