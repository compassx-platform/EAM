import uuid
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import update, case
from backend.models.base import generate_uuid, utc_now
from backend.models.entities import get_entity_models
from backend.models.workflow import WorkflowDefinition
from backend.models.users import AppUser
from backend.services.field_validator import validate_custom_fields, FieldValidationError
from backend.services.condition_evaluator import evaluate_condition_ids, ConditionEvaluationResult
from backend.services.task_service import (
    create_task_assignments_for_state,
    complete_task_assignments_for_state,
)

# Actor used for automatic, data-driven routing events.
SYSTEM_WORKFLOW_ACTOR = "system:workflow-engine"
_MAX_SETTLE_DEPTH = 50


class CommandError(Exception):
    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class StaleWriteError(CommandError):
    def __init__(self, message: str = "Stale write detected. State was modified concurrently."):
        super().__init__(code="stale_write", message=message)


class InvalidTransitionError(CommandError):
    def __init__(self, from_state: str, event_type: str):
        super().__init__(
            code="invalid_transition",
            message=f"No legal transition from state '{from_state}' on event '{event_type}'",
            details={"from_state": from_state, "event_type": event_type}
        )


class NoConditionSatisfiedError(CommandError):
    def __init__(self, from_state: str, event_type: str, choice_trace: List[Dict[str, Any]]):
        super().__init__(
            code="no_condition_satisfied",
            message=f"No routing condition satisfied for event '{event_type}' from state '{from_state}'",
            details={"from_state": from_state, "event_type": event_type, "choice_trace": choice_trace}
        )


class NotAssigneeError(CommandError):
    def __init__(self, message: str = "Only the assigned person can complete this task"):
        super().__init__(code="not_assignee", message=message)


