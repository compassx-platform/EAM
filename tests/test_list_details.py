"""Lists with extra columns, and the record fields a form fills from the chosen row."""

import importlib

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import ensure_schema_compatibility
from backend.models.lists import ListDefinition
from backend.routers.lists import (
    ListDraftRequest,
    get_list,
    list_versions,
    publish_list,
    resolve_lists,
    save_draft,
)

WIDTH = {"key": "width", "label": "Width", "type": "number"}
WEIGHT = {"key": "weight", "label": "Weight", "type": "number"}
NOTE = {"key": "note", "label": "Note", "type": "text"}
ROWS = {"Small": {"width": 10, "weight": 2}, "Large": {"width": 40, "weight": 20, "note": "Two people"}}
OPTIONS = ("Small", "Large", "Custom")


def save(db, details=None, items=OPTIONS, kind="options", key="size"):
    return save_draft(ListDraftRequest(list_key=key, kind=kind, items=list(items), details=details), db)


def publish(db, details, items=OPTIONS, key="size"):
    save(db, details, items, key=key)
    return publish_list(key, db)["list"]


def sizes(**weights):
    """The columns and values of the size list, with other weights for the named options."""
    rows = {option: dict(row) for option, row in ROWS.items()}
    for option, weight in weights.items():
        rows[option]["weight"] = weight
    return {"columns": [WIDTH, WEIGHT, NOTE], "rows": rows}


def refused(call, *args, **kwargs) -> str:
    with pytest.raises(HTTPException) as exc:
        call(*args, **kwargs)
    assert exc.value.status_code == 400
    return exc.value.detail


# --- the list itself -----------------------------------------------------------------


def test_a_plain_list_is_unchanged(test_db):
    saved = save(test_db, items=("Low", "High"), key="level")
    assert saved["items"] == ["Low", "High"]
    assert saved["details"] is None
    assert publish_list("level", test_db)["list"]["details"] is None
    resolved = resolve_lists("level", test_db)["resolved"]["level"]
    assert resolved["items"] == ["Low", "High"]
    assert resolved["details"] is None


def test_columns_are_saved_published_and_resolved(test_db):
    saved = save(test_db, sizes())
    assert saved["items"] == list(OPTIONS)
    assert saved["details"] == {"columns": [WIDTH, WEIGHT, NOTE], "rows": ROWS}

    published = publish_list("size", test_db)["list"]
    assert published["details"] == saved["details"]
    resolved = resolve_lists("size", test_db)["resolved"]["size"]
    assert resolved["items"] == list(OPTIONS)
    assert resolved["details"]["rows"]["Large"]["weight"] == 20


def test_changing_only_a_value_makes_a_new_version(test_db):
    assert publish(test_db, sizes())["version_label"] == "v1"
    assert publish(test_db, sizes(Small=3))["version_label"] == "v2"
    versions = list_versions("size", test_db)
    assert [v["details"]["rows"]["Small"]["weight"] for v in versions] == [3, 2]

    # The same values again do not make a third version.
    assert publish(test_db, sizes(Small=3))["version_label"] == "v2"
    assert len(list_versions("size", test_db)) == 2


def test_saving_without_details_keeps_the_columns(test_db):
    publish(test_db, sizes())
    saved = save(test_db, None, items=("Large", "Huge"))
    assert saved["details"] == {"columns": [WIDTH, WEIGHT, NOTE], "rows": {"Large": ROWS["Large"]}}


def test_empty_columns_remove_the_details(test_db):
    publish(test_db, sizes())
    assert save(test_db, {"columns": [], "rows": {}})["details"] is None


def test_columns_or_rows_alone_keep_the_other(test_db):
    save(test_db, sizes())
    only_weight = save(test_db, {"columns": [WEIGHT]})["details"]
    assert only_weight == {"columns": [WEIGHT], "rows": {"Small": {"weight": 2}, "Large": {"weight": 20}}}
    only_rows = save(test_db, {"rows": {"Small": {"Weight": 1}}})["details"]
    assert only_rows == {"columns": [WEIGHT], "rows": {"Small": {"weight": 1}}}


