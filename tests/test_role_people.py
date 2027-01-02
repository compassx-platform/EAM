"""A People role holds one or many people: who is in it, who is in no role, and who changed it."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.models.base import utc_now
from backend.models.person import Person
from backend.models.workflow import WorkflowDefinition
from backend.models.workflow_role import WorkflowRole, WorkflowRoleMember
from backend.services.compassx_users import CompassxUserError

TOKEN_HEADERS = {
    "X-Compassx-User-Token": "user-jwt",
    "X-Workspace-Id": "ws-1",
    "X-Workspace-Slug": "default",
}


@pytest.fixture
def people(test_db: Session):
    """Three people who work here, and one who has left."""
    for person_id, name, status in (
        ("ANA.ASH", "Ana Ash", "ACTIVE"),
        ("BEN.BIRCH", "Ben Birch", "ACTIVE"),
        ("CAT.CEDAR", "Cat Cedar", "ACTIVE"),
        ("OLD.OAK", "Old Oak", "INACTIVE"),
    ):
        test_db.add(Person(
            person_id=person_id,
            display_name=name,
            primary_email=f"{person_id.lower()}@example.com",
            status=status,
        ))
    test_db.commit()


def make_role(client: TestClient, role_id: str = "REVIEWER", **fields) -> dict:
    body = {"id": role_id, "name": role_id.title(), "role_type": "PERSON", **fields}
    response = client.post("/api/roles", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def ids_in(client: TestClient, role_id: str = "REVIEWER") -> list:
    response = client.get(f"/api/roles/{role_id}/people")
    assert response.status_code == 200, response.text
    return sorted(item["person_id"] for item in response.json()["items"])


def receivers(client: TestClient, role_id: str = "REVIEWER") -> list:
    response = client.post(f"/api/roles/{role_id}/resolve", json={})
    assert response.status_code == 200, response.text
    return sorted(person["person_id"] for person in response.json()["resolved_persons"])


def without_role(client: TestClient, **kwargs) -> list:
    response = client.get("/api/roles/no-role", params={"limit": 500}, **kwargs)
    assert response.status_code == 200, response.text
    return [item["person_id"] for item in response.json()["items"]]


def history(client: TestClient, role_id: str = "REVIEWER") -> list:
    response = client.get(f"/api/roles/{role_id}/history")
    assert response.status_code == 200, response.text
    return [(row["action"], row["person_id"]) for row in response.json()["items"]]


def start_review(client: TestClient, db: Session, version: str, **node) -> str:
    """Starts a work order that goes straight to a Review task, and returns its id."""
    db.add(WorkflowDefinition(
        entity_type="workorder",
        version_label=version,
        status="published",
        definition={
            "states": ["Draft", "Review", "Done"],
            "terminal_states": ["Done"],
            "nodes": [
                {"name": "Draft", "kind": "start"},
                {"name": "Review", "kind": "task", **node},
                {"name": "Done", "kind": "stop"},
            ],
            "transitions": [
                {"from": "Draft", "event": "START", "to": "Review"},
                {"from": "Review", "event": "ACCEPT", "to": "Done", "line_kind": "positive"},
            ],
            "auto_transitions": [{"from": "Draft", "event": "START", "when": []}],
        },
        published_at=utc_now(),
    ))
    db.commit()
    return new_work_order(client, version)


def new_work_order(client: TestClient, version: str) -> str:
    response = client.post("/api/workorder/create", json={
        "custom_fields": {"title": "Pump", "description": "Check the pump", "priority": "Low"},
        "workflow_version": version,
    })
    assert response.status_code == 200, response.text
    return response.json()["entity_id"]


def tasks_of(client: TestClient, entity_id: str) -> list:
    response = client.get(f"/api/tasks/assignments?entity_type=workorder&entity_id={entity_id}")
    return response.json()["items"]


def accept(client: TestClient, entity_id: str, actor_id: str):
    return client.post("/api/workorder/transition", json={
        "entity_id": entity_id, "event_type": "ACCEPT", "actor_id": actor_id,
    })


# ---- One person, as before ----

def test_a_role_with_one_person_works_as_before(client: TestClient, people):
    role = make_role(client, person_id="ANA.ASH")
    assert role["person_id"] == "ANA.ASH"
    assert role["person_name"] == "Ana Ash"
    assert role["people_count"] == 1
    assert receivers(client) == ["ANA.ASH"]

    changed = client.put("/api/roles/REVIEWER", json={"person_id": "BEN.BIRCH"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["person_id"] == "BEN.BIRCH"
    assert ids_in(client) == ["BEN.BIRCH"]

    emptied = client.put("/api/roles/REVIEWER", json={"person_id": ""})
    assert emptied.json()["person_id"] is None
    assert emptied.json()["people_count"] == 0
    assert receivers(client) == []


def test_a_role_saved_before_lists_existed_keeps_its_person(client: TestClient, test_db: Session, people):
    test_db.add(WorkflowRole(id="REVIEWER", name="Reviewer", role_type="PERSON", person_id="ANA.ASH"))
    test_db.commit()

    assert ids_in(client) == ["ANA.ASH"]
    assert client.get("/api/roles/REVIEWER").json()["people_count"] == 1
    assert client.get("/api/roles").json()["items"][0]["people_count"] == 1
    assert "ANA.ASH" not in without_role(client)
    assert client.get("/api/persons/ANA.ASH/roles").json()["role_ids"] == ["REVIEWER"]
    # Looking at the role does not write anything.
    assert test_db.query(WorkflowRoleMember).count() == 0

    added = client.post("/api/roles/REVIEWER/people", json={"person_ids": ["BEN.BIRCH"]})
    assert added.status_code == 201, added.text
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]
    assert client.get("/api/roles/REVIEWER").json()["person_id"] == "ANA.ASH"
    # Nobody knows who added the first person, so the history does not claim to.
    assert history(client) == [("ADDED", "BEN.BIRCH")]

    assert client.delete("/api/roles/REVIEWER/people/ANA.ASH").status_code == 200
    assert ids_in(client) == ["BEN.BIRCH"]
    assert client.get("/api/roles/REVIEWER").json()["person_id"] == "BEN.BIRCH"


def test_roles_that_already_exist_reach_the_same_people(client: TestClient, test_db: Session, people):
    """Each type as older versions saved it, some with a person left over from an earlier type."""
    test_db.add_all([
        WorkflowRole(id="ONE", name="One", role_type="PERSON", person_id="ANA.ASH"),
        WorkflowRole(id="LEFT", name="Left", role_type="PERSON", person_id="OLD.OAK"),
        WorkflowRole(id="EMPTY", name="Empty", role_type="PERSON"),
        WorkflowRole(id="TEAM", name="Team", role_type="PERSON_GROUP", group_name="MAINT_CREW_B", person_id="BEN.BIRCH"),
        WorkflowRole(id="FIELD", name="Field", role_type="DATASET_ATTRIBUTE", field_name="owner", person_id="BEN.BIRCH"),
        WorkflowRole(id="MAIL", name="Mail", role_type="EMAIL_ADDRESS", email_address="desk@example.com"),
    ])
    test_db.commit()
    reached = {}
    for role_id in ("ONE", "LEFT", "EMPTY", "TEAM", "FIELD", "MAIL"):
        found = client.post(f"/api/roles/{role_id}/resolve", json={"custom_fields": {"owner": "CAT.CEDAR"}}).json()
        reached[role_id] = [person["person_id"] for person in found["resolved_persons"]] or found["resolved_emails"]
    assert reached == {
        "ONE": ["ANA.ASH"],
        "LEFT": ["OLD.OAK"],
        "EMPTY": [],
        "TEAM": ["CHARLIE.TECH", "ALICE.SAFETY"],
        "FIELD": ["CAT.CEDAR"],
        "MAIL": ["desk@example.com"],
    }
    listed = {role["id"]: role["people_count"] for role in client.get("/api/roles").json()["items"]}
    assert listed == {"ONE": 1, "LEFT": 1, "EMPTY": 0, "TEAM": None, "FIELD": None, "MAIL": None}
    # Someone left over on a role of another type does not have that role.
    assert "BEN.BIRCH" in without_role(client)
    assert [role["id"] for role in client.get("/api/roles", params={"search": "birch"}).json()["items"]] == []


def test_the_only_person_of_an_old_role_can_be_removed(client: TestClient, test_db: Session, people):
    test_db.add(WorkflowRole(id="REVIEWER", name="Reviewer", role_type="PERSON", person_id="ANA.ASH"))
    test_db.commit()
    assert client.delete("/api/roles/REVIEWER/people/ana.ash").status_code == 200
    assert ids_in(client) == []
    assert client.get("/api/roles/REVIEWER").json()["person_id"] is None
    assert history(client) == [("REMOVED", "ANA.ASH")]


# ---- Many people and their tasks ----

def test_everyone_gets_the_task_and_the_first_to_finish_completes_it(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH", "CAT.CEDAR"])
    entity_id = start_review(client, test_db, "v_people", role_id="REVIEWER")

    tasks = tasks_of(client, entity_id)
    assert sorted(task["assigned_person_id"] for task in tasks) == ["ANA.ASH", "BEN.BIRCH", "CAT.CEDAR"]
    assert {task["status"] for task in tasks} == {"ASSIGNED"}
    # Each task keeps the lookup of its own person, not a copy of everyone in the role.
    for task in tasks:
        saved = task["resolution_trace"]["resolved_persons"]
        assert [person["person_id"] for person in saved] == [task["assigned_person_id"]]

    assert accept(client, entity_id, "stranger@example.com").status_code == 403
    done = accept(client, entity_id, "BEN.BIRCH")
    assert done.status_code == 200, done.text
    assert done.json()["workflow_stage"] == "Done"
    assert {(task["status"], task["completed_by"]) for task in tasks_of(client, entity_id)} == {("COMPLETED", "BEN.BIRCH")}


def test_all_must_accept_waits_for_everyone_in_the_role(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    entity_id = start_review(client, test_db, "v_people_all", role_id="REVIEWER", accept_mode="all")
    assert accept(client, entity_id, "ANA.ASH").json().get("waiting_for_others") is True
    assert accept(client, entity_id, "BEN.BIRCH").json()["workflow_stage"] == "Done"


def test_a_person_in_two_roles_of_one_step_gets_one_task(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    make_role(client, "SAFETY", person_ids=["BEN.BIRCH", "CAT.CEDAR"])
    entity_id = start_review(client, test_db, "v_two_roles", role_ids=["REVIEWER", "SAFETY"])
    assert sorted(task["assigned_person_id"] for task in tasks_of(client, entity_id)) == ["ANA.ASH", "BEN.BIRCH", "CAT.CEDAR"]


def test_removing_someone_keeps_the_person_and_their_open_tasks(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    entity_id = start_review(client, test_db, "v_remove", role_id="REVIEWER")
    assert {row["person_id"]: row["open_tasks"] for row in client.get("/api/roles/REVIEWER/people").json()["items"]} == {
        "ANA.ASH": 1, "BEN.BIRCH": 1,
    }

    removed = client.delete("/api/roles/REVIEWER/people/BEN.BIRCH")
    assert removed.status_code == 200, removed.text
    assert [row["person_id"] for row in removed.json()["items"]] == ["ANA.ASH"]
    assert client.get("/api/persons/BEN.BIRCH").json()["status"] == "ACTIVE"

    held = [task for task in tasks_of(client, entity_id) if task["assigned_person_id"] == "BEN.BIRCH"]
    assert [task["status"] for task in held] == ["ASSIGNED"]
    assert accept(client, entity_id, "BEN.BIRCH").status_code == 200
    later = new_work_order(client, "v_remove")
    assert [task["assigned_person_id"] for task in tasks_of(client, later)] == ["ANA.ASH"]


def test_the_last_person_can_be_removed(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH"])
    assert client.delete("/api/roles/REVIEWER/people/ANA.ASH").json()["total"] == 0
    assert client.get("/api/roles/REVIEWER").json()["people_count"] == 0
    assert client.delete("/api/roles/REVIEWER/people/ANA.ASH").status_code == 404


def test_inactive_people_are_skipped_unless_nobody_else_is_left(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    test_db.query(Person).filter(Person.person_id == "ANA.ASH").update({"status": "INACTIVE"})
    test_db.commit()
    assert receivers(client) == ["BEN.BIRCH"]
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]

    # An unassigned task is open to anyone, so the task still goes to the people in the role.
    test_db.query(Person).filter(Person.person_id == "BEN.BIRCH").update({"status": "INACTIVE"})
    test_db.commit()
    assert receivers(client) == ["ANA.ASH", "BEN.BIRCH"]


def test_a_delegate_is_not_counted_twice(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    now = utc_now()
    test_db.query(Person).filter(Person.person_id == "ANA.ASH").update({
        "workflow_delegate_id": "BEN.BIRCH",
        "delegate_from": now - timedelta(days=1),
        "delegate_to": now + timedelta(days=1),
    })
    test_db.commit()
    resolved = client.post("/api/roles/REVIEWER/resolve", json={}).json()["resolved_persons"]
    assert [(person["person_id"], person["is_delegate"]) for person in resolved] == [("BEN.BIRCH", False)]

    # Someone outside the role stands in for two people and still gets one task.
    test_db.query(Person).filter(Person.person_id.in_(["ANA.ASH", "BEN.BIRCH"])).update({
        "workflow_delegate_id": "CAT.CEDAR", "delegate_from": None, "delegate_to": None,
    })
    test_db.commit()
    resolved = client.post("/api/roles/REVIEWER/resolve", json={}).json()["resolved_persons"]
    assert [(person["person_id"], person["is_delegate"]) for person in resolved] == [("CAT.CEDAR", True)]


# ---- Adding people ----

def test_adding_someone_twice_changes_nothing(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH"])
    first = client.post("/api/roles/REVIEWER/people", json={"person_ids": ["ben.birch", "BEN.BIRCH", "ANA.ASH"]})
    assert first.status_code == 201, first.text
    assert first.json()["added"] == ["BEN.BIRCH"]
    again = client.post("/api/roles/REVIEWER/people", json={"person_ids": ["BEN.BIRCH"]})
    assert again.json()["added"] == []
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]
    assert history(client) == [("ADDED", "BEN.BIRCH"), ("ADDED", "ANA.ASH")]


@pytest.mark.parametrize("person_ids, message", [
    (["NO.SUCH"], "does not exist"),
    (["OLD.OAK"], "is inactive"),
    ([], "at least one person"),
])
def test_wrong_people_are_refused_and_nothing_changes(client: TestClient, people, person_ids, message):
    make_role(client, person_ids=["ANA.ASH"])
    response = client.post("/api/roles/REVIEWER/people", json={"person_ids": ["BEN.BIRCH", *person_ids] if person_ids else []})
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert ids_in(client) == ["ANA.ASH"]


def test_only_a_people_role_has_its_own_list(client: TestClient, people):
    group = client.post("/api/roles", json={
        "id": "CREW", "name": "Crew", "role_type": "PERSON_GROUP", "group_name": "MAINT_CREW_B",
    })
    assert group.status_code == 201, group.text
    shown = client.get("/api/roles/CREW/people").json()
    assert shown["source"] == "group"
    assert shown["group_name"] == "MAINT_CREW_B"
    assert sorted(item["person_id"] for item in shown["items"]) == ["ALICE.SAFETY", "CHARLIE.TECH"]
    assert client.post("/api/roles/CREW/people", json={"person_ids": ["ANA.ASH"]}).status_code == 400
    assert client.delete("/api/roles/CREW/people/ALICE.SAFETY").status_code == 400
    assert group.json()["people_count"] is None

    make_role(client, "VENDOR", role_type="EMAIL_ADDRESS", email_address="vendor@example.com")
    assert client.get("/api/roles/VENDOR/people").json()["source"] is None


def test_one_person_id_cannot_empty_a_role_with_many_people(client: TestClient, people):
    role = make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    # A caller that reads a role and sends it back changes nothing about its people.
    sent_back = client.put("/api/roles/REVIEWER", json={**role, "name": "Lead Reviewer"})
    assert sent_back.status_code == 200, sent_back.text
    assert sent_back.json()["name"] == "Lead Reviewer"
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]

    assert client.put("/api/roles/REVIEWER", json={"person_id": "CAT.CEDAR"}).status_code == 409
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]

    replaced = client.put("/api/roles/REVIEWER", json={"person_ids": ["BEN.BIRCH", "CAT.CEDAR"]})
    assert replaced.status_code == 200, replaced.text
    assert ids_in(client) == ["BEN.BIRCH", "CAT.CEDAR"]
    emptied = client.put("/api/roles/REVIEWER", json={"person_ids": []})
    assert emptied.status_code == 200, emptied.text
    assert ids_in(client) == []


def test_changing_the_type_takes_everyone_out(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    changed = client.put("/api/roles/REVIEWER", json={"role_type": "PERSON_GROUP", "group_name": "MAINT_CREW_B"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["person_id"] is None
    assert {"ANA.ASH", "BEN.BIRCH"} <= set(without_role(client))
    assert history(client)[:2] == [("REMOVED", "ANA.ASH"), ("REMOVED", "BEN.BIRCH")]

    back = client.put("/api/roles/REVIEWER", json={"role_type": "PERSON", "person_ids": ["CAT.CEDAR"]})
    assert back.status_code == 200, back.text
    assert ids_in(client) == ["CAT.CEDAR"]


def test_search_finds_the_roles_a_person_is_in(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    make_role(client, "SAFETY", person_ids=["CAT.CEDAR"])
    found = client.get("/api/roles", params={"search": "ben bir"}).json()
    assert [role["id"] for role in found["items"]] == ["REVIEWER"]


# ---- No role ----

def test_no_role_fills_and_empties_by_itself(client: TestClient, people):
    assert {"ANA.ASH", "BEN.BIRCH", "CAT.CEDAR"} <= set(without_role(client))
    assert "OLD.OAK" not in without_role(client)

    created = client.post("/api/persons", json={"display_name": "New Joiner", "person_id": "NEW.JOINER"})
    assert created.status_code == 201, created.text
    assert "NEW.JOINER" in without_role(client)

    make_role(client, person_ids=["NEW.JOINER"])
    assert "NEW.JOINER" not in without_role(client)
    client.delete("/api/roles/REVIEWER/people/NEW.JOINER")
    assert "NEW.JOINER" in without_role(client)


def test_a_group_role_counts_as_a_role(client: TestClient, people):
    assert "ALICE.SAFETY" in without_role(client)
    client.post("/api/roles", json={
        "id": "CREW", "name": "Crew", "role_type": "PERSON_GROUP", "group_name": "MAINT_CREW_B",
    })
    assert "ALICE.SAFETY" not in without_role(client)
    roles = client.get("/api/persons/ALICE.SAFETY/roles").json()
    assert roles["role_ids"] == []
    assert roles["group_roles"] == [{"id": "CREW", "name": "Crew", "group_name": "MAINT_CREW_B"}]


def test_no_role_can_be_searched_and_counted(client: TestClient, people):
    found = client.get("/api/roles/no-role", params={"search": "ben", "limit": 1}).json()
    assert [item["person_id"] for item in found["items"]] == ["BEN.BIRCH"]
    assert found["total"] == 1
    assert found["workspace_users"] == []
    assert found["workspace_error"] is None


# ---- Changing one person's roles ----

def test_changing_a_persons_roles_leaves_the_others_alone(client: TestClient, people):
    make_role(client, "TECHNICIAN", person_ids=["ANA.ASH", "BEN.BIRCH"])
    make_role(client, "SAFETY", person_ids=["ANA.ASH"])
    make_role(client)

    moved = client.patch("/api/persons/ANA.ASH/roles", json={"add": ["REVIEWER"], "remove": ["TECHNICIAN"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["role_ids"] == ["REVIEWER", "SAFETY"]
    assert ids_in(client, "TECHNICIAN") == ["BEN.BIRCH"]


def test_a_wrong_role_changes_nothing(client: TestClient, people):
    make_role(client, "TECHNICIAN", person_ids=["ANA.ASH"])
    make_role(client, "VENDOR", role_type="EMAIL_ADDRESS", email_address="vendor@example.com")
    missing = client.patch("/api/persons/ANA.ASH/roles", json={"add": ["NO_SUCH"], "remove": ["TECHNICIAN"]})
    assert missing.status_code == 404
    other_type = client.patch("/api/persons/ANA.ASH/roles", json={"add": ["VENDOR"], "remove": ["TECHNICIAN"]})
    assert other_type.status_code == 400
    assert ids_in(client, "TECHNICIAN") == ["ANA.ASH"]


def test_an_inactive_person_can_leave_a_role_but_not_join_one(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH"])
    make_role(client, "SAFETY")
    test_db.query(Person).filter(Person.person_id == "ANA.ASH").update({"status": "INACTIVE"})
    test_db.commit()
    assert client.patch("/api/persons/ANA.ASH/roles", json={"add": ["SAFETY"]}).status_code == 400
    assert client.patch("/api/persons/ANA.ASH/roles", json={"remove": ["REVIEWER"]}).json()["role_ids"] == []


# ---- History ----

def test_history_stays_after_a_person_and_a_role_are_deleted(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    assert client.delete("/api/persons/ANA.ASH").status_code == 200
    assert ids_in(client) == ["BEN.BIRCH"]
    assert client.get("/api/roles/REVIEWER").json()["person_id"] == "BEN.BIRCH"

    assert client.delete("/api/roles/REVIEWER").status_code == 200
    assert "BEN.BIRCH" in without_role(client)
    rows = client.get("/api/roles/REVIEWER/history").json()
    assert rows["total"] == 4
    assert [(row["action"], row["person_name"]) for row in rows["items"][:2]] == [
        ("REMOVED", "Ben Birch"), ("REMOVED", "Ana Ash"),
    ]
    assert {row["role_name"] for row in rows["items"]} == {"Reviewer"}


def test_history_names_who_made_the_change(client: TestClient, people):
    make_role(client)
    client.post("/api/roles/REVIEWER/people", json={"person_ids": ["ANA.ASH"]}, headers={"X-Actor-Id": "diana@example.com"})
    me = {"id": "user-1", "email": "portal.admin@example.com"}
    with patch("backend.routers.entities.actor_from_compassx", return_value=("portal.admin@example.com", [], me)):
        client.delete("/api/roles/REVIEWER/people/ANA.ASH", headers=TOKEN_HEADERS)
    rows = client.get("/api/roles/REVIEWER/history").json()["items"]
    assert [(row["action"], row["changed_by"]) for row in rows] == [
        ("REMOVED", "portal.admin@example.com"), ("ADDED", "diana@example.com"),
    ]


def test_nothing_changes_when_compassx_does_not_know_the_user(client: TestClient, people):
    make_role(client, person_ids=["ANA.ASH"])
    with patch("backend.routers.entities.actor_from_compassx", side_effect=CompassxUserError(401, "Not authenticated")):
        response = client.delete("/api/roles/REVIEWER/people/ANA.ASH", headers=TOKEN_HEADERS)
    assert response.status_code == 401
    assert ids_in(client) == ["ANA.ASH"]


def test_changes_that_move_nobody_do_not_need_compassx(client: TestClient, people):
    """A CompassX login lasts minutes. Saving a role or deleting a person worked after that, and still does."""
    role = make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    make_role(client, "VENDOR", role_type="EMAIL_ADDRESS", email_address="vendor@example.com")
    with patch("backend.routers.entities.actor_from_compassx", side_effect=CompassxUserError(401, "Token expired")):
        saved = client.put("/api/roles/REVIEWER", json={**role, "name": "Lead Reviewer"}, headers=TOKEN_HEADERS)
        assert saved.status_code == 200, saved.text
        assert client.post("/api/roles", json={
            "id": "OWNER", "name": "Owner", "role_type": "DATASET_ATTRIBUTE", "field_name": "owner",
        }, headers=TOKEN_HEADERS).status_code == 201
        assert client.delete("/api/roles/VENDOR", headers=TOKEN_HEADERS).status_code == 200
        assert client.delete("/api/persons/CAT.CEDAR", headers=TOKEN_HEADERS).status_code == 200

        # These move someone, so the history needs a name. Nothing is saved without one.
        assert client.delete("/api/roles/REVIEWER", headers=TOKEN_HEADERS).status_code == 401
        assert client.delete("/api/persons/ANA.ASH", headers=TOKEN_HEADERS).status_code == 401
    assert client.get("/api/persons/ANA.ASH").status_code == 200
    assert ids_in(client) == ["ANA.ASH", "BEN.BIRCH"]


# ---- CompassX workspace users ----

WORKSPACE = [
    {"principal_type": "user", "email": "Ana.Ash@example.com", "display_name": "Ana Ash", "role_id": "analyst"},
    {"principal_type": "user", "email": "nina@example.com", "display_name": "Nina New", "role_id": "analyst"},
    {"principal_type": "user", "email": "ben.birch@other.com", "display_name": "Other Ben", "role_id": "analyst"},
    {"principal_type": "user", "email": None, "display_name": None, "role_id": "analyst"},
    {"principal_type": "group", "display_name": "Everyone", "role_id": "analyst"},
]


@pytest.fixture
def inside_compassx():
    me = {"id": "user-1", "email": "portal.admin@example.com"}
    with patch("backend.routers.entities.actor_from_compassx", return_value=("portal.admin@example.com", [], me)), \
            patch("backend.routers.roles.fetch_workspace_members", return_value=WORKSPACE), \
            patch("backend.routers.persons.fetch_workspace_members", return_value=WORKSPACE):
        yield


def test_no_role_shows_workspace_users_who_are_not_in_people(client: TestClient, people, inside_compassx):
    body = client.get("/api/roles/no-role", headers=TOKEN_HEADERS).json()
    assert body["workspace_users"] == [
        {"email": "nina@example.com", "display_name": "Nina New"},
        {"email": "ben.birch@other.com", "display_name": "Other Ben"},
    ]
    searched = client.get("/api/roles/no-role", params={"search": "nina"}, headers=TOKEN_HEADERS).json()
    assert [user["email"] for user in searched["workspace_users"]] == ["nina@example.com"]


def test_giving_a_workspace_user_a_role_adds_them_to_people(client: TestClient, people, inside_compassx):
    make_role(client)
    added = client.post(
        "/api/persons/from-workspace",
        json={"email": "nina@example.com", "role_ids": ["REVIEWER"]},
        headers=TOKEN_HEADERS,
    )
    assert added.status_code == 201, added.text
    assert added.json() == {"person_id": "NINA", "role_ids": ["REVIEWER"], "group_roles": []}
    person = client.get("/api/persons/NINA").json()
    assert (person["display_name"], person["primary_email"]) == ("Nina New", "nina@example.com")
    assert ids_in(client) == ["NINA"]
    left = client.get("/api/roles/no-role", headers=TOKEN_HEADERS).json()["workspace_users"]
    assert "nina@example.com" not in [user["email"] for user in left]

    again = client.post("/api/persons/from-workspace", json={"email": "nina@example.com"}, headers=TOKEN_HEADERS)
    assert again.status_code == 404


def test_a_workspace_user_never_takes_over_someone_elses_person_id(client: TestClient, people, inside_compassx):
    added = client.post("/api/persons/from-workspace", json={"email": "ben.birch@other.com"}, headers=TOKEN_HEADERS)
    assert added.status_code == 201, added.text
    assert added.json()["person_id"] == "BEN.BIRCH@OTHER.COM"
    assert client.get("/api/persons/BEN.BIRCH").json()["display_name"] == "Ben Birch"


def test_a_workspace_user_is_not_saved_when_the_role_is_wrong(client: TestClient, people, inside_compassx):
    refused = client.post(
        "/api/persons/from-workspace",
        json={"email": "nina@example.com", "role_ids": ["NO_SUCH"]},
        headers=TOKEN_HEADERS,
    )
    assert refused.status_code == 404
    assert client.get("/api/persons/NINA").status_code == 404


def test_people_still_show_when_compassx_does_not_answer(client: TestClient, people):
    with patch("backend.routers.roles.fetch_workspace_members", side_effect=CompassxUserError(502, "No answer")):
        body = client.get("/api/roles/no-role", headers=TOKEN_HEADERS).json()
    assert body["total"] >= 3
    assert body["workspace_error"] == {"status": 502, "message": "No answer"}


def test_workspace_users_need_compassx(client: TestClient, people):
    response = client.post("/api/persons/from-workspace", json={"email": "nina@example.com"})
    assert response.status_code == 400


# ---- The preview on the role page ----

@pytest.mark.parametrize("role, fields, expected", [
    ({"role_type": "PERSON", "person_ids": ["ANA.ASH", "BEN.BIRCH"]}, {}, ["ANA.ASH", "BEN.BIRCH"]),
    ({"role_type": "PERSON", "person_id": "ANA.ASH"}, {}, ["ANA.ASH"]),
    ({"role_type": "PERSON", "person_ids": []}, {}, []),
    ({"role_type": "PERSON_GROUP", "group_name": "MAINT_CREW_B"}, {}, ["CHARLIE.TECH", "ALICE.SAFETY"]),
    ({"role_type": "DATASET_ATTRIBUTE", "field_name": "lead"}, {"lead": "CAT.CEDAR"}, ["CAT.CEDAR"]),
])
def test_preview_answers_the_request_the_page_sends(client: TestClient, test_db: Session, people, role, fields, expected):
    response = client.post("/api/roles/resolve-preview", json={
        "payload": {"id": "REVIEWER", "name": "Reviewer", "resolution_strategy": "broadcast", **role},
        "req_data": {"custom_fields": fields},
    })
    assert response.status_code == 200, response.text
    assert [person["person_id"] for person in response.json()["resolved_persons"]] == expected
    assert test_db.query(WorkflowRole).count() == 0
    assert test_db.query(WorkflowRoleMember).count() == 0


def test_a_deleted_role_leaves_no_people_rows(client: TestClient, test_db: Session, people):
    make_role(client, person_ids=["ANA.ASH", "BEN.BIRCH"])
    assert test_db.query(WorkflowRoleMember).count() == 2
    client.delete("/api/roles/REVIEWER")
    assert test_db.query(WorkflowRoleMember).count() == 0
