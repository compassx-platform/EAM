"""Short record numbers: where they are stored, and how the next one is taken."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from backend.database import Base, ensure_schema_compatibility
from backend.models.entities import DynamicEntity, DynamicEntityEvent
from backend.models.entity_type import EntityTypeDefinition
from backend.models.escalation import EscalationLog
from backend.models.notification import InAppNotification
from backend.models.person import Person
from backend.models.record_number import RecordNumberSeries
from backend.models.task_assignment import TaskAssignment
from backend.models.workflow import WorkflowDefinition
from backend.models.workflow_role import WorkflowRole
from backend.services.command_handler import create_entity, propose_transition
from backend.services.escalation_service import escalate_single_task
from backend.services.field_validator import FieldValidationError
from backend.services.projector import rebuild_entity_from_events
from backend.services.record_number_service import linked_numbers, take_next_number
from tests.test_configurable_records import _create, _move, _plant, _setup, _status

RECORD_INDEXES = {"uq_dynamic_entity_record_number", "ix_dynamic_entity_record_seq"}


def _record(entity_type, number=None, seq=None):
    return DynamicEntity(
        entity_type=entity_type,
        status="Draft",
        workflow_version="v1",
        custom_fields={},
        record_number=number,
        record_seq=seq,
    )


def test_one_record_type_cannot_repeat_a_number(test_db):
    test_db.add(_record("workorder", "WO-1001", 1001))
    test_db.commit()

    test_db.add(_record("workorder", "WO-1001", 1001))
    with pytest.raises(IntegrityError):
        test_db.commit()
    test_db.rollback()

    assert test_db.query(DynamicEntity).filter(DynamicEntity.record_number == "WO-1001").count() == 1


def test_two_record_types_can_hold_the_same_number(test_db):
    test_db.add_all([_record("workorder", "X-1001", 1001), _record("permit", "X-1001", 1001)])
    test_db.commit()

    assert test_db.query(DynamicEntity).filter(DynamicEntity.record_seq == 1001).count() == 2


def test_records_without_a_number_are_still_allowed(test_db):
    before = test_db.query(DynamicEntity).filter(DynamicEntity.record_number.is_(None)).count()
    test_db.add_all([_record("workorder"), _record("workorder")])
    test_db.commit()

    assert test_db.query(DynamicEntity).filter(DynamicEntity.record_number.is_(None)).count() == before + 2


def test_a_record_type_has_one_counter(test_db):
    test_db.add(RecordNumberSeries(entity_type="workorder", prefix="WO-", last_number=1000))
    test_db.commit()
    test_db.expunge_all()

    test_db.add(RecordNumberSeries(entity_type="workorder", prefix="JOB-", last_number=1))
    with pytest.raises(IntegrityError):
        test_db.commit()
    test_db.rollback()

    assert test_db.query(RecordNumberSeries).one().prefix == "WO-"


def test_an_older_database_gains_the_columns_and_keeps_its_records(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}", poolclass=NullPool)
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE dynamic_entity (id VARCHAR(36) PRIMARY KEY, entity_type VARCHAR(50) NOT NULL, "
            "status VARCHAR(100) NOT NULL, workflow_version VARCHAR(100) NOT NULL, workflow_stage VARCHAR(100), "
            "last_event_id VARCHAR(36), custom_fields JSON NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        ))
        conn.execute(text(
            "INSERT INTO dynamic_entity VALUES ('old-1', 'workorder', 'Draft', 'v1', 'Draft', NULL, "
            "'{\"title\": \"Pump\"}', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"
        ))

    # The app does this each time it starts, so a second start must change nothing.
    for _ in range(2):
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        ensure_schema_compatibility(db)
        db.close()

    schema = inspect(engine)
    assert {"record_number", "record_seq"} <= {column["name"] for column in schema.get_columns("dynamic_entity")}
    assert RECORD_INDEXES <= {index["name"] for index in schema.get_indexes("dynamic_entity")}
    assert schema.has_table("record_number_series")

    db = sessionmaker(bind=engine)()
    old = db.query(DynamicEntity).one()
    assert (old.id, old.custom_fields, old.record_number) == ("old-1", {"title": "Pump"}, None)

    old.record_number = "WO-1001"
    db.add(_record("workorder", "WO-1001", 1001))
    with pytest.raises(IntegrityError):
        db.commit()
    db.close()


def test_numbers_follow_the_counter(test_db):
    test_db.add(RecordNumberSeries(entity_type="workorder", prefix="WO-", last_number=1000))
    test_db.commit()

    taken = [take_next_number(test_db, "workorder") for _ in range(3)]
    test_db.commit()

    assert [(item.number, item.seq) for item in taken] == [("WO-1001", 1001), ("WO-1002", 1002), ("WO-1003", 1003)]
    assert test_db.query(RecordNumberSeries).one().last_number == 1003


def test_each_record_type_counts_on_its_own(test_db):
    test_db.add_all([
        RecordNumberSeries(entity_type="workorder", prefix="WO-", last_number=1000),
        RecordNumberSeries(entity_type="permit", prefix="PTW-", last_number=1000),
    ])
    test_db.commit()

    assert take_next_number(test_db, "workorder").number == "WO-1001"
    assert take_next_number(test_db, "permit").number == "PTW-1001"
    assert take_next_number(test_db, " WorkOrder ").number == "WO-1002"


def test_a_record_type_without_a_counter_gets_no_number(test_db):
    assert take_next_number(test_db, "workorder") is None
    assert test_db.query(RecordNumberSeries).count() == 0


def test_a_failed_save_gives_its_number_back(test_db):
    test_db.add(RecordNumberSeries(entity_type="workorder", prefix="WO-", last_number=1000))
    test_db.commit()

    assert take_next_number(test_db, "workorder").number == "WO-1001"
    test_db.rollback()

    assert take_next_number(test_db, "workorder").number == "WO-1001"


def test_people_who_save_together_get_different_numbers(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'busy.db').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    Base.metadata.create_all(bind=engine)
    new_session = sessionmaker(bind=engine)
    with new_session() as db:
        db.add(RecordNumberSeries(entity_type="workorder", prefix="WO-", last_number=1000))
        db.commit()

    def save_record(_):
        with new_session() as db:
            taken = take_next_number(db, "workorder")
            db.add(_record("workorder", taken.number, taken.seq))
            db.commit()
            return taken.seq

    with ThreadPoolExecutor(max_workers=8) as people:
        taken = list(people.map(save_record, range(40)))

    assert sorted(taken) == list(range(1001, 1041))
    with new_session() as db:
        assert db.query(DynamicEntity).count() == 40


def _number(db, **prefixes):
    for entity_type, prefix in prefixes.items():
        db.add(RecordNumberSeries(entity_type=entity_type, prefix=prefix, last_number=1000))
    db.commit()


def _last(db, entity_type):
    db.expire_all()
    return db.get(RecordNumberSeries, entity_type).last_number


WORK_ORDER = {"title": "Replace pump seal", "priority": "High"}


def test_a_new_record_and_its_clone_each_get_a_number(client, test_db):
    _number(test_db, workorder="WO-")

    first = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]
    # Cloning opens the create form with the first record's fields and saves it as a new record.
    clone = client.post("/api/workorder/create", json={"custom_fields": first["custom_fields"]}).json()["entity"]

    assert (first["record_number"], clone["record_number"]) == ("WO-1001", "WO-1002")
    opened = client.get(f"/api/workorder/{first['id']}").json()
    assert opened["entity"]["record_number"] == "WO-1001"
    created = next(event for event in opened["events"] if event["event_type"] == "CREATED")
    assert (created["payload"]["record_number"], created["payload"]["record_seq"]) == ("WO-1001", 1001)


def test_a_record_type_that_is_not_numbered_works_as_before(client):
    created = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER})

    assert created.status_code == 200
    assert created.json()["entity"]["record_number"] is None


def test_csv_import_numbers_each_new_row(client, test_db):
    _number(test_db, workorder="WO-")
    rows = "id,status,title,priority\n,,First,Medium\n,,Bad,NotAPriority\n,,Second,Medium\n"

    result = client.post(
        "/api/bulk/records/import?entity_type=workorder", files={"file": ("workorders.csv", rows, "text/csv")},
    ).json()

    assert (result["created"], result["skipped"]) == (2, 1)
    saved = test_db.query(DynamicEntity).filter(DynamicEntity.record_seq.isnot(None)).order_by(DynamicEntity.record_seq)
    assert [(row.record_number, row.custom_fields["title"]) for row in saved] == [("WO-1001", "First"), ("WO-1002", "Second")]


def test_copied_lines_and_generated_records_are_numbered(client, test_db):
    _setup(client)  # New record types are numbered from the start, as LIN- and CAR- here
    _plant(test_db)

    plan = _create(client, "card", {})
    _create(client, "line", {"template_id": plan["entity_id"], "title": "Step"})
    job = _create(client, "card", {"plan_id": plan["entity_id"]})
    assert _move(client, "card", job["entity_id"], "APPROVE").status_code == 200
    copied = client.get(f"/api/card/{job['entity_id']}/children").json()["groups"][0]["items"]
    assert [row["record_number"] for row in copied] == ["LIN-1002"]

    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    schedule = _create(client, "schedule", {"due_at": yesterday, "site_id": "BED1", "asset_id": "PUMP2", "meter_point": "M1"})
    assert _move(client, "schedule", schedule["entity_id"], "GENERATE").status_code == 200
    generated = _status(client, "schedule", schedule["entity_id"])["custom_fields"]["generated_id"]
    assert _status(client, "card", generated)["record_number"] == "CAR-1003"


def test_a_child_process_record_is_numbered(test_db):
    _number(test_db, workorder="WO-", permit="PTW-")
    test_db.add(WorkflowDefinition(
        id="wo_numbered", entity_type="workorder", version_label="wo_numbered", status="published",
        created_at=datetime.now(timezone.utc), published_at=datetime.now(timezone.utc),
        definition={
            "states": ["Draft", "Safety", "Work"],
            "nodes": [
                {"name": "Draft", "kind": "state"},
                {"name": "Safety", "kind": "subprocess", "subprocess_id": "sub", "subprocess_entity_type": "permit",
                 "autocreate_child": True, "resume_event": "RESOLVED", "on_child_terminal_states": ["CLOSED"]},
                {"name": "Work", "kind": "state"},
            ],
            "transitions": [
                {"from": "Draft", "event": "SUBMIT", "to": "Safety"},
                {"from": "Safety", "event": "RESOLVED", "to": "Work"},
            ],
        },
    ))
    test_db.commit()

    parent = create_entity(test_db, "workorder", "alice", workflow_version="wo_numbered", custom_fields=WORK_ORDER)
    propose_transition(test_db, "workorder", parent["entity_id"], "SUBMIT", "alice")

    assert parent["entity"]["record_number"] == "WO-1001"
    child = test_db.query(DynamicEntity).filter(DynamicEntity.record_number == "PTW-1001").one()
    assert child.entity_type == "permit"


def test_an_ai_tool_record_is_numbered(test_db, monkeypatch):
    from backend.mcp_server.tools.records import records_create, records_get

    monkeypatch.setattr("backend.mcp_server.context.SessionLocal", lambda: test_db)
    _number(test_db, workorder="WO-")

    created = records_create(entity_type="workorder", custom_fields=WORK_ORDER)

    assert created["success"] is True
    assert test_db.query(DynamicEntity).filter(DynamicEntity.record_number == "WO-1001").one().id == created["id"]


def test_a_save_that_fails_does_not_use_up_a_number(test_db, monkeypatch):
    _number(test_db, workorder="WO-")

    with pytest.raises(FieldValidationError):
        create_entity(test_db, "workorder", "alice", custom_fields={"title": "Bad", "priority": "NotAPriority"})
    assert _last(test_db, "workorder") == 1000

    with monkeypatch.context() as broken:
        def fail(**_):
            raise RuntimeError("The save failed after the number was taken.")
        broken.setattr("backend.services.command_handler.create_task_assignments_for_state", fail)
        with pytest.raises(RuntimeError):
            create_entity(test_db, "workorder", "alice", custom_fields=WORK_ORDER)
    assert _last(test_db, "workorder") == 1000

    # Inside a larger save, the caller undoes everything together.
    assert create_entity(test_db, "workorder", "alice", custom_fields=WORK_ORDER, commit=False)["entity"]["record_number"] == "WO-1001"
    test_db.rollback()

    assert create_entity(test_db, "workorder", "alice", custom_fields=WORK_ORDER)["entity"]["record_number"] == "WO-1001"


@pytest.mark.parametrize("numbered, expected", [(True, "WO-1001"), (False, None)])
def test_a_caller_cannot_supply_a_number(client, test_db, numbered, expected):
    if numbered:
        _number(test_db, workorder="WO-")

    created = client.post("/api/workorder/create", json={
        "custom_fields": WORK_ORDER, "payload": {"comment": "Hi", "record_number": "WO-9", "record_seq": 9},
    }).json()["entity"]

    assert created["record_number"] == expected
    event = test_db.query(DynamicEntityEvent).filter_by(entity_id=created["id"], event_type="CREATED").one()
    assert event.payload["comment"] == "Hi"
    assert event.payload.get("record_number") == expected


def test_a_rebuilt_record_keeps_its_number(test_db):
    _number(test_db, workorder="WO-")
    record_id = create_entity(test_db, "workorder", "alice", custom_fields=WORK_ORDER)["entity_id"]

    assert rebuild_entity_from_events(test_db, "workorder", record_id)["record_number"] == "WO-1001"

    test_db.delete(test_db.get(DynamicEntity, record_id))
    test_db.commit()
    assert rebuild_entity_from_events(test_db, "workorder", record_id)["record_number"] == "WO-1001"
    assert test_db.get(DynamicEntity, record_id).record_seq == 1001
    assert _last(test_db, "workorder") == 1001


def _setting(client, entity_type):
    return client.get(f"/api/entity-types/{entity_type}").json()["record_number"]


def _save(client, entity_type, **setting):
    return client.put(f"/api/entity-types/{entity_type}/record-number", json=setting)


def _new_type(client, name, display_name, **setting):
    return client.post("/api/entity-types", json={"name": name, "display_name": display_name, **setting})


def test_turning_numbering_on_numbers_older_records_first(client, test_db):
    old = test_db.query(DynamicEntity).filter_by(entity_type="workorder").order_by(DynamicEntity.created_at, DynamicEntity.id).all()
    # Three records created on known days, saved in a different order than they were created
    for record, day in zip(old, (3, 1, 2)):
        record.created_at = datetime(2026, 1, day, tzinfo=timezone.utc)
        record.updated_at = datetime(2026, 2, day, tzinfo=timezone.utc)
    test_db.commit()
    by_day = [record.id for record in sorted(old[:3], key=lambda record: record.created_at)]
    touched = {record.id: record.updated_at for record in old}
    fields = {record.id: dict(record.custom_fields) for record in old}
    assert len(old) >= 3
    assert _setting(client, "workorder") == {
        "enabled": False, "prefix": "WO-", "next_number": 1001, "records_without_number": len(old),
    }

    saved = _save(client, "workorder", prefix="wo-", next_number=1001)

    assert saved.status_code == 200, saved.text
    assert saved.json() == {
        "enabled": True, "prefix": "WO-", "next_number": 1001 + len(old), "records_without_number": 0, "numbered": len(old),
    }
    test_db.expire_all()
    assert [test_db.get(DynamicEntity, record_id).record_number for record_id in by_day] == ["WO-1001", "WO-1002", "WO-1003"]
    for record_id in touched:
        record = test_db.get(DynamicEntity, record_id)
        assert record.updated_at == touched[record_id]  # A workflow time limit must not start again
        assert record.custom_fields == fields[record_id]
    created = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]
    assert created["record_number"] == f"WO-{1001 + len(old)}"
    assert test_db.query(DynamicEntity).filter(DynamicEntity.entity_type == "permit", DynamicEntity.record_seq.isnot(None)).count() == 0


def test_an_older_record_still_moves_and_rebuilds_after_it_is_numbered(client, test_db):
    created = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]
    _save(client, "workorder", prefix="WO-")
    opened = client.get(f"/api/workorder/{created['id']}").json()
    number = opened["entity"]["record_number"]

    assert number.startswith("WO-")
    last = opened["events"][-1]
    assert (last["event_type"], last["event_id"]) == ("RECORD_NUMBERED", opened["entity"]["last_event_id"])
    assert opened["entity"]["status"] == created["status"]
    step = client.get(f"/api/workorder/{created['id']}/valid-transitions").json()["valid_transitions"][0]
    moved = client.post("/api/workorder/transition", json={
        "entity_id": created["id"], "event_type": step["event_type"], "actor_roles": ["Admin", "Supervisor"],
        "expected_last_event_id": opened["entity"]["last_event_id"],
    })
    assert moved.status_code != 409, moved.text

    test_db.expire_all()
    test_db.delete(test_db.get(DynamicEntity, created["id"]))
    test_db.commit()
    assert rebuild_entity_from_events(test_db, "workorder", created["id"])["record_number"] == number


def test_a_changed_prefix_applies_to_later_records_only(client, test_db):
    _save(client, "workorder", prefix="WO-", next_number=1)
    first = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]

    changed = _save(client, "workorder", prefix="JOB-").json()
    second = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]
    _save(client, "workorder", prefix="JOB-", next_number=5000)
    third = client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER}).json()["entity"]

    seq = int(first["record_number"].removeprefix("WO-"))
    assert (changed["numbered"], changed["next_number"]) == (0, seq + 1)
    assert (second["record_number"], third["record_number"]) == (f"JOB-{seq + 1}", "JOB-5000")
    assert client.get(f"/api/workorder/{first['id']}").json()["entity"]["record_number"] == first["record_number"]
    # WO- still finds the older work orders, so another type cannot take it over
    assert _save(client, "permit", prefix="WO").status_code == 400


@pytest.mark.parametrize("setting, message", [
    ({"prefix": ""}, "letters and dashes"),
    ({"prefix": "WO1-"}, "letters and dashes"),
    ({"prefix": "-WO"}, "letters and dashes"),
    ({"prefix": "W O"}, "letters and dashes"),
    ({"prefix": "A" * 21}, "letters and dashes"),
    ({"prefix": "PTW-"}, "already belongs to Permit to Work"),
    ({"prefix": "P-TW"}, "already belongs to Permit to Work"),
    ({"prefix": "WO-", "next_number": 0}, "between 1 and"),
    ({"prefix": "WO-", "next_number": 5}, "already used"),
])
def test_a_setting_that_would_confuse_people_is_refused(client, test_db, setting, message):
    _save(client, "permit", prefix="PTW-")
    _save(client, "workorder", prefix="WO-")
    before = _setting(client, "workorder")

    refused = _save(client, "workorder", **setting)

    assert refused.status_code == 400
    assert message in refused.json()["detail"]
    assert _setting(client, "workorder") == before


def test_a_new_record_type_starts_numbered(client, test_db):
    assert _new_type(client, "incident", "Incident").json()["record_number"]["prefix"] == "INC-"
    assert _new_type(client, "inclusion", "Inclusion").json()["record_number"]["prefix"] == "INCL-"
    assert _new_type(client, "pm_plan", "PM Plan").json()["record_number"]["prefix"] == "PM-"
    assert _new_type(client, "hot_work", "Hot Work Permit").json()["record_number"] == {
        "enabled": True, "prefix": "HWP-", "next_number": 1001, "records_without_number": 0,
    }
    chosen = _new_type(client, "move", "Move", record_prefix="mv-", record_next_number=7).json()["record_number"]
    assert (chosen["prefix"], chosen["next_number"]) == ("MV-", 7)

    taken = _new_type(client, "copy", "Copy", record_prefix="MV-")
    assert taken.status_code == 400
    assert client.get("/api/entity-types/copy").status_code == 404


def test_types_made_by_an_ai_tool_or_an_imported_workflow_start_numbered(test_db, monkeypatch):
    from backend.mcp_server.tools.entity import entity_type_create, entity_type_delete
    from backend.services.workflow_template_service import import_workflow_bundle

    monkeypatch.setattr("backend.mcp_server.context.SessionLocal", lambda: test_db)
    assert entity_type_create(name="audit", display_name="Site Audit")["success"] is True
    assert test_db.get(RecordNumberSeries, "audit").prefix == "SA-"

    import_workflow_bundle(test_db, {
        "manifest": {"name": "Shutdown", "entity_type": "shutdown_job"},
        "workflow": {
            "states": ["Open", "Done"], "entry_state": "Open", "terminal_states": ["Done"],
            "transitions": [{"from": "Open", "to": "Done", "event": "FINISH", "conditions": []}],
        },
    })
    assert test_db.get(RecordNumberSeries, "shutdown_job").prefix == "SJ-"

    assert entity_type_delete("audit")["success"] is True
    assert test_db.get(RecordNumberSeries, "audit") is None


def test_deleting_a_record_type_frees_its_prefix(client, test_db):
    _new_type(client, "incident", "Incident")
    assert client.delete("/api/entity-types/incident").status_code == 200
    assert _new_type(client, "incident", "Incident").json()["record_number"]["prefix"] == "INC-"


def test_many_older_records_are_all_numbered(client, test_db):
    test_db.add(EntityTypeDefinition(name="reading", display_name="Reading"))
    test_db.add_all([_record("reading") for _ in range(1203)])
    test_db.commit()

    assert _save(client, "reading", prefix="RD-").json()["numbered"] == 1203

    numbers = [row[0] for row in test_db.query(DynamicEntity.record_seq).filter(DynamicEntity.entity_type == "reading")]
    assert sorted(numbers) == list(range(1001, 2204))


def _find(client, typed):
    found = client.get("/api/record-search", params={"q": typed})
    assert found.status_code == 200, found.text
    return [match["record_number"] for match in found.json()["matches"]]


@pytest.fixture
def jobs(client, test_db):
    """Two work orders and one permit: WO-1001, WO-1002, and PTW-1001."""
    _number(test_db, workorder="WO-", permit="PTW-")
    made = [
        create_entity(test_db, "workorder", "alice", custom_fields=WORK_ORDER)["entity"],
        create_entity(test_db, "workorder", "alice", custom_fields={"title": "WO-1001 follow-up", "priority": "High"})["entity"],
        create_entity(test_db, "permit", "alice", custom_fields={
            "title": "Hot work", "permit_type": "Hot Work", "location": "Bay 4", "hazards_identified": "Sparks",
        })["entity"],
    ]
    return {record["record_number"]: record for record in made}


@pytest.mark.parametrize("typed", [
    "WO-1001", "wo-1001", "wo1001", "Wo 1001", "  WO-1001  ", "WO - 1001", "WO\u20131001", "#WO-1001", "WO-1001.", "WO-01001",
])
def test_every_way_of_typing_an_id_finds_that_record_only(client, jobs, typed):
    assert _find(client, typed) == ["WO-1001"]


def test_a_number_alone_finds_one_record_in_each_type(client, jobs):
    assert _find(client, "1001") == ["PTW-1001", "WO-1001"]
    assert _find(client, "1002") == ["WO-1002"]


def test_the_long_id_still_finds_its_record(client, jobs):
    assert _find(client, jobs["WO-1002"]["id"]) == ["WO-1002"]
    assert _find(client, jobs["WO-1002"]["id"].upper()) == ["WO-1002"]


@pytest.mark.parametrize("typed", [
    "", "   ", "WO-", "WO", "WO-9999", "WO-100", "WO-10011", "O-1001", "XWO-1001", "JOB-1001", "Replace pump seal",
    "1001-WO", "%", "WO-%", "'; DROP TABLE dynamic_entity; --", "WO-" + "9" * 40, "9" * 90, "\u0661\u0660\u0660\u0661",
])
def test_anything_else_finds_nothing(client, jobs, typed):
    assert _find(client, typed) == []


def test_a_match_says_what_the_record_is(client, jobs):
    match = client.get("/api/record-search", params={"q": "ptw1001"}).json()["matches"][0]

    assert (match["id"], match["entity_type"]) == (jobs["PTW-1001"]["id"], "permit")
    assert (match["type_name"], match["custom_fields"]["title"]) == ("Permit to Work", "Hot work")
    assert match["status"]


def test_an_older_prefix_is_still_found_after_it_changes(client, jobs):
    _save(client, "workorder", prefix="HOT-WORK-")
    client.post("/api/workorder/create", json={"custom_fields": WORK_ORDER})

    assert _find(client, "wo1001") == ["WO-1001"]
    assert _find(client, "hotwork1003") == _find(client, "HOT-WORK-1003") == ["HOT-WORK-1003"]
    assert _find(client, "WO-1003") == []


def test_records_without_numbers_are_not_mixed_in(client, test_db):
    client.post("/api/workorder/create", json={"custom_fields": {"title": "1001", "priority": "High"}})

    assert _find(client, "1001") == []


def _messages(db):
    return [note.message for note in db.query(InAppNotification).order_by(InAppNotification.created_at)]


def test_lists_and_details_name_linked_records_by_their_short_id(client, test_db, jobs):
    permit, job = jobs["PTW-1001"], jobs["WO-1001"]
    client.patch(f"/api/workorder/{job['id']}", json={"custom_fields": {"linked_permit_id": permit["id"]}})

    listed = client.get("/api/workorder").json()
    opened = client.get(f"/api/workorder/{job['id']}").json()

    assert listed["linked_numbers"] == opened["linked_numbers"] == {permit["id"]: "PTW-1001"}
    # The link itself stays the long ID, so nothing that follows it changes
    assert opened["entity"]["custom_fields"]["linked_permit_id"] == permit["id"]
    assert client.get("/api/permit").json()["linked_numbers"] == {}


def test_a_link_inside_a_list_is_named_and_a_picture_is_skipped(test_db, jobs):
    permit = jobs["PTW-1001"]["id"]
    several = DynamicEntity(custom_fields={"permits": [permit, "x"], "other": f"{permit},{jobs['WO-1002']['id']}"})
    picture = DynamicEntity(custom_fields={"photo": "data:image/png;base64," + "A" * 20_000 + permit, "count": 3, "none": None})

    assert linked_numbers(test_db, [several]) == {permit: "PTW-1001", jobs["WO-1002"]["id"]: "WO-1002"}
    assert linked_numbers(test_db, [picture]) == {}


def test_csv_shows_the_short_id_and_can_update_by_it(client, test_db, jobs):
    exported = client.get("/api/bulk/records/export?entity_type=workorder").text.lstrip("\ufeff").splitlines()
    assert exported[0].startswith("id,record_number,status,")
    assert any(f"{jobs['WO-1001']['id']},WO-1001," in line for line in exported)
    assert client.get("/api/bulk/records/template?entity_type=workorder").text.lstrip("\ufeff").startswith("id,record_number,status,")

    rows = (
        "id,record_number,title,priority\n"
        ",wo1001,Renamed by its short ID,High\n"
        f"{jobs['WO-1002']['id']},WO-7777,Renamed by its long ID,High\n"
        ",WO-9999,Not there,High\n"
        ",PTW-1001,Another type,High\n"
        ",,Brand new,High\n"
    )
    result = client.post(
        "/api/bulk/records/import?entity_type=workorder", files={"file": ("workorders.csv", rows, "text/csv")},
    ).json()

    assert (result["updated"], result["created"], result["skipped"]) == (2, 1, 2)
    assert ["WO-9999" in result["errors"][0], "PTW-1001" in result["errors"][1]] == [True, True]
    test_db.expire_all()
    titles = {row.record_number: row.custom_fields["title"] for row in test_db.query(DynamicEntity).filter(DynamicEntity.record_seq.isnot(None))}
    assert titles == {
        "WO-1001": "Renamed by its short ID", "WO-1002": "Renamed by its long ID", "WO-1003": "Brand new", "PTW-1001": "Hot work",
    }
    assert "record_number" not in test_db.get(DynamicEntity, jobs["WO-1001"]["id"]).custom_fields


def test_a_company_field_named_record_number_keeps_its_own_column(client, test_db):
    fields = [{"field_name": "title", "field_type": "text"}, {"field_name": "record_number", "field_type": "text"}]
    _new_type(client, "ticket", "Ticket", fields=fields)
    draft = client.post("/api/workflows/draft", json={
        "entity_type": "ticket", "version_label": "v1",
        "definition": {"states": ["OPEN", "DONE"], "entry_state": "OPEN", "transitions": [{"from": "OPEN", "to": "DONE", "event": "CLOSE"}]},
    }).json()
    client.post(f"/api/workflows/{draft['id']}/publish")
    rows = "id,record_number,status,title\n,OLD-77,,Imported\n"

    result = client.post("/api/bulk/records/import?entity_type=ticket", files={"file": ("t.csv", rows, "text/csv")}).json()

    assert (result["created"], result["skipped"]) == (1, 0)
    ticket = client.get("/api/ticket").json()["items"][0]
    assert (ticket["record_number"], ticket["custom_fields"]["record_number"]) == ("TIC-1001", "OLD-77")
    header, line = client.get("/api/bulk/records/export?entity_type=ticket").text.lstrip("\ufeff").splitlines()
    assert header.split(",").count("record_number") == 1
    assert "OLD-77" in line and "TIC-1001" not in line


def test_ai_tools_accept_the_short_id(test_db, jobs, monkeypatch):
    from backend.mcp_server.tools import records

    monkeypatch.setattr("backend.mcp_server.context.SessionLocal", lambda: test_db)
    long_id = jobs["WO-1001"]["id"]

    assert records.records_get("workorder", "wo-1001")["entity"]["id"] == long_id
    assert records.records_get("workorder", long_id)["entity"]["record_number"] == "WO-1001"
    assert records.records_get("workorder", "PTW-1001")["success"] is False
    assert [row["record_number"] for row in records.records_list("workorder", search="wo-1002")["items"]] == ["WO-1002"]
    options = records.records_get_valid_transitions("workorder", "WO-1001")
    assert options["entity_id"] == long_id
    event = options["valid_transitions"][0]["event_type"]
    assert records.records_simulate_transition("workorder", event, entity_id="WO-1001")["success"] is True
    assert records.records_update("workorder", "WO-1001", {"title": "Changed"})["id"] == long_id
    assert records.records_rebuild_cache("workorder", "WO-1001")["entity"]["id"] == long_id
    assert records.records_create("workorder", dict(WORK_ORDER))["record_number"] == "WO-1003"
    assert records.records_delete("workorder", "WO-1003")["success"] is True
    assert records.records_get("workorder", "WO-1003")["success"] is False
    assert records.records_get("workorder", "WO-1001")["success"] is True


def test_messages_name_the_short_id(client, test_db):
    _number(test_db, workorder="WO-", permit="PTW-")
    person = Person(person_id="RAVI", display_name="Ravi", primary_email="ravi@example.com", supervisor_id="MEENA")
    test_db.add_all([person, Person(person_id="MEENA", display_name="Meena", primary_email="meena@example.com")])
    test_db.add(WorkflowRole(id="CHECKER", name="Checker", role_type="PERSON", person_id="RAVI"))
    test_db.add(WorkflowDefinition(
        id="wo_messages", entity_type="workorder", version_label="wo_messages", status="published",
        created_at=datetime.now(timezone.utc), published_at=datetime.now(timezone.utc),
        definition={
            "states": ["Check", "Safety", "Work"],
            "nodes": [
                {"name": "Check", "kind": "task", "role_id": "CHECKER"},
                {"name": "Safety", "kind": "subprocess", "subprocess_id": "sub", "subprocess_entity_type": "permit",
                 "autocreate_child": True, "resume_event": "RESOLVED", "on_child_terminal_states": ["CLOSED"]},
                {"name": "Work", "kind": "state"},
            ],
            "transitions": [
                {"from": "Check", "event": "SUBMIT", "to": "Safety", "on_after": [
                    {"type": "send_in_app_notification", "params": {"recipient": "RAVI"}},
                ]},
                {"from": "Safety", "event": "RESOLVED", "to": "Work"},
            ],
        },
    ))
    test_db.commit()
    job = create_entity(test_db, "workorder", "alice", workflow_version="wo_messages", custom_fields=WORK_ORDER)["entity"]
    propose_transition(test_db, "workorder", job["id"], "SUBMIT", "RAVI")
    task = TaskAssignment(entity_type="workorder", entity_id=job["id"], state_name="Check", assigned_person_id="RAVI", status="ASSIGNED")
    test_db.add(task)
    test_db.commit()
    escalate_single_task(test_db, task.id)
    test_db.commit()

    messages = " | ".join(_messages(test_db))
    assert "assigned to task 'Check' on WORKORDER 'WO-1001'" in messages
    assert "Transition triggered on workorder WO-1001" in messages
    assert "PERMIT (PTW-1001) was initiated" in messages
    assert "on WORKORDER 'WO-1001' has been escalated to you from Ravi" in messages
    assert "Your task 'Check' on WORKORDER 'WO-1001' was escalated" in messages
    assert job["id"] not in messages
    child = test_db.query(DynamicEntity).filter_by(record_number="PTW-1001").one()
    linked = client.get(f"/api/workorder/{job['id']}/subprocess").json()
    assert linked["child_subprocess"]["child_record_number"] == "PTW-1001"
    assert client.get(f"/api/permit/{child.id}/subprocess").json()["parent_workflow"]["parent_record_number"] == "WO-1001"


def test_the_escalation_log_and_person_page_name_the_short_id(client, test_db, jobs):
    test_db.add(EscalationLog(escalation_id="LATE", entity_type="workorder", entity_id=jobs["WO-1001"]["id"], action_type="X"))
    test_db.add(EscalationLog(escalation_id="LATE", entity_type="*", entity_id=None, action_type="X"))
    test_db.add(Person(person_id="ARJUN", display_name="Arjun", primary_email="arjun@example.com"))
    test_db.commit()
    client.patch(f"/api/workorder/{jobs['WO-1002']['id']}", json={"custom_fields": {"assigned_to": "ARJUN"}})

    for path in ("/api/escalations/logs", "/api/escalations/LATE/logs"):
        assert {log["record_number"] for log in client.get(path).json() if log["escalation_id"] == "LATE"} == {"WO-1001", None}
    assert [row["record_number"] for row in client.get("/api/persons/ARJUN/related").json()["workorders"]] == ["WO-1002"]