def test_a_column_keeps_its_key(test_db):
    first = save(test_db, {"columns": ["Weight (kg)", "Weight kg", "???"], "rows": {"Small": {"weight (KG)": "2"}}})
    assert [c["key"] for c in first["details"]["columns"]] == ["weight_kg", "weight_kg_2", "column"]
    assert first["details"]["rows"] == {"Small": {"weight_kg": "2"}}

    renamed = save(test_db, {"columns": [{"key": "weight_kg", "label": "Weight", "type": "number"}]})
    assert renamed["details"] == {"columns": [{**WEIGHT, "key": "weight_kg"}], "rows": {"Small": {"weight_kg": 2}}}

    # An agent that only knows the name still gets the same key and type.
    again = save(test_db, {"columns": [{"label": "weight"}]})
    assert again["details"]["columns"] == [{"key": "weight_kg", "label": "weight", "type": "number"}]


def test_names_in_any_language_work(test_db):
    details = {"columns": [{"label": "Gewicht für Träger", "type": "number"}, "重量"], "rows": {"小": {"重量": "轻"}}}
    saved = publish(test_db, details, items=("小", "Größe L"))
    assert [c["key"] for c in saved["details"]["columns"]] == ["gewicht_für_träger", "重量"]
    assert saved["details"]["rows"] == {"小": {"重量": "轻"}}


@pytest.mark.parametrize("given, stored", [("12", 12), (" 7.5 ", 7.5), (12.0, 12), ("-3", -3), (".5", 0.5), (0, 0)])
def test_numbers_are_stored_as_numbers(test_db, given, stored):
    rows = save(test_db, {"columns": [WEIGHT], "rows": {"Small": {"weight": given}}})["details"]["rows"]
    assert rows == {"Small": {"weight": stored}}
    assert type(rows["Small"]["weight"]) is type(stored)


@pytest.mark.parametrize("blank", ["", "  ", None])
def test_blank_values_are_left_out(test_db, blank):
    assert save(test_db, {"columns": [WEIGHT], "rows": {"Small": {"weight": blank}}})["details"]["rows"] == {}


@pytest.mark.parametrize("value", ["12 kg", "1,000", "nan", "1e5", True, 1e-07, "0.0000001", [12]])
def test_a_number_column_refuses_other_values(test_db, value):
    message = refused(save, test_db, {"columns": [WEIGHT], "rows": {"Small": {"weight": value}}})
    assert message.startswith("Weight of 'Small' must be a plain number")


@pytest.mark.parametrize("details, expected", [
    ({"columns": [{"label": " "}]}, "Give every column a name."),
    ({"columns": [WEIGHT, {"label": "weight"}]}, "Two columns are named 'weight'."),
    ({"columns": [WEIGHT, {**WIDTH, "key": "weight"}]}, "Two columns have the same key."),
    ({"columns": [{"label": "Start", "type": "date"}]}, "must hold text or numbers"),
    ({"columns": [WEIGHT], "rows": {"Tiny": {"weight": 1}}}, "'Tiny' has values, but it is not an option"),
    ({"columns": [WEIGHT], "rows": {"Small": {"height": 1}}}, "the list has no such column"),
    ({"columns": [NOTE], "rows": {"Small": {"note": {"a": 1}}}}, "must be text"),
    ({"columns": [], "rows": {"Small": {"weight": 1}}}, "Add a column before giving values"),
])
def test_details_that_cannot_work_are_refused(test_db, details, expected):
    assert expected in refused(save, test_db, details)
    assert test_db.query(ListDefinition).filter(ListDefinition.list_key == "size").count() == 0


def test_a_checklist_has_no_extra_columns(test_db):
    save(test_db, sizes())
    assert save(test_db, None, items=("Close the lid",), kind="checklist")["details"] is None
    assert "Only an options list" in refused(save, test_db, sizes(), kind="checklist")


# --- a database from before lists had columns ----------------------------------------


