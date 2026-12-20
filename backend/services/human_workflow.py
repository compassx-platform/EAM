"""Maximo-like Task and Manual Input routing helpers.

All assignee and option behavior is driven by workflow node/role configuration.
Record field names are never hardcoded here.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy.orm import Session

from backend.models.person import Person
from backend.models.task_assignment import TaskAssignment
from backend.models.users import AppUser
from backend.services.condition_evaluator import evaluate_condition_ids

OPEN_ASSIGNMENT_STATUSES = ("ASSIGNED", "IN_PROGRESS")


def node_map(definition: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {n.get("name"): n for n in (definition.get("nodes") or []) if isinstance(n, dict) and n.get("name")}


def current_node(definition: Dict[str, Any], stage: Optional[str], status: Optional[str]) -> Optional[Dict[str, Any]]:
    nodes = node_map(definition)
    if stage and stage in nodes:
        return nodes[stage]
    if status and status in nodes:
        return nodes[status]
    return None


def node_role_ids(node: Optional[Dict[str, Any]]) -> List[str]:
    if not node:
        return []
    ids: List[str] = []
    raw_ids = node.get("role_ids") or []
    if isinstance(raw_ids, list):
        ids.extend(str(item).strip() for item in raw_ids if item and str(item).strip())
    for key in ("role_id", "task_role", "assigned_role"):
        role_id = node.get(key)
        if role_id and str(role_id).strip():
            ids.append(str(role_id).strip())
    seen: Set[str] = set()
    ordered: List[str] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def outgoing_transitions(definition: Dict[str, Any], stage: Optional[str], status: Optional[str]) -> List[Dict[str, Any]]:
    rows = []
    for transition in definition.get("transitions") or []:
        if not isinstance(transition, dict):
            continue
        if transition.get("from") in (stage, status):
            rows.append(transition)
    return rows


def infer_line_kind(transition: Dict[str, Any], index: int, node_kind: Optional[str]) -> str:
    explicit = str(transition.get("line_kind") or "").strip().lower()
    if explicit in ("positive", "negative"):
        return explicit
    if node_kind == "task":
        return "negative" if index == 1 else "positive"
    return "positive"


def sorted_human_transitions(
    transitions: Sequence[Dict[str, Any]],
    node_kind: Optional[str],
) -> List[Dict[str, Any]]:
    decorated = []
    for index, transition in enumerate(transitions):
        row = dict(transition)
        row["_index"] = index
        row["line_kind"] = infer_line_kind(transition, index, node_kind)
        sequence = transition.get("sequence")
        try:
            row["_sequence"] = int(sequence) if sequence is not None and str(sequence).strip() != "" else index + 1
        except (TypeError, ValueError):
            row["_sequence"] = index + 1
        decorated.append(row)
    if node_kind == "manual":
        decorated.sort(key=lambda item: (item["_sequence"], item["_index"]))
    return decorated


def transition_conditions_pass(
    db: Session,
    transition: Dict[str, Any],
    custom_fields: Dict[str, Any],
    actor_id: Optional[str],
    actor_type: str = "human",
    actor_roles: Optional[List[str]] = None,
) -> bool:
    condition_ids = transition.get("conditions") or transition.get("gates") or []
    if not condition_ids:
        return True
    all_ok, _results, _failing = evaluate_condition_ids(
        db=db,
        condition_ids=condition_ids,
        custom_fields=custom_fields,
        actor_id=actor_id,
        actor_type=actor_type,
        actor_roles=actor_roles,
    )
    return bool(all_ok)


def permitted_transitions(
    db: Session,
    definition: Dict[str, Any],
    stage: Optional[str],
    status: Optional[str],
    custom_fields: Dict[str, Any],
    actor_id: Optional[str],
    actor_type: str = "human",
    actor_roles: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    node = current_node(definition, stage, status)
    node_kind = (node or {}).get("kind")
    outgoing = sorted_human_transitions(outgoing_transitions(definition, stage, status), node_kind)
    permitted = []
    for transition in outgoing:
        if transition_conditions_pass(db, transition, custom_fields, actor_id, actor_type, actor_roles):
            permitted.append(transition)
    return permitted


def actor_identities(db: Session, actor_id: Optional[str]) -> Set[str]:
    identities: Set[str] = set()
    if not actor_id:
        return identities
    raw = str(actor_id).strip()
    if not raw:
        return identities
    identities.add(raw)
    identities.add(raw.upper())
    identities.add(raw.lower())

    person = db.query(Person).filter(Person.person_id == raw.upper()).first()
    if not person and "@" in raw:
        person = db.query(Person).filter(Person.primary_email == raw.lower()).first()
    if person:
        identities.add(person.person_id)
        if person.primary_email:
            identities.add(person.primary_email)
            identities.add(person.primary_email.lower())

    user = db.query(AppUser).filter((AppUser.email == raw) | (AppUser.id == raw) | (AppUser.email == raw.lower())).first()
    if user:
        identities.add(user.email)
        identities.add(user.email.lower())
        if user.person_id:
            identities.add(user.person_id)
    return identities


def assignment_is_claimed(assignment: TaskAssignment) -> bool:
    return bool(assignment.assigned_person_id or assignment.assigned_email or assignment.escalated_to_person_id)


def actor_matches_assignment(db: Session, actor_id: Optional[str], assignment: TaskAssignment) -> bool:
    identities = actor_identities(db, actor_id)
    candidates = [
        assignment.assigned_person_id,
        assignment.assigned_email,
        assignment.escalated_to_person_id,
    ]
    for candidate in candidates:
        if not candidate:
            continue
        if candidate in identities or str(candidate).upper() in identities or str(candidate).lower() in identities:
            return True
    return False


def open_assignments_for_stage(
    db: Session,
    entity_type: str,
    entity_id: str,
    stage: Optional[str],
    status: Optional[str],
) -> List[TaskAssignment]:
    names = [name for name in (stage, status) if name]
    if not names:
        return []
    return (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.entity_type == entity_type.lower(),
            TaskAssignment.entity_id == str(entity_id),
            TaskAssignment.state_name.in_(names),
            TaskAssignment.status.in_(list(OPEN_ASSIGNMENT_STATUSES)),
        )
        .all()
    )


def actor_assignment(
    db: Session,
    assignments: Iterable[TaskAssignment],
    actor_id: Optional[str],
) -> Optional[TaskAssignment]:
    for assignment in assignments:
        if actor_matches_assignment(db, actor_id, assignment):
            return assignment
    return None


def task_requires_assignee(assignments: Sequence[TaskAssignment]) -> bool:
    return any(assignment_is_claimed(assignment) for assignment in assignments)


def actor_can_route_task(
    db: Session,
    actor_id: Optional[str],
    actor_type: str,
    assignments: Sequence[TaskAssignment],
) -> bool:
    if actor_type == "system":
        return True
    if not assignments or not task_requires_assignee(assignments):
        return True
    return actor_assignment(db, assignments, actor_id) is not None


def claimed_assignments(assignments: Sequence[TaskAssignment]) -> List[TaskAssignment]:
    return [assignment for assignment in assignments if assignment_is_claimed(assignment)]


def positive_event_names(outgoing: Sequence[Dict[str, Any]]) -> Set[str]:
    return {
        (row.get("event") or "").upper()
        for row in outgoing
        if row.get("line_kind") != "negative"
    }


def pending_claimed_accepts(
    assignments: Sequence[TaskAssignment],
    positive_events: Set[str],
) -> List[TaskAssignment]:
    pending = []
    for assignment in claimed_assignments(assignments):
        event = (assignment.decision_event or "").strip().upper()
        if event not in positive_events:
            pending.append(assignment)
    return pending


def display_one_enabled(node: Optional[Dict[str, Any]]) -> bool:
    if not node:
        return True
    if "display_one" not in node or node.get("display_one") is None:
        return True
    return bool(node.get("display_one"))


def accept_mode(node: Optional[Dict[str, Any]]) -> str:
    mode = str((node or {}).get("accept_mode") or "any").strip().lower()
    return "all" if mode == "all" else "any"


def positive_decision_recorded(assignment: TaskAssignment, positive_events: Set[str]) -> bool:
    event = (assignment.decision_event or "").strip().upper()
    return bool(event) and event in positive_events


def record_assignment_decision(
    assignment: TaskAssignment,
    event_type: str,
    memo: Optional[str],
    actor_id: str,
) -> None:
    from backend.models.base import utc_now

    assignment.decision_event = event_type
    assignment.decision_memo = memo
    assignment.decided_at = utc_now()
    assignment.status = "IN_PROGRESS"
    assignment.completed_by = actor_id


def leave_notification_targets(node: Optional[Dict[str, Any]]) -> Tuple[Optional[str], Optional[str]]:
    if not node:
        return None, None
    role_id = node.get("notify_role_id")
    message = node.get("notify_message")
    role = str(role_id).strip() if role_id else None
    text = str(message).strip() if message else None
    return role or None, text or None
