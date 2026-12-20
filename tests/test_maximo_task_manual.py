"""Maximo-like Task and Manual Input runtime, without hardcoded record fields."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.models.base import utc_now
from backend.models.person import Person, PersonGroup, PersonGroupMember
from backend.models.task_assignment import TaskAssignment
from backend.models.workflow import WorkflowDefinition
from backend.models.workflow_role import WorkflowRole
from backend.services.workflow_validator import validate_workflow_definition


def _person(db: Session, person_id: str, name: str, email: str) -> None:
    if not db.query(Person).filter(Person.person_id == person_id).first():
        db.add(Person(person_id=person_id, display_name=name, primary_email=email, status="ACTIVE"))
        db.commit()


def _role(db: Session, **kwargs) -> None:
    if not db.query(WorkflowRole).filter(WorkflowRole.id == kwargs["id"]).first():
        db.add(WorkflowRole(**kwargs))
        db.commit()


def _publish(db: Session, version: str, definition: dict) -> None:
    db.add(WorkflowDefinition(
        entity_type="workorder",
        version_label=version,
        status="published",
        definition=definition,
        published_at=utc_now(),
    ))
    db.commit()


def test_non_assignee_cannot_route_task(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    _publish(test_db, "v_assignee_gate", {
        "states": ["Draft", "Review", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Review", "kind": "task", "role_id": "ROLE_TASK_OWNER"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Gate", "description": "Assignee gate", "priority": "Low"},
        "workflow_version": "v_assignee_gate",
    })
    assert created.status_code == 200, created.text
    entity_id = created.json()["entity_id"]

    denied = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "someone.else@example.com",
    })
    assert denied.status_code == 403, denied.text

    allowed = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "ALICE_SUP",
        "payload": {"memo": "Looks good"},
    })
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["workflow_stage"] == "Done"


def test_dataset_attribute_role_uses_configured_field(client: TestClient, test_db: Session):
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    _role(
        test_db,
        id="ROLE_RECORD_OWNER",
        name="Record Owner",
        role_type="DATASET_ATTRIBUTE",
        field_name="owner_person",
    )
    _publish(test_db, "v_dataset_owner", {
        "states": ["Draft", "Owner Review", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Owner Review", "kind": "task", "role_id": "ROLE_RECORD_OWNER"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Owner Review"},
            {"from": "Owner Review", "event": "CONFIRM", "to": "Done", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {
            "title": "Owner field",
            "description": "Configured field",
            "priority": "Low",
            "owner_person": "TECH_BOB",
        },
        "workflow_version": "v_dataset_owner",
    })
    assert created.status_code == 200, created.text
    entity_id = created.json()["entity_id"]

    tasks = client.get(f"/api/tasks/assignments?entity_type=workorder&entity_id={entity_id}").json()["items"]
    review = next(t for t in tasks if t["state_name"] == "Owner Review")
    assert review["assigned_person_id"] == "TECH_BOB"

    routed = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "CONFIRM",
        "actor_id": "TECH_BOB",
    })
    assert routed.status_code == 200, routed.text


def test_accept_all_waits_for_every_assignee(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    if not test_db.query(PersonGroup).filter(PersonGroup.group_name == "REVIEWERS").first():
        test_db.add(PersonGroup(group_name="REVIEWERS", description="Review board"))
        test_db.commit()
    for person_id in ("ALICE_SUP", "TECH_BOB"):
        exists = test_db.query(PersonGroupMember).filter(
            PersonGroupMember.group_name == "REVIEWERS",
            PersonGroupMember.person_id == person_id,
        ).first()
        if not exists:
            test_db.add(PersonGroupMember(group_name="REVIEWERS", person_id=person_id, sequence=1))
    test_db.commit()
    _role(
        test_db,
        id="ROLE_REVIEW_BOARD",
        name="Review Board",
        role_type="PERSON_GROUP",
        group_name="REVIEWERS",
        resolution_strategy="broadcast",
    )
    _publish(test_db, "v_accept_all", {
        "states": ["Draft", "Board Review", "Approved", "Rejected"],
        "terminal_states": ["Approved", "Rejected"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {
                "name": "Board Review",
                "kind": "task",
                "role_id": "ROLE_REVIEW_BOARD",
                "accept_mode": "all",
            },
            {"name": "Approved", "kind": "stop"},
            {"name": "Rejected", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Board Review"},
            {"from": "Board Review", "event": "ACCEPT", "to": "Approved", "line_kind": "positive"},
            {"from": "Board Review", "event": "DECLINE", "to": "Rejected", "line_kind": "negative"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Board", "description": "All must accept", "priority": "Low"},
        "workflow_version": "v_accept_all",
    })
    entity_id = created.json()["entity_id"]

    first = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "ALICE_SUP",
    })
    assert first.status_code == 200, first.text
    assert first.json().get("waiting_for_others") is True
    assert first.json()["workflow_stage"] == "Board Review"

    second = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "TECH_BOB",
    })
    assert second.status_code == 200, second.text
    assert second.json()["workflow_stage"] == "Approved"


def test_negative_choice_routes_immediately_when_accept_all(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    if not test_db.query(PersonGroup).filter(PersonGroup.group_name == "REVIEWERS").first():
        test_db.add(PersonGroup(group_name="REVIEWERS", description="Review board"))
        test_db.commit()
    for person_id in ("ALICE_SUP", "TECH_BOB"):
        exists = test_db.query(PersonGroupMember).filter(
            PersonGroupMember.group_name == "REVIEWERS",
            PersonGroupMember.person_id == person_id,
        ).first()
        if not exists:
            test_db.add(PersonGroupMember(group_name="REVIEWERS", person_id=person_id, sequence=1))
    test_db.commit()
    _role(
        test_db,
        id="ROLE_REVIEW_BOARD",
        name="Review Board",
        role_type="PERSON_GROUP",
        group_name="REVIEWERS",
        resolution_strategy="broadcast",
    )
    _publish(test_db, "v_accept_all_reject", {
        "states": ["Draft", "Board Review", "Approved", "Rejected"],
        "terminal_states": ["Approved", "Rejected"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Board Review", "kind": "task", "role_id": "ROLE_REVIEW_BOARD", "accept_mode": "all"},
            {"name": "Approved", "kind": "stop"},
            {"name": "Rejected", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Board Review"},
            {"from": "Board Review", "event": "ACCEPT", "to": "Approved", "line_kind": "positive"},
            {"from": "Board Review", "event": "DECLINE", "to": "Rejected", "line_kind": "negative"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Board reject", "description": "One decline", "priority": "Low"},
        "workflow_version": "v_accept_all_reject",
    })
    entity_id = created.json()["entity_id"]
    declined = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "DECLINE",
        "actor_id": "TECH_BOB",
    })
    assert declined.status_code == 200, declined.text
    assert declined.json()["workflow_stage"] == "Rejected"


def test_manual_input_creates_no_assignment_and_routes_chosen_option(client: TestClient, test_db: Session):
    _publish(test_db, "v_manual_choice", {
        "states": ["Draft", "Choose Path", "Path A", "Path B"],
        "terminal_states": ["Path A", "Path B"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Choose Path", "kind": "manual", "display_one": True},
            {"name": "Path A", "kind": "stop"},
            {"name": "Path B", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Choose Path"},
            {"from": "Choose Path", "event": "GO_A", "to": "Path A", "sequence": 2, "label": "Take path A"},
            {"from": "Choose Path", "event": "GO_B", "to": "Path B", "sequence": 1, "label": "Take path B"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Manual", "description": "Choose", "priority": "Low"},
        "workflow_version": "v_manual_choice",
    })
    assert created.status_code == 200, created.text
    entity_id = created.json()["entity_id"]
    assert created.json()["entity"]["workflow_stage"] == "Choose Path"

    assignments = test_db.query(TaskAssignment).filter(TaskAssignment.entity_id == entity_id).all()
    assert assignments == []

    options = client.get(f"/api/workorder/{entity_id}/valid-transitions").json()["valid_transitions"]
    events = [row["event_type"] for row in options]
    assert events == ["GO_B", "GO_A"]

    chosen = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "GO_A",
        "actor_id": "chooser@example.com",
        "payload": {"memo": "Path A is correct"},
    })
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["workflow_stage"] == "Path A"


def test_display_one_auto_routes_when_unchecked(client: TestClient, test_db: Session):
    _publish(test_db, "v_display_one", {
        "states": ["Draft", "Only Path", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Only Path", "kind": "manual", "display_one": False},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Only Path"},
            {"from": "Only Path", "event": "CONTINUE", "to": "Done"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Auto", "description": "Display one", "priority": "Low"},
        "workflow_version": "v_display_one",
    })
    assert created.status_code == 200, created.text
    assert created.json()["entity"]["workflow_stage"] == "Done"


def test_task_display_one_unchecked_still_waits_for_assignee(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    _publish(test_db, "v_task_display_one", {
        "states": ["Draft", "Review", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Review", "kind": "task", "role_id": "ROLE_TASK_OWNER", "display_one": False},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Task display one", "description": "Wait for assignee", "priority": "Low"},
        "workflow_version": "v_task_display_one",
    })
    assert created.status_code == 200, created.text
    assert created.json()["entity"]["workflow_stage"] == "Review"


def test_leaving_task_completes_assignment_when_status_differs(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    _role(
        test_db,
        id="ROLE_RECORD_OWNER",
        name="Record Owner",
        role_type="DATASET_ATTRIBUTE",
        field_name="owner_person",
    )
    _publish(test_db, "v_status_stage_complete", {
        "states": ["Draft", "Review", "Revise", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start", "entity_status": "DRAFT"},
            {"name": "Review", "kind": "task", "entity_status": "SUBMITTED", "role_id": "ROLE_TASK_OWNER"},
            {"name": "Revise", "kind": "task", "entity_status": "DRAFT", "role_id": "ROLE_RECORD_OWNER"},
            {"name": "Done", "kind": "stop", "entity_status": "APPROVED"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
            {"from": "Review", "event": "RETURN", "to": "Revise", "line_kind": "negative"},
            {"from": "Revise", "event": "SUBMIT", "to": "Review", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })

    created = client.post("/api/workorder/create", json={
        "custom_fields": {
            "title": "Stage complete",
            "description": "Status differs from stage",
            "priority": "Low",
            "owner_person": "TECH_BOB",
        },
        "workflow_version": "v_status_stage_complete",
    })
    assert created.status_code == 200, created.text
    entity_id = created.json()["entity_id"]

    rejected = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "RETURN",
        "actor_id": "ALICE_SUP",
        "payload": {"memo": "Please revise"},
    })
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["workflow_stage"] == "Revise"

    tasks = client.get(f"/api/tasks/assignments?entity_type=workorder&entity_id={entity_id}").json()["items"]
    review = next(t for t in tasks if t["state_name"] == "Review")
    revise = next(t for t in tasks if t["state_name"] == "Revise")
    assert review["status"] == "COMPLETED"
    assert revise["status"] == "ASSIGNED"
    assert revise["assigned_person_id"] == "TECH_BOB"


def test_validator_enforces_task_and_manual_rules(test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    errors, _warnings = validate_workflow_definition(test_db, "workorder", {
        "states": ["Draft", "Review", "Done", "Hold", "Other"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Review", "kind": "task"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
            {"from": "Review", "event": "HOLD", "to": "Hold", "line_kind": "positive"},
            {"from": "Review", "event": "OTHER", "to": "Other", "line_kind": "negative"},
        ],
    })
    assert any("role" in e.lower() for e in errors)
    assert any("two" in e.lower() or "positive" in e.lower() or "negative" in e.lower() for e in errors)

    manual_errors, _ = validate_workflow_definition(test_db, "workorder", {
        "states": ["Draft", "Choose", "Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Choose", "kind": "manual"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Choose"},
            {"from": "Choose", "event": "ONLY", "to": "Done"},
        ],
    })
    assert any("manual" in e.lower() and ("two" in e.lower() or "more than one" in e.lower()) for e in manual_errors)


def test_http_system_actor_cannot_bypass_assignee_gate(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    _publish(test_db, "v_system_bypass", {
        "states": ["Draft", "Review", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Review", "kind": "task", "role_id": "ROLE_TASK_OWNER"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })
    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Bypass", "description": "HTTP system actor", "priority": "Low"},
        "workflow_version": "v_system_bypass",
    })
    entity_id = created.json()["entity_id"]

    typed = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "someone.else@example.com",
        "actor_type": "system",
    })
    assert typed.status_code == 403, typed.text

    named = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "system",
    })
    assert named.status_code == 403, named.text


def test_closing_assignment_out_of_band_keeps_assignee_gate(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _role(test_db, id="ROLE_TASK_OWNER", name="Task Owner", role_type="PERSON", person_id="ALICE_SUP")
    _publish(test_db, "v_status_gate", {
        "states": ["Draft", "Review", "Done"],
        "terminal_states": ["Done"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Review", "kind": "task", "role_id": "ROLE_TASK_OWNER"},
            {"name": "Done", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Review"},
            {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })
    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Status gate", "description": "Inbox close", "priority": "Low"},
        "workflow_version": "v_status_gate",
    })
    entity_id = created.json()["entity_id"]
    tasks = client.get(f"/api/tasks/assignments?entity_type=workorder&entity_id={entity_id}").json()["items"]
    review = next(t for t in tasks if t["state_name"] == "Review")

    closed = client.put(f"/api/tasks/assignments/{review['id']}/status", json={"status": "COMPLETED"})
    assert closed.status_code == 400, closed.text

    denied = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "someone.else@example.com",
    })
    assert denied.status_code == 403, denied.text


def test_accept_all_ignores_unclaimed_assignments(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    if not test_db.query(PersonGroup).filter(PersonGroup.group_name == "REVIEWERS").first():
        test_db.add(PersonGroup(group_name="REVIEWERS", description="Review board"))
        test_db.commit()
    for person_id in ("ALICE_SUP", "TECH_BOB"):
        exists = test_db.query(PersonGroupMember).filter(
            PersonGroupMember.group_name == "REVIEWERS",
            PersonGroupMember.person_id == person_id,
        ).first()
        if not exists:
            test_db.add(PersonGroupMember(group_name="REVIEWERS", person_id=person_id, sequence=1))
    test_db.commit()
    _role(
        test_db,
        id="ROLE_REVIEW_BOARD",
        name="Review Board",
        role_type="PERSON_GROUP",
        group_name="REVIEWERS",
        resolution_strategy="broadcast",
    )
    _publish(test_db, "v_accept_all_unclaimed", {
        "states": ["Draft", "Board Review", "Approved", "Rejected"],
        "terminal_states": ["Approved", "Rejected"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Board Review", "kind": "task", "role_id": "ROLE_REVIEW_BOARD", "accept_mode": "all"},
            {"name": "Approved", "kind": "stop"},
            {"name": "Rejected", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Board Review"},
            {"from": "Board Review", "event": "ACCEPT", "to": "Approved", "line_kind": "positive"},
            {"from": "Board Review", "event": "DECLINE", "to": "Rejected", "line_kind": "negative"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })
    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Unclaimed", "description": "Extra empty assignment", "priority": "Low"},
        "workflow_version": "v_accept_all_unclaimed",
    })
    entity_id = created.json()["entity_id"]
    test_db.add(TaskAssignment(
        entity_type="workorder",
        entity_id=entity_id,
        state_name="Board Review",
        node_id="Board Review",
        status="ASSIGNED",
    ))
    test_db.commit()

    first = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "ALICE_SUP",
    })
    assert first.status_code == 200, first.text
    assert first.json().get("waiting_for_others") is True

    second = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "TECH_BOB",
    })
    assert second.status_code == 200, second.text
    assert second.json()["workflow_stage"] == "Approved"


def test_repeat_accept_routes_when_every_claimed_assignee_already_decided(client: TestClient, test_db: Session):
    _person(test_db, "ALICE_SUP", "Alice Supervisor", "alice.sup@example.com")
    _person(test_db, "TECH_BOB", "Bob Technician", "bob.tech@example.com")
    if not test_db.query(PersonGroup).filter(PersonGroup.group_name == "REVIEWERS").first():
        test_db.add(PersonGroup(group_name="REVIEWERS", description="Review board"))
        test_db.commit()
    for person_id in ("ALICE_SUP", "TECH_BOB"):
        exists = test_db.query(PersonGroupMember).filter(
            PersonGroupMember.group_name == "REVIEWERS",
            PersonGroupMember.person_id == person_id,
        ).first()
        if not exists:
            test_db.add(PersonGroupMember(group_name="REVIEWERS", person_id=person_id, sequence=1))
    test_db.commit()
    _role(
        test_db,
        id="ROLE_REVIEW_BOARD",
        name="Review Board",
        role_type="PERSON_GROUP",
        group_name="REVIEWERS",
        resolution_strategy="broadcast",
    )
    _publish(test_db, "v_accept_all_retry", {
        "states": ["Draft", "Board Review", "Approved", "Rejected"],
        "terminal_states": ["Approved", "Rejected"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Board Review", "kind": "task", "role_id": "ROLE_REVIEW_BOARD", "accept_mode": "all"},
            {"name": "Approved", "kind": "stop"},
            {"name": "Rejected", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Board Review"},
            {"from": "Board Review", "event": "ACCEPT", "to": "Approved", "line_kind": "positive"},
            {"from": "Board Review", "event": "DECLINE", "to": "Rejected", "line_kind": "negative"},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })
    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Retry", "description": "All already accepted", "priority": "Low"},
        "workflow_version": "v_accept_all_retry",
    })
    entity_id = created.json()["entity_id"]
    rows = test_db.query(TaskAssignment).filter(
        TaskAssignment.entity_id == entity_id,
        TaskAssignment.state_name == "Board Review",
    ).all()
    for row in rows:
        row.decision_event = "ACCEPT"
        row.status = "IN_PROGRESS"
    test_db.commit()

    retried = client.post("/api/workorder/transition", json={
        "entity_id": entity_id,
        "event_type": "ACCEPT",
        "actor_id": "ALICE_SUP",
    })
    assert retried.status_code == 200, retried.text
    assert retried.json()["workflow_stage"] == "Approved"


def test_manual_display_one_auto_routes_when_conditions_leave_one_option(client: TestClient, test_db: Session):
    from backend.models.conditions import ConditionDefinition

    test_db.add(ConditionDefinition(
        id="cond_high_priority_path",
        entity_type="workorder",
        label="High priority path",
        type="structured",
        definition={"logic": "AND", "rules": [{"type": "attribute", "field": "priority", "operator": "eq", "value": "High"}]},
        failure_policy="block",
    ))
    test_db.commit()
    _publish(test_db, "v_display_one_conditions", {
        "states": ["Draft", "Choose Path", "Path A", "Path B"],
        "terminal_states": ["Path A", "Path B"],
        "nodes": [
            {"name": "Draft", "kind": "start"},
            {"name": "Choose Path", "kind": "manual", "display_one": False},
            {"name": "Path A", "kind": "stop"},
            {"name": "Path B", "kind": "stop"},
        ],
        "transitions": [
            {"from": "Draft", "event": "START", "to": "Choose Path"},
            {"from": "Choose Path", "event": "GO_A", "to": "Path A", "sequence": 1, "conditions": ["cond_high_priority_path"]},
            {"from": "Choose Path", "event": "GO_B", "to": "Path B", "sequence": 2},
        ],
        "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
    })
    created = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "One remaining", "description": "Condition leaves one", "priority": "Low"},
        "workflow_version": "v_display_one_conditions",
    })
    assert created.status_code == 200, created.text
    assert created.json()["entity"]["workflow_stage"] == "Path B"