@pytest.fixture
def older_database():
    """A database whose option_list table has no details column yet, with one published list."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE option_list (id VARCHAR(36) PRIMARY KEY, list_key VARCHAR(100) NOT NULL, "
            "kind VARCHAR(20) NOT NULL, description VARCHAR(255), version_label VARCHAR(100) NOT NULL, "
            "status VARCHAR(20) NOT NULL, items JSON NOT NULL, created_at DATETIME NOT NULL, published_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO option_list VALUES ('1', 'level', 'options', NULL, 'v1', 'published', "
            "'[\"Low\", \"High\"]', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"
        ))
    yield engine
    engine.dispose()


def test_startup_adds_the_column_and_keeps_old_lists(older_database):
    db = sessionmaker(autocommit=False, autoflush=False, bind=older_database)()
    ensure_schema_compatibility(db)
    ensure_schema_compatibility(db)
    assert get_list("level", db)["items"] == ["Low", "High"]
    assert get_list("level", db)["details"] is None
    later = publish(db, {"columns": [WEIGHT], "rows": {"Low": {"weight": 1}}}, ("Low", "High"), "level")
    assert later["version_label"] == "v2"
    db.close()


def test_the_migration_adds_the_column_once_and_can_go_back(older_database):
    step = importlib.import_module("backend.alembic.versions.0011_list_details")
    assert len(step.revision) <= 32

    def columns():
        return [column["name"] for column in inspect(older_database).get_columns("option_list")]

    before = columns()
    for run, expected in (
        (step.upgrade, before + ["details"]),
        (step.upgrade, before + ["details"]),
        (step.downgrade, before),
        (step.downgrade, before),
    ):
        with older_database.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            run()
        assert columns() == expected
    with older_database.connect() as conn:
        assert conn.execute(text("SELECT items FROM option_list")).scalar() == '["Low", "High"]'


# --- forms that fill fields ----------------------------------------------------------

FIELDS = [
    {"field_name": "size", "field_type": "select", "label": "Size", "option_list_key": "size"},
    {"field_name": "spare_size", "field_type": "select", "label": "Spare size", "option_list_key": "size"},
    {"field_name": "other_sizes", "field_type": "checkbox_group", "label": "Other sizes", "option_list_key": "size"},
    {"field_name": "level", "field_type": "select", "label": "Level", "select_options": ["Low", "High"]},
    {"field_name": "parcel_weight", "field_type": "number", "label": "Parcel weight"},
    {"field_name": "parcel_note", "field_type": "text", "label": "Parcel note"},
    {"field_name": "sent_on", "field_type": "date", "label": "Sent on"},
]
FILLS = {"weight": "parcel_weight", "note": "parcel_note"}


def item(name, widget, y, **extra):
    return {"i": f"field:{name}", "x": 0, "y": y, "w": 6, "h": 1, "fieldName": name, "fieldType": widget, **extra}


def layout(fills=None, **extra):
    """The fields of a parcel, where the size fills the given ones."""
    return [
        item("size", "dropdown", 0, optionsList="size", fillFields=fills or {}, **extra),
        item("parcel_weight", "number", 1),
        item("parcel_note", "text", 2),
    ]


def post_form(client, items):
    return client.post("/api/forms", json={"entity_type": "parcel", "layout": items})


@pytest.fixture
def parcels(client, test_db):
    """A 'parcel' record type whose size fills the weight and the note."""
    publish(test_db, sizes())
    fields = [{"required": False, **field} for field in FIELDS]
    made = client.post("/api/entity-types", json={"name": "parcel", "display_name": "Parcel", "fields": fields})
    assert made.status_code == 200, made.text
    condition = client.post("/api/conditions", json={
        "id": "cond_heavy", "entity_type": "parcel", "label": "Heavy parcel",
        "definition": {"logic": "AND", "rules": [
            {"type": "attribute", "field": "parcel_weight", "operator": "ge", "value": 10},
        ]},
    })
    assert condition.status_code == 200, condition.text
    draft = client.post("/api/workflows/draft", json={
        "entity_type": "parcel", "version_label": "v1",
        "definition": {
            "states": ["NEW", "HEAVY", "REPACKED"], "entry_state": "NEW",
            "transitions": [
                {"from": "NEW", "to": "HEAVY", "event": "APPROVE", "conditions": ["cond_heavy"]},
                {"from": "NEW", "to": "REPACKED", "event": "REPACK", "on_after": [
                    {"type": "set_value", "params": {"fields": {"size": "Small"}}},
                ]},
            ],
        },
    })
    assert draft.status_code == 200, draft.text
    assert client.post(f"/api/workflows/{draft.json()['id']}/publish").status_code == 200
    saved = post_form(client, layout(FILLS))
    assert saved.status_code == 200, saved.text
    return client


def create(client, **fields):
    made = client.post("/api/parcel/create", json={"custom_fields": fields})
    assert made.status_code == 200, made.text
    return made.json()["entity_id"]


def read(client, record_id):
    return client.get(f"/api/parcel/{record_id}").json()["entity"]["custom_fields"]


def update(client, record_id, **fields):
    changed = client.put(f"/api/parcel/{record_id}", json={"custom_fields": fields})
    assert changed.status_code == 200, changed.text
    return read(client, record_id)


def test_the_form_keeps_what_a_field_fills(parcels):
    saved = {it["fieldName"]: it for it in parcels.get("/api/forms/parcel").json()["layout"]}
    assert saved["size"]["fillFields"] == FILLS
    assert saved["size"]["fill_fields"] == FILLS
    # Other items look as they did before lists had columns.
    assert "fillFields" not in saved["parcel_weight"]
    assert "fill_fields" not in saved["parcel_weight"]

    by_name = post_form(parcels, layout({"Weight": "parcel_weight"}))
    assert by_name.json()["layout"][0]["fillFields"] == {"weight": "parcel_weight"}
    cleared = post_form(parcels, layout({"weight": ""}))
    assert "fillFields" not in cleared.json()["layout"][0]


@pytest.mark.parametrize("items, expected", [
    (layout({"height": "parcel_weight"}), "has no column 'height'"),
    (layout({"weight": "nope"}), "that field does not exist"),
    (layout({"weight": "sent_on"}), "Column 'Weight' cannot fill 'sent_on'"),
    (layout({"note": "parcel_weight"}), "Column 'Note' cannot fill 'parcel_weight'"),
    (layout({"weight": "parcel_note", "note": "parcel_note"}), "filled more than once"),
    (layout(FILLS) + [item("spare_size", "dropdown", 3, optionsList="size", fillFields={"weight": "parcel_weight"})],
     "filled more than once"),
    ([item("other_sizes", "checkbox_group", 0, optionsList="size", fillFields=FILLS)], "does not hold one single choice"),
    ([item("level", "dropdown", 0, options=["Low", "High"], fillFields=FILLS)], "its list has no extra columns"),
])
def test_a_form_refuses_a_fill_that_cannot_work(parcels, items, expected):
    answer = post_form(parcels, items)
    assert answer.status_code == 400
    assert expected in answer.json()["detail"]


def test_a_used_column_cannot_be_removed_by_publishing(parcels, test_db):
    before = resolve_lists("size", test_db)["resolved"]["size"]
    save(test_db, {"columns": []})
    assert refused(publish_list, "size", test_db) == (
        "The 'parcel' form fills 'Parcel weight' from the column 'Weight'. "
        "The 'parcel' form fills 'Parcel note' from the column 'Note'. "
        "Keep the column as it is in the published list, or stop filling from it first."
    )
    without_weight = {"columns": [WIDTH, NOTE], "rows": {}}
    weight_as_text = {"columns": [WIDTH, {**WEIGHT, "type": "text"}, NOTE], "rows": {}}
    for details in (without_weight, weight_as_text):
        save(test_db, details)
        message = refused(publish_list, "size", test_db)
        assert message.startswith("The 'parcel' form fills 'Parcel weight' from the column 'Weight'.")
    assert resolve_lists("size", test_db)["resolved"]["size"] == before

    # A new name, or a column that no form uses, is fine.
    renamed = {"columns": [{**WEIGHT, "label": "Mass"}, NOTE], "rows": {"Small": {"weight": 2}}}
    assert publish(test_db, renamed)["version_label"] == "v2"

    assert post_form(parcels, layout()).status_code == 200
    assert publish(test_db, {"columns": []})["version_label"] == "v3"


def test_a_filled_field_cannot_be_deleted_by_mistake(parcels):
    assert post_form(parcels, layout(FILLS)[:2]).status_code == 200
    answer = parcels.delete("/api/fields/parcel/parcel_note")
    assert answer.status_code == 400
    assert answer.json()["detail"].endswith("Form layout item 'size' fills it from a list")
    assert post_form(parcels, layout({"weight": "parcel_weight"})[:2]).status_code == 200
    assert parcels.delete("/api/fields/parcel/parcel_note").status_code == 200


# --- records -------------------------------------------------------------------------


def test_creating_a_record_fills_the_fields(parcels):
    saved = read(parcels, create(parcels, size="Large"))
    assert saved == {"size": "Large", "parcel_weight": 20, "parcel_note": "Two people"}
    # A row without a value, and a value that was sent, are both respected.
    assert read(parcels, create(parcels, size="Custom")) == {"size": "Custom"}
    assert read(parcels, create(parcels, size="Large", parcel_weight=9))["parcel_weight"] == 9
    assert read(parcels, create(parcels, parcel_weight=5)) == {"parcel_weight": 5}


def test_a_required_field_can_be_filled_by_the_list(parcels):
    items = layout(FILLS)
    items[1]["required"] = True
    assert post_form(parcels, items).status_code == 200
    assert read(parcels, create(parcels, size="Small"))["parcel_weight"] == 2
    missing = parcels.post("/api/parcel/create", json={"custom_fields": {"size": "Custom"}})
    assert missing.status_code == 400
    assert "required" in missing.json()["detail"]["message"]


def test_changing_the_choice_changes_the_filled_fields(parcels):
    record = create(parcels, size="Large")
    assert update(parcels, record, size="Small")["parcel_weight"] == 2
    assert read(parcels, record)["parcel_note"] is None
    # A form that was open sends its other fields again, unchanged.
    assert update(parcels, record, size="Large", parcel_weight=2)["parcel_weight"] == 20
    assert update(parcels, record, size="Large", parcel_weight="9")["parcel_weight"] == 9
    assert update(parcels, record, size="Custom")["parcel_weight"] is None
    assert update(parcels, record, size="Large")["parcel_weight"] == 20
    assert update(parcels, record, size="Custom", parcel_weight=20)["parcel_weight"] == 20
    cleared = update(parcels, record, size=None)
    assert cleared["size"] is None and cleared["parcel_weight"] is None


def test_publishing_again_leaves_records_alone(parcels, test_db):
    old = create(parcels, size="Large")
    empty = create(parcels, size="Custom")
    rows = {**sizes(Large=21)["rows"], "Custom": {"weight": 1}}
    publish(test_db, {"columns": [WIDTH, WEIGHT, NOTE], "rows": rows})

    assert update(parcels, old, parcel_note="checked")["parcel_weight"] == 20
    assert update(parcels, old, size="Large", parcel_weight=20)["parcel_weight"] == 20
    # A field that is still empty is filled on the next save.
    assert update(parcels, empty, parcel_note="checked")["parcel_weight"] == 1
    assert read(parcels, create(parcels, size="Large"))["parcel_weight"] == 21


def test_a_workflow_step_fills_checks_and_keeps_history(parcels, test_db):
    from backend.services.projector import rebuild_entity_from_events

    def move(record, event, **delta):
        return parcels.post("/api/parcel/transition", json={
            "entity_id": record, "event_type": event, "custom_fields_delta": delta,
        })

    light = create(parcels, size="Small")
    dry_run = {"entity_id": light, "event_type": "APPROVE"}
    as_it_is = parcels.post("/api/parcel/simulate", json=dry_run).json()
    assert as_it_is["accepted"] is False and "'parcel_weight' (2.0) ge value (10.0)" in as_it_is["reason"]
    as_large = parcels.post("/api/parcel/simulate", json={**dry_run, "custom_fields_override": {"size": "Large"}})
    assert as_large.json()["accepted"] is True
    assert read(parcels, light)["parcel_weight"] == 2

    assert move(light, "APPROVE").status_code == 422
    assert move(light, "APPROVE", size="Large").status_code == 200
    assert read(parcels, light)["parcel_weight"] == 20
    events = parcels.get(f"/api/parcel/{light}").json()["events"]
    logged = [e["payload"]["custom_fields_delta"] for e in events if "custom_fields_delta" in (e["payload"] or {})]
    assert logged == [{"size": "Large", "parcel_weight": 20, "parcel_note": "Two people"}]
    assert rebuild_entity_from_events(test_db, "parcel", light)["custom_fields"]["parcel_weight"] == 20

    repacked = create(parcels, size="Large")
    assert move(repacked, "REPACK").status_code == 200
    assert read(parcels, repacked)["parcel_weight"] == 2


def test_csv_import_fills_new_and_changed_rows(parcels):
    def load(text_body):
        answer = parcels.post(
            "/api/bulk/records/import?entity_type=parcel",
            files={"file": ("parcels.csv", text_body, "text/csv")},
        )
        assert answer.status_code == 200, answer.text
        assert answer.json()["errors"] == []

    load("size,parcel_weight\nLarge,\nLarge,9\n")
    exported = parcels.get("/api/bulk/records/export?entity_type=parcel").text
    assert ",20," in exported and ",9," in exported

    record = create(parcels, size="Large")
    # The exported weight is still on the row when only the size was edited.
    load(f"id,size,parcel_weight\n{record},Small,20\n")
    assert read(parcels, record)["parcel_weight"] == 2
    load(f"id,size,parcel_weight\n{record},Large,8\n")
    assert read(parcels, record)["parcel_weight"] == 8


def test_a_field_whose_type_changed_is_no_longer_filled(parcels):
    changed = parcels.post("/api/fields", json={
        "entity_type": "parcel", "field_name": "parcel_weight", "field_type": "date", "label": "Parcel weight",
    })
    assert changed.status_code == 200
    assert read(parcels, create(parcels, size="Large")) == {"size": "Large", "parcel_note": "Two people"}


def test_an_escalation_that_sets_the_choice_fills_the_fields(parcels, test_db):
    from datetime import datetime, timedelta, timezone

    from backend.models.escalation import EscalationDefinition
    from backend.services.escalation_engine import execute_single_escalation

    sent = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
    record = create(parcels, size="Large", sent_on=sent)
    escalation = EscalationDefinition(
        id="ESC_PARCEL", name="Repack", entity_type="parcel", status="ACTIVE",
        points=[{
            "reference_date_field": "sent_on", "elapsed_hours": 1,
            "actions": [{"action_type": "UPDATE_FIELD", "field_name": "size", "field_value": "Small"}],
        }],
    )
    test_db.add(escalation)
    test_db.commit()
    execute_single_escalation(test_db, escalation)
    test_db.commit()
    assert read(parcels, record)["size"] == "Small"
    assert read(parcels, record)["parcel_weight"] == 2


def test_a_subprocess_record_gets_the_list_value_instead_of_a_placeholder(parcels, test_db):
    from backend.models.field_registry import EntityField
    from backend.services.subprocess_service import handle_subprocess_state_entry

    for name in ("size", "parcel_weight"):
        field = test_db.query(EntityField).filter_by(entity_type="parcel", field_name=name).one()
        field.required = True
    test_db.commit()
    definition = {"nodes": [{
        "name": "Ship", "kind": "subprocess", "subprocess_id": "make_parcel",
        "subprocess_entity_type": "parcel", "autocreate_child": True,
    }]}
    parent = parcels.post("/api/workorder/create", json={"custom_fields": {"title": "Parent", "priority": "High"}}).json()
    made = handle_subprocess_state_entry(
        db=test_db, entity_type="workorder", entity_id=parent["entity_id"], state_name="Ship",
        definition=definition, custom_fields={"title": "Parent", "size": "Large"}, workflow_version="v1",
    )
    child = read(parcels, made["child_id"])
    assert child["size"] == "Large"
    assert child["parcel_weight"] == 20


# --- agent tools ---------------------------------------------------------------------


@pytest.fixture
def agent(parcels, test_db, monkeypatch):
    monkeypatch.setattr("backend.mcp_server.context.SessionLocal", lambda: test_db)
    return parcels


def test_an_agent_can_save_a_list_with_columns(agent):
    from backend.mcp_server.tools.master_data import lists_get, lists_publish, lists_save

    saved = lists_save(
        "boxes", ["Flat", "Tall"],
        columns=[{"label": "Height", "type": "number"}], rows={"Flat": {"Height": 8}, "Tall": {"Height": "75.5"}},
    )
    assert saved["success"] is True, saved
    assert saved["details"]["rows"] == {"Flat": {"height": 8}, "Tall": {"height": 75.5}}
    assert lists_publish("boxes")["success"] is True

    # Adding an option does not lose the columns.
    assert lists_save("boxes", ["Flat", "Tall", "Round"])["success"] is True
    kept = lists_get("boxes")
    assert kept["items"] == ["Flat", "Tall", "Round"]
    assert kept["details"]["rows"] == {"Flat": {"height": 8}, "Tall": {"height": 75.5}}
    assert lists_save("boxes", ["Flat"], rows={"Flat": {"Height": "low"}})["success"] is False
    assert lists_save("boxes", ["Flat"], columns=[])["details"] is None


def test_an_agent_form_save_keeps_what_a_field_fills(agent):
    from backend.mcp_server.tools.forms import forms_save, forms_tab_create

    def fills(answer):
        assert answer["success"] is True, answer
        found = [it for it in answer["form"]["layout"] if it["fieldName"] == "size"]
        return found[0].get("fillFields")

    plain = [{**it, "i": f"again:{n}"} for n, it in enumerate(layout())]
    for it in plain:
        it.pop("fillFields", None)
    assert fills(forms_save("parcel", plain)) == FILLS
    assert forms_tab_create("parcel", "Measures", field_names=["parcel_weight"])["success"] is True
    assert fills(forms_save("parcel", plain)) == FILLS

    wrong = forms_save("parcel", layout({"Weight": "sent_on"}))
    assert wrong["success"] is False and "cannot fill 'sent_on'" in wrong["error"]
    wrong = forms_save("parcel", layout([{"column": "Weight", "field": "parcel_weight"}]))
    assert wrong["success"] is False and "pairs of a column and the field" in wrong["error"]
    assert fills(forms_save("parcel", layout({"Weight": "parcel_weight"}))) == {"weight": "parcel_weight"}

    # A list without these columns, or an empty value, ends the filling.
    other = [dict(plain[0], optionsList="wo_priority"), *plain[1:]]
    assert fills(forms_save("parcel", other)) is None
    assert fills(forms_save("parcel", layout(FILLS))) == FILLS
    assert fills(forms_save("parcel", layout({}))) is None


def test_an_agent_can_update_records_and_delete_a_filled_field(agent):
    from backend.mcp_server.tools.entity import entity_field_delete
    from backend.mcp_server.tools.records import records_create, records_update

    made = records_create("parcel", custom_fields={"size": "Large"})
    assert made["success"] is True, made
    changed = records_update("parcel", made["id"], {"size": "Small"})
    assert changed["record"]["custom_fields"]["parcel_weight"] == 2

    assert entity_field_delete("parcel", "parcel_note")["success"] is True
    left = agent.get("/api/forms/parcel").json()["layout"]
    assert [it["fieldName"] for it in left] == ["size", "parcel_weight"]
    assert left[0]["fillFields"] == left[0]["fill_fields"] == {"weight": "parcel_weight"}
    assert post_form(agent, left).status_code == 200