def _lock_entity_row(db: Session, EntityModel, entity_id: str):
    """Serialize workflow commands for one record on SQLite and Postgres."""
    query = db.query(EntityModel).filter(EntityModel.id == entity_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect != "sqlite":
        return query.with_for_update().first()
    entity = query.first()
    if entity is not None:
        entity.updated_at = utc_now()
        db.flush()
        db.refresh(entity)
    return entity


class ConditionFailedError(CommandError):
    def __init__(self, condition_label: str, reason: str, trace: List[Dict[str, Any]]):
        super().__init__(
            code="condition_failed",
            message=f"Transition blocked by condition: {condition_label} - {reason}",
            details={"condition_failed": condition_label, "reason": reason, "condition_trace": trace}
        )


def _load_published_workflow(db: Session, entity_type: str, workflow_version: Optional[str] = None) -> WorkflowDefinition:
    """
    Loads the active published workflow definition for the given entity type.
    All records strictly follow the published workflow (never drafts or historical non-published flows).
    """
    query = db.query(WorkflowDefinition).filter(
        WorkflowDefinition.entity_type == entity_type.lower(),
        WorkflowDefinition.status == "published",
    )
    if workflow_version:
        wf = (
            query.filter(WorkflowDefinition.version_label == workflow_version)
            .order_by(WorkflowDefinition.published_at.desc(), WorkflowDefinition.created_at.desc())
            .first()
        )
        if wf:
            return wf

    # Latest active published workflow for this entity type
    wf = (
        db.query(WorkflowDefinition)
        .filter(
            WorkflowDefinition.entity_type == entity_type.lower(),
            WorkflowDefinition.status == "published",
        )
        .order_by(WorkflowDefinition.published_at.desc(), WorkflowDefinition.created_at.desc())
        .first()
    )
    if wf:
        return wf

    raise CommandError(
        "no_published_workflow",
        f"No published workflow is currently available for '{entity_type}'. Please publish a workflow in Workflow Studio."
    )

_load_workflow = _load_published_workflow


def _resolve_transition_target(
    db: Session,
    transition: Dict[str, Any],
    custom_fields: Dict[str, Any],
    actor_context: Dict[str, Any],
) -> Tuple[Optional[str], Optional[int], List[Dict[str, Any]], Optional[List[Dict[str, Any]]]]:
    """
    Resolves the target state of a transition.

    A transition is either:
      - a plain ``{from, event, to}`` transition, or
      - a decision node ``{from, event, choices: [{to, when}, ...]}`` where the
        first choice whose ``when`` conditions all pass wins.

    Returns (to_state, chosen_choice_index, choice_trace, on_after_actions).
    """
    choices = transition.get("choices") or []
    fallback_on_after = transition.get("on_after")

    if not choices:
        to_state = transition.get("to")
        return to_state, None, [], fallback_on_after

    choice_trace: List[Dict[str, Any]] = []
    for idx, choice in enumerate(choices):
        when = choice.get("when") or []
        if not isinstance(choice, dict):
            choice_trace.append({"choice_index": idx, "to": choice.get("to"), "matched": False, "reason": "malformed choice"})
            continue
        all_ok, results, failing = evaluate_condition_ids(
            db=db,
            condition_ids=when,
            custom_fields=custom_fields,
            actor_id=actor_context.get("actor_id"),
            actor_type=actor_context.get("actor_type", "human"),
            actor_roles=actor_context.get("actor_roles"),
        )
        trace_entry: Dict[str, Any] = {
            "choice_index": idx,
            "to": choice.get("to"),
            "when": when,
            "matched": all_ok,
            "conditions": [r.model_dump() for r in results],
        }
        choice_trace.append(trace_entry)
        if all_ok:
            # A choice may scope its own side effects; otherwise inherit the
            # transition-level ``on_after``.
            if "on_after" in choice:
                on_after = choice.get("on_after")
            else:
                on_after = fallback_on_after
            return choice.get("to"), idx, choice_trace, on_after

    raise NoConditionSatisfiedError(
        from_state=transition.get("from"),
        event_type=transition.get("event"),
        choice_trace=choice_trace,
    )


def create_entity(
    db: Session,
    entity_type: str,
    actor_id: str,
    actor_type: str = "human",
    actor_roles: Optional[List[str]] = None,
    custom_fields: Optional[Dict[str, Any]] = None,
    payload: Optional[Dict[str, Any]] = None,
    workflow_version: Optional[str] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Creates a new entity instance (Section 5: POST /api/{entity_type}/create).
    Implicitly fires CREATED (from_state=None), assigns new id, binds workflow_version.
    """
    EntityModel, EventModel = get_entity_models(entity_type)

    # 1. Fill autonumber fields, then validate custom fields against the schema registry
    from backend.services.autonumber_service import AutonumberError, apply_autonumbers
    from backend.services.record_number_service import take_next_number
    try:
        custom_fields = apply_autonumbers(db, entity_type, custom_fields or {})
    except AutonumberError as exc:
        raise CommandError("autonumber", exc.message)
    cleaned_fields = validate_custom_fields(
        db=db,
        entity_type=entity_type,
        custom_fields=custom_fields or {},
        is_create=True
    )

    # 2. Find active published workflow version
    if not workflow_version:
        wf = db.query(WorkflowDefinition).filter(
            WorkflowDefinition.entity_type == entity_type.lower(),
            WorkflowDefinition.status == "published"
        ).order_by(WorkflowDefinition.created_at.desc(), WorkflowDefinition.version_label.desc()).first()

        if not wf:
            raise CommandError("no_published_workflow", f"No published workflow definition found for '{entity_type}'")
        workflow_version = wf.version_label
        definition = wf.definition
    else:
        wf = _load_workflow(db, entity_type, workflow_version)
        definition = wf.definition

    # Determine initial state (first state in states list or target of CREATED transition)
    states = definition.get("states", [])
    if not states:
        raise CommandError("invalid_workflow", "Workflow definition contains no states")

    initial_state = states[0]
    for t in definition.get("transitions", []):
        if t.get("event") == "CREATED" or t.get("from") is None:
            initial_state = t.get("to", states[0])
            break

    # 3. Create IDs and timestamps
    entity_id = generate_uuid()
    new_event_id = generate_uuid()
    now = utc_now()

    nodes_meta = {n.get("name"): n for n in definition.get("nodes", []) or []}
    initial_node = nodes_meta.get(initial_state)
    initial_entity_status = (initial_node.get("entity_status") if initial_node else None) or initial_state

    # The number is written to history below, so a caller cannot supply its own there
    event_payload = dict(payload or {"comment": f"Created {entity_type}"})
    event_payload.pop("record_number", None)
    event_payload.pop("record_seq", None)

    # 4. Single atomic transaction: take the record number + write entity + append event
    try:
        taken = take_next_number(db, entity_type)
        if taken:
            event_payload["record_number"] = taken.number
            event_payload["record_seq"] = taken.seq

        new_entity = EntityModel(
            id=entity_id,
            entity_type=entity_type.lower(),
            record_number=taken.number if taken else None,
            record_seq=taken.seq if taken else None,
            status=initial_entity_status,
            workflow_stage=initial_state,
            workflow_version=workflow_version,
            last_event_id=new_event_id,
            custom_fields=cleaned_fields,
            created_at=now,
            updated_at=now,
        )
        db.add(new_entity)

        creation_event = EventModel(
            event_id=new_event_id,
            entity_id=entity_id,
            event_type="CREATED",
            actor_id=actor_id,
            actor_type=actor_type,
            transaction_time=now,
            from_state=None,
            to_state=initial_state,
            payload=event_payload,
        )
        db.add(creation_event)

        # Create task assignment if initial_state is a task node
        create_task_assignments_for_state(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            state_name=initial_state,
            definition=definition,
            custom_fields=cleaned_fields,
            workflow_version=workflow_version,
        )

        if commit:
            db.commit()
        else:
            db.flush()
        db.refresh(new_entity)

        sub_res = None
        if commit:
            from backend.services.subprocess_service import handle_subprocess_state_entry
            sub_res = handle_subprocess_state_entry(
                db=db,
                entity_type=entity_type,
                entity_id=entity_id,
                state_name=initial_state,
                definition=definition,
                custom_fields=cleaned_fields,
                workflow_version=workflow_version,
            )

        result = {
            "accepted": True,
            "entity_id": new_entity.id,
            "status": new_entity.status,
            "workflow_version": new_entity.workflow_version,
            "event_id": new_event_id,
            "entity": new_entity.to_dict(),
        }
        if sub_res:
            result["subprocess"] = sub_res

        if commit:
            settled = _settle_workflow(db, entity_type, entity_id, definition, workflow_version)
            if settled:
                result["settled"] = settled
                db.refresh(new_entity)
                result["status"] = new_entity.status
                result["entity"] = new_entity.to_dict()

        return result
    except Exception as ex:
        if commit:
            db.rollback()
        raise ex


def propose_transition(
    db: Session,
    entity_type: str,
    entity_id: str,
    event_type: str,
    actor_id: str,
    actor_type: str = "human",
    actor_roles: Optional[List[str]] = None,
    payload: Optional[Dict[str, Any]] = None,
    custom_fields_delta: Optional[Dict[str, Any]] = None,
    expected_last_event_id: Optional[str] = None,
    run_post_pipeline: bool = True,
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Executes a transition through the single command path (Section 5: POST /api/{entity_type}/transition).
    Implements the 7-step sequence with centralized condition validation, conditional
    routing (choices), optimistic concurrency, optional post-transition side
    effects (on_after), and automatic conditional routing (settling).
    """
    EntityModel, EventModel = get_entity_models(entity_type)

    # Step 1: Load <entity> row by entity_id and serialize commands for this record
    entity = _lock_entity_row(db, EntityModel, entity_id)
    if not entity:
        raise CommandError("entity_not_found", f"{entity_type} with ID '{entity_id}' not found")

    current_status = entity.status
    current_stage = getattr(entity, "workflow_stage", None) or current_status
    workflow_version = entity.workflow_version
    current_last_event_id = entity.last_event_id
    current_custom_fields = dict(entity.custom_fields or {})

    # Check caller-provided expected_last_event_id
    if expected_last_event_id and expected_last_event_id != current_last_event_id:
        raise StaleWriteError(f"Conflict on entity '{entity_id}': expected last_event_id '{expected_last_event_id}', but found '{current_last_event_id}'")

    # If payload contains custom fields update, merge and validate
    if custom_fields_delta:
        current_custom_fields.update(custom_fields_delta)
        current_custom_fields = validate_custom_fields(
            db=db,
            entity_type=entity_type,
            custom_fields=current_custom_fields,
            is_create=False
        )

    # Step 2: Load bound workflow_definition
    wf = _load_workflow(db, entity_type, workflow_version)
    definition = wf.definition or {}

    # Step 3: Look up (from_state=stage/status, event_type) in definition.transitions
    matching_transition = None
    for t in definition.get("transitions", []):
        t_from = t.get("from")
        if t_from in (current_stage, current_status):
            t_event = t.get("event")
            t_label = t.get("label") or t.get("button_label")
            t_to = t.get("to")
            if t_event and t_event.upper() == event_type.upper():
                matching_transition = t
                break
            elif t_label and (t_label.upper() == event_type.upper() or t_label.upper().replace(" ", "_") == event_type.upper()):
                matching_transition = t
                break
            elif t_to and (t_to.upper() == event_type.upper() or f"TO_{t_to}".upper() == event_type.upper()):
                matching_transition = t
                break

    if not matching_transition:
        raise InvalidTransitionError(from_state=current_status, event_type=event_type)

    from backend.services.human_workflow import (
        accept_mode,
        actor_assignment,
        actor_can_route_task,
        claimed_assignments,
        current_node,
        infer_line_kind,
        open_assignments_for_stage,
        outgoing_transitions,
        pending_claimed_accepts,
        positive_event_names,
        record_assignment_decision,
        sorted_human_transitions,
    )

    node = current_node(definition, current_stage, current_status)
    node_kind = (node or {}).get("kind")
    outgoing = sorted_human_transitions(
        outgoing_transitions(definition, current_stage, current_status),
        node_kind,
    )
    matched_index = next(
        (
            idx
            for idx, row in enumerate(outgoing)
            if (row.get("event") or "").upper() == (matching_transition.get("event") or event_type).upper()
        ),
        0,
    )
    line_kind = infer_line_kind(matching_transition, matched_index, node_kind)
    open_assignments = []
    if node_kind == "task" and actor_type != "system":
        open_assignments = open_assignments_for_stage(
            db, entity_type, entity_id, current_stage, current_status
        )
        if not actor_can_route_task(db, actor_id, actor_type, open_assignments):
            raise NotAssigneeError()

        claimed = claimed_assignments(open_assignments)
        current_assignment = actor_assignment(db, open_assignments, actor_id)
        positive_events = positive_event_names(outgoing)
        if accept_mode(node) == "all" and line_kind != "negative" and len(claimed) > 1:
            if current_assignment is None:
                raise NotAssigneeError()
            if not (current_assignment.decision_event or "").strip():
                memo = None
                if isinstance(payload, dict):
                    memo = payload.get("memo")
                record_assignment_decision(assignment=current_assignment, event_type=matching_transition.get("event") or event_type, memo=memo, actor_id=actor_id)
                db.flush()
                db.expire_all()
                open_assignments = open_assignments_for_stage(
                    db, entity_type, entity_id, current_stage, current_status
                )
            pending = pending_claimed_accepts(open_assignments, positive_events)
            if pending:
                if commit:
                    db.commit()
                return {
                    "accepted": True,
                    "waiting_for_others": True,
                    "entity_id": entity_id,
                    "from_state": current_status,
                    "new_status": current_status,
                    "workflow_stage": current_stage,
                    "event_id": current_last_event_id,
                    "condition_trace": [],
                    "pending_assignees": len(pending),
                }

    condition_ids = matching_transition.get("conditions", []) or matching_transition.get("gates", []) or []

    eval_custom_fields = dict(current_custom_fields)
    eval_custom_fields["_workflow_status"] = current_stage
    eval_custom_fields["_workflow_stage"] = current_stage
    eval_custom_fields["workflow_stage"] = current_stage
    eval_custom_fields["stage"] = current_stage
    eval_custom_fields["status"] = current_status
    eval_custom_fields["_entity_id"] = entity_id
    eval_custom_fields["_entity_type"] = entity_type

    # Step 4 & 5: Evaluate transition-level conditions (blocking checks)
    all_passed, results, failing = evaluate_condition_ids(
        db=db,
        condition_ids=condition_ids,
        custom_fields=eval_custom_fields,
        actor_id=actor_id,
        actor_type=actor_type,
        actor_roles=actor_roles,
    )

    if not all_passed:
        trace_dicts = [r.model_dump() for r in results]
        raise ConditionFailedError(
            condition_label=failing.label if failing else "Condition Check",
            reason=failing.reason if failing else "Condition failed",
            trace=trace_dicts,
        )

    # Conditional routing: pick the target state (and branch-level side effects)
    actor_context = {"actor_id": actor_id, "actor_type": actor_type, "actor_roles": actor_roles}
    to_state, choice_index, choice_trace, on_after = _resolve_transition_target(
        db=db,
        transition=matching_transition,
        custom_fields=eval_custom_fields,
        actor_context=actor_context,
    )

    # Step 6: All conditions pass -> single transaction with optimistic concurrency
    new_event_id = generate_uuid()
    now = utc_now()

    event_payload = dict(payload or {})
    event_payload["condition_trace"] = [r.model_dump() for r in results]
    if choice_index is not None:
        event_payload["routing"] = {
            "choice_index": choice_index,
            "to": to_state,
            "choices": choice_trace,
        }
    if custom_fields_delta:
        event_payload["custom_fields_delta"] = custom_fields_delta

    nodes_meta = {n.get("name"): n for n in definition.get("nodes", []) or []}
    target_node = nodes_meta.get(to_state)
    target_entity_status = (target_node.get("entity_status") if target_node else None) or to_state

    reject_results: List[Dict[str, Any]] = []
    try:
        # Optimistic concurrency check: UPDATE ... WHERE id = entity_id AND last_event_id = current_last_event_id
        stmt = (
            update(EntityModel)
            .where(EntityModel.id == entity_id)
            .where(EntityModel.last_event_id == current_last_event_id)
            .values(
                status=target_entity_status,
                workflow_stage=to_state,
                last_event_id=new_event_id,
                custom_fields=current_custom_fields,
                updated_at=now,
            )
        )
        result = db.execute(stmt)

        if result.rowcount == 0:
            if commit:
                db.rollback()
            raise StaleWriteError(f"Conflict on entity '{entity_id}': last_event_id changed concurrently")

        # Append to event log
        event_row = EventModel(
            event_id=new_event_id,
            entity_id=entity_id,
            event_type=event_type,
            actor_id=actor_id,
            actor_type=actor_type,
            transaction_time=now,
            from_state=current_status,
            to_state=to_state,
            payload=event_payload,
        )
        db.add(event_row)

        rejecting = [item for item in (on_after or []) if item.get("reject_on_failure")]
        on_after = [item for item in (on_after or []) if not item.get("reject_on_failure")]
        if rejecting:
            from backend.services.actions import execute_actions
            db.flush()
            fresh = db.query(EntityModel).populate_existing().filter(EntityModel.id == entity_id).first()
            reject_results = execute_actions(
                db,
                entity_type,
                entity_id,
                dict(fresh.custom_fields or {}) if fresh else current_custom_fields,
                rejecting,
                commit=False,
                raise_on_failure=True,
                event_type=event_type,
            )

        # Complete previous task assignments and create new ones for destination state if task node.
        # Assignments are keyed by workflow stage (node name). Lifecycle status mapping can
        # make status differ from stage, so close tasks for both when they diverge.
        complete_task_assignments_for_state(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            from_state=current_stage,
            actor_id=actor_id,
        )
        if current_status and current_status != current_stage:
            complete_task_assignments_for_state(
                db=db,
                entity_type=entity_type,
                entity_id=entity_id,
                from_state=current_status,
                actor_id=actor_id,
            )
        create_task_assignments_for_state(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            state_name=to_state,
            definition=definition,
            custom_fields=current_custom_fields,
            workflow_version=workflow_version,
        )
        _notify_task_leave(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            node=node,
            custom_fields=current_custom_fields,
        )

        if commit:
            db.commit()
        else:
            db.flush()

        sub_res = None
        if commit:
            from backend.services.subprocess_service import handle_subprocess_state_entry
            sub_res = handle_subprocess_state_entry(
                db=db,
                entity_type=entity_type,
                entity_id=entity_id,
                state_name=to_state,
                definition=definition,
                custom_fields=current_custom_fields,
                workflow_version=workflow_version,
            )

        response: Dict[str, Any] = {
            "accepted": True,
            "entity_id": entity_id,
            "from_state": current_status,
            "new_status": target_entity_status,
            "workflow_stage": to_state,
            "event_id": new_event_id,
            "condition_trace": [r.model_dump() for r in results],
        }
        if sub_res:
            response["subprocess"] = sub_res
        if choice_index is not None:
            response["routing"] = {
                "choice_index": choice_index,
                "choices": choice_trace,
            }
    except Exception as ex:
        if commit:
            db.rollback()
        raise ex

    # Step 7 (post-commit): side effects + automatic conditional routing
    if commit and run_post_pipeline:
        side_effects, settled = _run_post_pipeline(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            definition=definition,
            workflow_version=workflow_version,
            on_after=on_after,
            event_type=event_type,
        )
        if reject_results or side_effects:
            response["side_effects"] = reject_results + side_effects
        if settled:
            response["settled"] = settled
    elif reject_results:
        response["side_effects"] = reject_results

    return response


def _run_post_pipeline(
    db: Session,
    entity_type: str,
    entity_id: str,
    definition: Dict[str, Any],
    workflow_version: str,
    on_after: Optional[List[Dict[str, Any]]],
    event_type: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Post-commit: execute declarative side effects, settle auto routing, and sync parent workflows."""
    side_effects: List[Dict[str, Any]] = []
    if on_after:
        from backend.services.actions import execute_actions
        EntityModel, _ = get_entity_models(entity_type)
        entity = db.query(EntityModel).filter(EntityModel.id == entity_id).first()
        custom_fields = dict(entity.custom_fields or {}) if entity else {}
        side_effects = execute_actions(db, entity_type, entity_id, custom_fields, on_after, event_type=event_type)
    settled = _settle_workflow(db, entity_type, entity_id, definition, workflow_version)

    # Check if this transition completed a child subprocess and can resume its parent
    try:
        from backend.services.subprocess_service import sync_parent_on_child_terminal_state
        EntityModel, _ = get_entity_models(entity_type)
        entity = db.query(EntityModel).filter(EntityModel.id == entity_id).first()
        if entity and entity.custom_fields:
            sync_parent_on_child_terminal_state(
                db=db,
                child_entity_type=entity_type,
                child_id=entity_id,
                child_status=entity.status,
                child_custom_fields=entity.custom_fields,
            )
    except Exception:
        pass

    return side_effects, settled


def _notify_task_leave(
    db: Session,
    entity_type: str,
    entity_id: str,
    node: Optional[Dict[str, Any]],
    custom_fields: Dict[str, Any],
) -> None:
    if not node or node.get("kind") != "task":
        return
    from backend.services.human_workflow import leave_notification_targets
    from backend.services.role_resolver import resolve_workflow_role
    from backend.services.notification_service import dispatch_notification

    role_id, message = leave_notification_targets(node)
    if not role_id:
        return
    resolution = resolve_workflow_role(db=db, role_id=role_id, custom_fields=custom_fields)
    recipients = []
    seen_recipients = set()
    for person in resolution.get("resolved_persons") or []:
        recipient = person.get("person_id") or person.get("primary_email")
        if recipient:
            recipients.append(recipient)
    for email in resolution.get("resolved_emails") or []:
        recipients.append(email)
    text = message or f"Record left task '{node.get('name')}'."
    for recipient in recipients:
        key = str(recipient).strip().lower()
        if not key or key in seen_recipients:
            continue
        seen_recipients.add(key)
        try:
            dispatch_notification(
                db=db,
                recipient_id=recipient,
                title=f"Task completed: {node.get('name')}",
                message=text,
                category="task_completed",
                entity_type=entity_type,
                entity_id=entity_id,
                link_url=f"/records/{entity_id}?type={entity_type}",
                auto_commit=False,
            )
        except Exception:
            pass


def _settle_workflow(
    db: Session,
    entity_type: str,
    entity_id: str,
    definition: Dict[str, Any],
    workflow_version: str,
) -> List[Dict[str, Any]]:
    """
    Automatic conditional routing: repeatedly evaluates the state's
    ``auto_transitions`` and fires the first whose ``when`` conditions pass, as a
    real system-actor workflow event. Loops until no auto transition applies
    (bounded to guard against infinite cycles).
    """
    EntityModel, _ = get_entity_models(entity_type)
    fired: List[Dict[str, Any]] = []
    used_keys = set()

    for _ in range(_MAX_SETTLE_DEPTH):
        entity = db.query(EntityModel).filter(EntityModel.id == entity_id).first()
        if not entity:
            break
        status = entity.status
        stage = getattr(entity, "workflow_stage", None) or status

        matched = None
        for auto in definition.get("auto_transitions", []) or []:
            a_from = auto.get("from")
            a_event = auto.get("event")
            if (a_from != status and a_from != stage) or not a_event:
                continue
            key = (a_from, a_event)
            if key in used_keys:
                continue
            when = auto.get("when") or []
            all_ok, results, failing = evaluate_condition_ids(
                db=db,
                condition_ids=when,
                custom_fields=entity.custom_fields or {},
                actor_id=SYSTEM_WORKFLOW_ACTOR,
                actor_type="system",
                actor_roles=None,
            )
            if all_ok:
                matched = {
                    "auto": auto,
                    "key": key,
                    "condition_trace": [r.model_dump() for r in results],
                    "event": a_event,
                }
                break

        if not matched:
            # Fallback for start/action nodes with automatic follow-through transitions
            nodes_meta = {n.get("name"): n for n in definition.get("nodes", []) or []}
            curr_node = nodes_meta.get(stage) or nodes_meta.get(status)
            if curr_node and curr_node.get("kind") in ["start", "action", "comm"]:
                for t in definition.get("transitions", []) or []:
                    if t.get("from") in (stage, status):
                        t_event = t.get("event") or ( "START" if curr_node.get("kind") == "start" else "NEXT" )
                        key = (t.get("from"), t_event)
                        if key not in used_keys and not (t.get("conditions") or t.get("gates")):
                            matched = {
                                "auto": {"from": t.get("from"), "event": t_event},
                                "key": key,
                                "condition_trace": [],
                                "event": t_event,
                            }
                            break

        if not matched:
            break

        used_keys.add(matched["key"])
        try:
            res = propose_transition(
                db=db,
                entity_type=entity_type,
                entity_id=entity_id,
                event_type=matched["event"],
                actor_id=SYSTEM_WORKFLOW_ACTOR,
                actor_type="system",
                payload={"reason": "Automatic conditional routing", "routing_condition_trace": matched["condition_trace"]},
                run_post_pipeline=False,
            )
            fired.append({
                "success": True,
                "event": matched["event"],
                "from": res.get("from_state"),
                "to": res.get("new_status"),
                "event_id": res.get("event_id"),
            })
        except CommandError as ex:
            fired.append({
                "success": False,
                "event": matched["event"],
                "error": f"{ex.code}: {ex.message}",
            })

    fired.extend(_settle_display_one(db, entity_type, entity_id, definition, workflow_version))
    return fired


def _settle_display_one(
    db: Session,
    entity_type: str,
    entity_id: str,
    definition: Dict[str, Any],
    workflow_version: str,
) -> List[Dict[str, Any]]:
    """When Display One is cleared and only one option remains, route automatically."""
    from backend.services.human_workflow import (
        current_node,
        display_one_enabled,
        permitted_transitions,
    )

    EntityModel, _ = get_entity_models(entity_type)
    fired: List[Dict[str, Any]] = []
    for _ in range(_MAX_SETTLE_DEPTH):
        entity = db.query(EntityModel).filter(EntityModel.id == entity_id).first()
        if not entity:
            break
        status = entity.status
        stage = getattr(entity, "workflow_stage", None) or status
        node = current_node(definition, stage, status)
        if not node or node.get("kind") != "manual":
            break
        if display_one_enabled(node):
            break
        permitted = permitted_transitions(
            db=db,
            definition=definition,
            stage=stage,
            status=status,
            custom_fields=dict(entity.custom_fields or {}),
            actor_id=SYSTEM_WORKFLOW_ACTOR,
            actor_type="system",
        )
        if len(permitted) != 1:
            break
        event_name = permitted[0].get("event")
        if not event_name:
            break
        try:
            res = propose_transition(
                db=db,
                entity_type=entity_type,
                entity_id=entity_id,
                event_type=event_name,
                actor_id=SYSTEM_WORKFLOW_ACTOR,
                actor_type="system",
                payload={"reason": "Display One automatic routing"},
                run_post_pipeline=False,
            )
            fired.append({
                "success": True,
                "event": event_name,
                "from": res.get("from_state"),
                "to": res.get("new_status"),
                "event_id": res.get("event_id"),
            })
        except CommandError as ex:
            fired.append({
                "success": False,
                "event": event_name,
                "error": f"{ex.code}: {ex.message}",
            })
            break
    return fired