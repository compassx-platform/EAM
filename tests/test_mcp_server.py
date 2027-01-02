"""
Automated test suite for CompassX EAM MCP Server.

Validates:
1. FastMCP server configuration, tool registration (61 tools across all 6 modules),
   prompts, and system resources.
2. Context management and acting on behalf of users with automatic RBAC role resolution.
3. Records module: create, transition, simulate, get, list, valid transitions, replay rebuild.
4. Workflow module: list, active, draft, validate, publish, deprecate, history.
5. Forms module: list, get, save, history, delete.
6. Entity module: entity types CRUD, custom fields registry, delete blockers.
7. Condition module: types catalog, create/update AST, evaluation, used_by impact analysis.
8. People module: directory CRUD, activation/inactivation, related records, availability,
   groups and member sequence assignments.
"""

import base64

import pytest
from backend.mcp_server.server import mcp, create_mcp_server
from backend.mcp_server.context import set_current_actor, get_current_actor
from backend.mcp_server.tools.records import (
    records_list,
    records_get,
    records_create,
    records_transition,
    records_get_valid_transitions,
    records_simulate_transition,
    records_rebuild_cache,
)
from backend.mcp_server.tools.workflow import (
    workflow_list,
    workflow_get,
    workflow_get_active,
    workflow_get_history,
    workflow_save_draft,
    workflow_validate,
    workflow_publish,
    workflow_deprecate,
)
from backend.mcp_server.tools.forms import (
    forms_list,
    forms_get,
    forms_save,
    forms_tab_create,
    forms_get_history,
)
from backend.mcp_server.tools.entity import (
    entity_type_list,
    entity_type_get,
    entity_type_create,
    entity_type_update,
    entity_fields_list,
    entity_field_create,
    entity_field_update,
    entity_field_delete,
    entity_type_delete,
)
from backend.mcp_server.tools.condition import (
    condition_types_list,
    condition_list,
    condition_get,
    condition_save,
    condition_evaluate,
    condition_used_by,
    condition_versions_list,
)
from backend.mcp_server.tools.people import (
    people_list,
    people_get,
    people_create,
    people_update,
    people_activate,
    people_inactivate,
    people_get_related,
    people_availability_create,
    people_availability_list,
    people_audit_list,
    people_groups_list,
    people_group_get,
    people_group_create,
    people_group_member_add,
    people_group_member_update,
    people_group_member_remove,
    people_group_delete,
)
from backend.mcp_server.tools.context import (
    user_set_active_actor,
    user_get_active_actor,
    user_list_available_actors,
    user_list_roles,
)
from backend.mcp_server.tools.asset_hierarchy import (
    location_list,
    location_get,
    location_create,
    location_update,
    location_delete,
    asset_list,
    asset_get,
    asset_create,
    asset_update,
    asset_delete,
    asset_hierarchy_drilldown,
    hierarchy_drilldown,
)


@pytest.fixture(autouse=True)
def setup_mcp_db(test_db, monkeypatch):
    """Ensures MCP tools use the test database session during tests."""
    monkeypatch.setattr("backend.mcp_server.context.SessionLocal", lambda: test_db)
    monkeypatch.setattr("backend.database.SessionLocal", lambda: test_db)
    set_current_actor("admin@compassx.io")
    yield


def test_mcp_server_registration():
    """Verify all tools across modules including asset hierarchy are properly registered."""
    tools = mcp._tool_manager.list_tools()
    assert len(tools) >= 84
    tool_names = {t.name for t in tools}

    # Core module coverage
    assert "records_create" in tool_names
    assert "records_transition" in tool_names
    assert "records_get" in tool_names
    assert "records_list" in tool_names
    assert "workflow_save_draft" in tool_names
    assert "workflow_publish" in tool_names
    assert "workflow_get_active" in tool_names
    assert "forms_get" in tool_names
    assert "forms_save" in tool_names
    assert "entity_type_create" in tool_names
    assert "entity_field_create" in tool_names
    assert "condition_save" in tool_names
    assert "condition_evaluate" in tool_names
    assert "people_create" in tool_names
    assert "people_group_create" in tool_names
    assert "location_list" in tool_names
    assert "location_get" in tool_names
    assert "location_create" in tool_names
    assert "location_update" in tool_names
    assert "location_delete" in tool_names
    assert "asset_list" in tool_names
    assert "asset_get" in tool_names
    assert "asset_create" in tool_names
    assert "asset_update" in tool_names
    assert "asset_delete" in tool_names
    assert "asset_hierarchy_drilldown" in tool_names
    assert "hierarchy_drilldown" in tool_names
    assert "user_set_active_actor" in tool_names
    assert "user_get_active_actor" in tool_names
    assert "reports_list" in tool_names
    assert "reports_save" in tool_names
    assert "assets_bulk_create" in tool_names
    assert "assets_bulk_update" in tool_names
    assert "locations_bulk_create" in tool_names
    assert "locations_bulk_update" in tool_names
    assert "people_bulk_create" in tool_names
    assert "people_bulk_update" in tool_names
    assert "records_bulk_create" in tool_names
    for name in (
        "records_update", "records_delete", "reports_rename", "forms_delete", "forms_tab_create",
        "lists_save", "lists_delete", "roles_create", "roles_delete",
        "roles_people_list", "roles_people_add", "roles_people_remove", "roles_history", "people_without_role",
        "escalations_create", "escalations_delete", "hazards_create", "hazards_delete",
        "safety_plans_create", "safety_plans_delete", "company_sets_create", "companies_create",
        "organizations_create", "sites_create", "sites_delete",
        "classifications_create", "classifications_delete",
        "failure_nodes_create", "failure_codes_update", "failure_nodes_delete",
    ):
        assert name in tool_names


def test_mcp_context_acting_on_behalf_of_users():
    """Verify user context inspection, switching, and role resolution."""
    # 1. Inspect initial active actor
    curr = user_get_active_actor()
    assert curr["success"] is True
    assert curr["active_actor_id"] == "admin@compassx.io"

    # 2. List available actors
    actors = user_list_available_actors()
    assert actors["success"] is True
    assert actors["user_count"] > 0
    assert actors["person_count"] > 0

    # 3. List system roles
    roles = user_list_roles()
    assert roles["success"] is True
    assert any(r["name"] == "Admin" for r in roles["roles"])
    assert any(r["name"] == "Safety Officer" for r in roles["roles"])

    # 4. Switch active actor to a safety user
    switched = user_set_active_actor("alice.safety@compassx.io")
    assert switched["success"] is True
    assert switched["active_actor_id"] == "alice.safety@compassx.io"
    assert "Safety Officer" in switched["resolved_roles"]


def test_mcp_records_module():
    """Verify creating, querying, transitioning, simulating, and rebuilding records."""
    # 1. Create a work order record on behalf of a user
    created = records_create(
        entity_type="workorder",
        custom_fields={"title": "Fix cooling pump #4", "priority": "High", "estimated_cost": 4500},
        payload={"comment": "Urgent pump vibration issue"},
        on_behalf_of="bob.technician@compassx.io",
    )
    assert created["success"] is True
    wo_id = created["id"]
    assert wo_id is not None
    assert created["status"] in ("WAPPR", "DRAFT", "Draft", "CREATED")
    last_event_id = created["last_event_id"]

    # 2. Get record details and audit trail
    detail = records_get("workorder", wo_id)
    assert detail["success"] is True
    assert detail["entity"]["id"] == wo_id
    assert len(detail["events"]) >= 1
    assert detail["events"][0]["event_type"] == "CREATED"
    assert detail["events"][0]["actor_id"] == "bob.technician@compassx.io"

    # 3. Inspect valid transitions
    valid = records_get_valid_transitions("workorder", wo_id)
    assert valid["success"] is True
    assert valid["has_published_workflow"] is True
    assert len(valid["valid_transitions"]) > 0
    event_to_call = valid["valid_transitions"][0]["event_type"]

    # 4. Simulate the transition for technician (fails supervisor role check)
    sim_tech = records_simulate_transition(
        entity_type="workorder",
        event_type="SUP_AUTHORIZE",
        entity_id=wo_id,
        on_behalf_of="bob.technician@compassx.io",
    )
    assert sim_tech["success"] is True
    assert sim_tech["accepted"] is False
    assert sim_tech["simulation"]["accepted"] is False
    assert "cond_role_supervisor" in str(sim_tech["simulation"])

    # 5. Transition fails if technician attempts supervisor authorization
    tr_fail = records_transition(
        entity_type="workorder",
        entity_id=wo_id,
        event_type="SUP_AUTHORIZE",
        expected_last_event_id=last_event_id,
        on_behalf_of="bob.technician@compassx.io",
    )
    assert tr_fail["success"] is False
    assert tr_fail["error_code"] == "condition_failed"

    # 6. Execute transition on behalf of a Supervisor user (succeeds)
    tr_sup = records_transition(
        entity_type="workorder",
        entity_id=wo_id,
        event_type="SUP_AUTHORIZE",
        expected_last_event_id=last_event_id,
        on_behalf_of="bob.supervisor@compassx.io",
    )
    assert tr_sup["success"] is True
    assert tr_sup["acted_on_behalf_of"] == "bob.supervisor@compassx.io"
    assert "Supervisor" in tr_sup["actor_roles"]

    # 6. Rebuild cache row from events
    rebuilt = records_rebuild_cache("workorder", wo_id)
    assert rebuilt["success"] is True
    assert rebuilt["entity"]["id"] == wo_id

    # 7. List records with filtering
    rec_list = records_list("workorder", limit=10)
    assert rec_list["success"] is True
    assert rec_list["total"] >= 1


def test_mcp_workflow_module():
    """Verify workflow listing, active lookup, draft authoring, validation, and publishing."""
    # 1. Get active published workflow
    active = workflow_get_active("workorder")
    assert active["success"] is True
    assert active["workflow"]["status"] == "published"

    # 2. List workflows
    wfs = workflow_list(entity_type="workorder")
    assert wfs["success"] is True
    assert len(wfs["workflows"]) >= 1

    # 3. Save a draft workflow
    draft_def = {
        "entity_type": "workorder",
        "states": ["Draft", "Submitted", "Closed"],
        "transitions": [
            {"from": "Draft", "event": "SUBMIT", "to": "Submitted", "conditions": []},
            {"from": "Submitted", "event": "CLOSE", "to": "Closed", "conditions": []},
        ],
        "terminal_states": ["Closed"],
    }
    draft = workflow_save_draft(
        entity_type="workorder",
        definition=draft_def,
        version_label="v99_test",
        on_behalf_of="admin@compassx.io",
    )
    assert draft["success"] is True
    draft_id = draft["workflow"]["id"]

    # 4. Validate the draft workflow
    val = workflow_validate(draft_id)
    assert val["success"] is True
    assert val["valid"] is True

    # 5. Check history
    hist = workflow_get_history("workorder")
    assert hist["success"] is True
    assert any(w["id"] == draft_id for w in hist["history"])


def test_mcp_forms_module():
    """Verify form layout inspection, saving, history, and versioning."""
    # 1. Get form layout
    form = forms_get("workorder")
    assert form["success"] is True
    assert "fields" in form["form"]

    # 2. Save form layout
    sample_layout = [
        {"i": "header:main", "label": "Work Order Details", "isHeader": True, "x": 0, "y": 0, "w": 12, "h": 1},
        {"i": "title", "label": "Title", "x": 0, "y": 1, "w": 12, "h": 1},
    ]
    saved = forms_save(entity_type="workorder", layout=sample_layout)
    assert saved["success"] is True

    # 3. History
    hist = forms_get_history("workorder")
    assert hist["success"] is True
    assert len(hist["versions"]) >= 1

    # 4. List forms
    flist = forms_list()
    assert flist["success"] is True
    assert any(f["entity_type"] == "workorder" for f in flist["forms"])


def test_mcp_entity_module():
    """Verify entity types CRUD and custom fields registry."""
    # 1. List entity types
    types = entity_type_list()
    assert types["success"] is True
    assert any(et["name"] == "workorder" for et in types["entity_types"])

    # 2. Create a new custom entity type
    new_type = entity_type_create(
        name="safety_audit",
        display_name="Safety Audit",
        description="Comprehensive site safety audit",
        fields=[
            {"field_name": "inspector_name", "field_type": "text", "label": "Inspector", "required": True},
            {"field_name": "score", "field_type": "number", "label": "Audit Score", "required": False},
        ]
    )
    assert new_type["success"] is True
    assert new_type["entity_type"]["name"] == "safety_audit"

    # 3. Get entity type
    fetched = entity_type_get("safety_audit")
    assert fetched["success"] is True
    assert fetched["entity_type"]["field_count"] >= 2

    # 4. Add a custom field to the new entity type
    f_create = entity_field_create(
        entity_type="safety_audit",
        field_name="audit_date",
        field_type="date",
        label="Date of Audit",
        required=True,
    )
    assert f_create["success"] is True
    assert f_create["field"]["field_name"] == "audit_date"

    # 5. List fields
    flist = entity_fields_list("safety_audit")
    assert flist["success"] is True
    assert any(f["field_name"] == "audit_date" for f in flist["fields"])

    # 6. Update field
    f_update = entity_field_update(
        entity_type="safety_audit",
        field_name="audit_date",
        label="Inspection Timestamp",
    )
    assert f_update["success"] is True
    assert f_update["field"]["label"] == "Inspection Timestamp"

    # 7. Delete field
    f_del = entity_field_delete("safety_audit", "audit_date")
    assert f_del["success"] is True

    # 8. Delete entity type
    del_et = entity_type_delete("safety_audit")
    assert del_et["success"] is True


def test_mcp_condition_module():
    """Verify condition types catalog, authoring, evaluation, and impact analysis."""
    # 1. Get types and operators catalog
    catalog = condition_types_list()
    assert catalog["success"] is True
    assert len(catalog["atoms"]) >= 5
    assert "number" in catalog["operators"]

    # 2. Save a structured condition
    cond = condition_save(
        entity_type="workorder",
        label="Estimated Cost Threshold Check",
        definition={
            "logic": "AND",
            "rules": [
                {"type": "attribute", "field": "estimated_cost", "operator": "lt", "value": 10000}
            ]
        },
        failure_policy="block",
    )
    assert cond["success"] is True
    cond_id = cond["condition"]["id"]

    # 3. Get condition
    fetched = condition_get(cond_id)
    assert fetched["success"] is True

    # 4. Evaluate condition (passing test)
    ev_pass = condition_evaluate(cond_id, custom_fields={"estimated_cost": 5000})
    assert ev_pass["success"] is True
    assert ev_pass["passed"] is True
    assert ev_pass["blocks_transition"] is False

    # 5. Evaluate condition (failing test)
    ev_fail = condition_evaluate(cond_id, custom_fields={"estimated_cost": 15000})
    assert ev_fail["success"] is True
    assert ev_fail["passed"] is False
    assert ev_fail["blocks_transition"] is True

    # 6. Used by analysis
    usage = condition_used_by(cond_id)
    assert usage["success"] is True
    assert "workflows" in usage

    # 7. Version history
    vlist = condition_versions_list(cond_id)
    assert vlist["success"] is True
    assert len(vlist["versions"]) >= 1


def test_mcp_people_module():
    """Verify people directory, assignments, availability, and person groups."""
    # 1. Create a person
    p = people_create(
        display_name="Dana Technician",
        person_id="DANA.TECH",
        primary_email="dana.tech@compassx.io",
        site="FACILITY-1",
        primary_shift="DAY",
    )
    assert p["success"] is True
    assert p["person"]["person_id"] == "DANA.TECH"

    # 2. Get person
    fetched = people_get("DANA.TECH")
    assert fetched["success"] is True
    assert fetched["person"]["site"] == "FACILITY-1"

    # 3. Update person
    upd = people_update("DANA.TECH", phone="555-0199")
    assert upd["success"] is True
    assert upd["person"]["phone"] == "555-0199"

    # 4. List persons
    plist = people_list(search="Dana")
    assert plist["success"] is True
    assert plist["total"] >= 1

    # 5. Schedule availability
    avail = people_availability_create(
        person_id="DANA.TECH",
        reason="Holiday",
        available_from="2026-10-01T08:00:00Z",
        available_to="2026-10-05T17:00:00Z",
    )
    assert avail["success"] is True

    # 6. List availability
    av_list = people_availability_list("DANA.TECH")
    assert av_list["success"] is True
    assert len(av_list["items"]) >= 1

    # 7. Create person group with member
    grp = people_group_create(
        group_name="ELECTRICAL_RESPONSE",
        description="Emergency electrical response team",
        is_crew_work_group=True,
        members=[{"person_id": "DANA.TECH", "sequence": 1, "is_group_default": True}]
    )
    assert grp["success"] is True
    assert grp["group"]["group_name"] == "ELECTRICAL_RESPONSE"

    # 8. List person groups
    glist = people_groups_list()
    assert glist["success"] is True
    assert any(g["group_name"] == "ELECTRICAL_RESPONSE" for g in glist["groups"])

    # 9. Get person related records
    rel = people_get_related("DANA.TECH")
    assert rel["success"] is True
    assert "ELECTRICAL_RESPONSE" in rel["groups"]

    # 10. Update group member
    upd_mem = people_group_member_update(
        group_name="ELECTRICAL_RESPONSE",
        person_id="DANA.TECH",
        sequence=2,
    )
    assert upd_mem["success"] is True

    # 11. Remove member & delete group
    rem = people_group_member_remove("ELECTRICAL_RESPONSE", "DANA.TECH")
    assert rem["success"] is True
    del_grp = people_group_delete("ELECTRICAL_RESPONSE")
    assert del_grp["success"] is True

    # 12. Inactivate & activate person
    inact = people_inactivate("DANA.TECH")
    assert inact["success"] is True
    assert inact["status"] == "INACTIVE"

    act = people_activate("DANA.TECH")
    assert act["success"] is True
    assert act["status"] == "ACTIVE"


def test_mcp_asset_hierarchy_tools(test_db):
    """Verify MCP tools for locations, assets, sub-assemblies, and hierarchy drilldown."""
    from backend.models.organization import CompanySet, Organization, Site
    test_db.add(CompanySet(set_id="SET1", description="Set", auto_add_companies=True, status="ACTIVE"))
    test_db.add(Organization(org_id="ORG1", name="Org", company_set_id="SET1", base_currency_1="USD", status="ACTIVE"))
    test_db.add(Site(site_id="BEDFORD", org_id="ORG1", name="Bedford", status="ACTIVE"))
    test_db.commit()

    locs = location_list(site_id="BEDFORD")
    assert locs["success"] is True
    assert locs["locations"] == []

    # 2. Create location
    created_loc = location_create(
        location_id="MCP_TEST_WAREHOUSE",
        site_id="BEDFORD",
        description="MCP Test Warehouse Location",
        type="STOREROOM",
        status="OPERATING",
        gl_account="1200-99",
    )
    assert created_loc["success"] is True
    assert created_loc["location"]["location_id"] == "MCP_TEST_WAREHOUSE"

    # 3. Create sub-location
    sub_loc = location_create(
        location_id="MCP_TEST_AISLE_1",
        site_id="BEDFORD",
        parent_location_id="MCP_TEST_WAREHOUSE",
        description="Aisle 1 Storage Rack",
        type="STOREROOM",
    )
    assert sub_loc["success"] is True
    assert sub_loc["location"]["parent_location_id"] == "MCP_TEST_WAREHOUSE"

    # 4. Prevent self-parenting on location
    self_loc = location_update(
        site_id="BEDFORD",
        location_id="MCP_TEST_WAREHOUSE",
        parent_location_id="MCP_TEST_WAREHOUSE",
    )
    assert self_loc["success"] is False
    assert "cannot be its own parent" in self_loc["error"]

    # 5. Get location details (including installed assets)
    get_loc = location_get(site_id="BEDFORD", location_id="MCP_TEST_WAREHOUSE")
    assert get_loc["success"] is True
    assert get_loc["location"]["location_id"] == "MCP_TEST_WAREHOUSE"
    assert "installed_assets" in get_loc["location"]

    assets = asset_list(site_id="BEDFORD")
    assert assets["success"] is True
    assert assets["assets"] == []

    # 7. Create parent machinery asset
    created_asset = asset_create(
        asset_id="MCP_COMPRESSOR_01",
        site_id="BEDFORD",
        location_id="MCP_TEST_WAREHOUSE",
        name="Main Industrial Air Compressor",
        description="Dual stage rotary screw compressor",
        item_num="ROT-COMP-99",
        serial_num="SN-MCP-9901",
        status="OPERATING",
        vendor="KAESER",
        manufacturer="Kaeser Compressors",
        model="CSD 125",
        purchase_cost=45000.0,
        install_date="2026-06-01T08:00:00Z",
        priority=1,
    )
    assert created_asset["success"] is True
    assert created_asset["asset"]["asset_id"] == "MCP_COMPRESSOR_01"

    # 8. Create child sub-assembly asset
    created_child = asset_create(
        asset_id="MCP_COMP_MOTOR_01",
        site_id="BEDFORD",
        location_id="MCP_TEST_WAREHOUSE",
        parent_asset_id="MCP_COMPRESSOR_01",
        name="Compressor 75HP Drive Motor",
        description="High efficiency electric drive motor",
        status="OPERATING",
        purchase_cost=12000.0,
        priority=2,
    )
    assert created_child["success"] is True
    assert created_child["asset"]["parent_asset_id"] == "MCP_COMPRESSOR_01"

    # 9. Prevent self-parenting on asset
    self_asset = asset_update(
        site_id="BEDFORD",
        asset_id="MCP_COMPRESSOR_01",
        parent_asset_id="MCP_COMPRESSOR_01",
    )
    assert self_asset["success"] is False
    assert "cannot be its own parent" in self_asset["error"]

    # 10. Get asset details and verify sub-assembly hierarchy
    get_ast = asset_get(site_id="BEDFORD", asset_id="MCP_COMPRESSOR_01")
    assert get_ast["success"] is True
    assert get_ast["asset"]["asset_id"] == "MCP_COMPRESSOR_01"
    child_ids = [c["asset_id"] for c in get_ast["asset"]["child_assets"]]
    assert "MCP_COMP_MOTOR_01" in child_ids

    # 11. Multi-level drilldown hierarchy tree
    drilldown = asset_hierarchy_drilldown(site_id="BEDFORD")
    assert drilldown["success"] is True
    assert drilldown["count"] == 1
    site_tree = drilldown["sites"][0]
    assert site_tree["site_id"] == "BEDFORD"
    assert site_tree["total_locations"] >= 1
    assert site_tree["total_assets"] >= 1

    # Also test convenience alias hierarchy_drilldown
    alias_tree = hierarchy_drilldown(site_id="BEDFORD")
    assert alias_tree["success"] is True
    assert len(alias_tree["sites"]) == 1

    # 12. Cleanup created assets and locations
    del_child = asset_delete(site_id="BEDFORD", asset_id="MCP_COMP_MOTOR_01")
    assert del_child["success"] is True
    del_parent = asset_delete(site_id="BEDFORD", asset_id="MCP_COMPRESSOR_01")
    assert del_parent["success"] is True

    del_sub_loc = location_delete(site_id="BEDFORD", location_id="MCP_TEST_AISLE_1")
    assert del_sub_loc["success"] is True
    del_main_loc = location_delete(site_id="BEDFORD", location_id="MCP_TEST_WAREHOUSE")
    assert del_main_loc["success"] is True


def test_mcp_header_design_keeps_its_logo():
    """An agent can move the logo of a header without ever seeing or sending the image."""
    from backend.mcp_server.context import get_db_session
    from backend.mcp_server.tools.reports import reports_delete, reports_get, reports_save
    from backend.models.report import ReportLayout

    logo = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()
    place = {"x": 0, "y": 0, "w": 20, "h": 10}
    design = {"height_mm": 30, "items": [{"id": "logo", "kind": "image", "image": logo, "image_name": "logo.png", **place}]}
    header = {"id": "band", "kind": "header", "design": design}
    saved = reports_save(entity_type="workorder", name="MCP header", blocks=[header])
    assert saved["success"] is True, saved
    report_id = saved["report"]["id"]

    block = reports_get(report_id)["report"]["blocks"][0]
    box = block["design"]["items"][0]
    assert box["has_image"] is True
    assert "image" not in box

    moved = reports_save(entity_type="workorder", name="MCP header", report_id=report_id,
                         blocks=[{**block, "design": {**block["design"], "items": [{**box, "x": 70}]}}])
    assert moved["success"] is True, moved
    with get_db_session() as db:
        stored = db.query(ReportLayout).filter(ReportLayout.id == report_id).first().blocks[0]["design"]["items"][0]
    assert (stored["x"], stored["image"], stored["image_name"]) == (70, logo, "logo.png")

    wrong = reports_save(entity_type="workorder", name="MCP header", blocks=[{**block}])
    assert wrong["success"] is False
    assert "PNG, JPG, or WebP" in wrong["error"]
    assert reports_delete(report_id)["success"] is True


def test_mcp_print_views_and_entity_checks():
    """A print view stores paper and a repeating footer, and an entity can store its checks."""
    from backend.mcp_server.tools.reports import reports_delete, reports_get, reports_save
    from backend.mcp_server.tools.entity import entity_field_create, entity_type_update

    saved = reports_save(
        entity_type="workorder",
        name="MCP packet",
        paper_size="letter",
        orientation="landscape",
        is_default=False,
        blocks=[
            {"id": "band", "kind": "header", "text": "Packet", "left": "Plant", "right": "No."},
            {"id": "foot", "kind": "footer", "text": "Copy", "left": "Plant", "right": "End"},
            {"id": "title", "kind": "heading", "text": "Work"},
        ],
    )
    assert saved["success"] is True, saved
    report = saved["report"]
    assert report["paper_size"] == "letter"
    assert report["orientation"] == "landscape"
    assert any(block["kind"] == "footer" and block["text"] == "Copy" for block in report["blocks"])

    fetched = reports_get(report["id"])
    assert fetched["success"] is True
    assert fetched["report"]["name"] == "MCP packet"
    assert reports_delete(report["id"])["success"] is True

    updated = entity_type_update(
        "workorder",
        list_columns=[{"source": "builtin", "key": "title"}, {"source": "field", "key": "priority"}],
        validation_conditions=["cond_role_supervisor"],
    )
    assert updated["success"] is True
    assert updated["entity_type"]["list_columns"][1]["key"] == "priority"
    assert updated["entity_type"]["validation_conditions"] == ["cond_role_supervisor"]

    reference = entity_field_create(
        entity_type="workorder",
        field_name="linked_jobs",
        field_type="entity_reference",
        label="Linked jobs",
        reference_entity_type="workorder",
        reference_multiple=True,
    )
    assert reference["success"] is True
    assert reference["field"]["reference_multiple"] is True


def test_mcp_bulk_load_and_update():
    """Assets, locations, people, and records can be loaded and updated as a set."""
    from backend.models.organization import CompanySet, Organization, Site
    from backend.mcp_server.tools.bulk import (
        assets_bulk_create,
        assets_bulk_update,
        locations_bulk_create,
        locations_bulk_update,
        people_bulk_create,
        people_bulk_update,
        records_bulk_create,
    )
    from backend.mcp_server.tools.asset_hierarchy import asset_delete, location_delete
    from backend.mcp_server.context import get_db_session
    with get_db_session() as db:
        if not db.query(Site).filter(Site.site_id == "BULK").first():
            db.add(CompanySet(set_id="BULKSET", description="Bulk", auto_add_companies=True, status="ACTIVE"))
            db.add(Organization(org_id="BULKORG", name="Bulk", company_set_id="BULKSET", base_currency_1="USD", status="ACTIVE"))
            db.add(Site(site_id="BULK", org_id="BULKORG", name="Bulk site", status="ACTIVE"))
            db.commit()

    locations = locations_bulk_create([
        {"location_id": "BULK_YARD", "site_id": "BULK", "description": "Yard", "type": "OPERATING"},
        {"location_id": "BULK_BAY", "site_id": "BULK", "description": "Bay", "parent_location_id": "BULK_YARD"},
    ])
    assert locations["success"] is True, locations
    assert locations["applied"] == 2

    renamed = locations_bulk_update([
        {"site_id": "BULK", "location_id": "BULK_BAY", "description": "Bay 1"},
        {"site_id": "BULK", "location_id": "MISSING"},
    ])
    assert renamed["success"] is False
    assert renamed["applied"] == 1
    assert renamed["failed"] == 1

    assets = assets_bulk_create([
        {"asset_id": "BULK_PUMP", "site_id": "BULK", "name": "Pump", "location_id": "BULK_YARD"},
        {"asset_id": "BULK_MOTOR", "site_id": "BULK", "name": "Motor", "parent_asset_id": "BULK_PUMP"},
    ])
    assert assets["success"] is True, assets
    assert assets["applied"] == 2

    moved = assets_bulk_update([
        {"site_id": "BULK", "asset_id": "BULK_PUMP", "status": "IN_REPAIR"},
    ])
    assert moved["success"] is True
    assert moved["results"][0]["result"]["asset"]["status"] == "IN_REPAIR"

    people = people_bulk_create([
        {"person_id": "BULK.ONE", "display_name": "Bulk One"},
        {"person_id": "BULK.TWO", "display_name": "Bulk Two"},
    ])
    assert people["success"] is True, people

    people_changed = people_bulk_update([
        {"person_id": "BULK.ONE", "primary_shift": "DAY"},
    ])
    assert people_changed["success"] is True

    records = records_bulk_create(
        "workorder",
        [
            {"custom_fields": {"title": "Bulk one", "priority": "High"}},
            {"custom_fields": {"title": "Bulk two", "priority": "Low"}},
        ],
        on_behalf_of="bob.technician@compassx.io",
    )
    assert records["success"] is True, records
    assert records["applied"] == 2

    asset_delete(site_id="BULK", asset_id="BULK_MOTOR")
    asset_delete(site_id="BULK", asset_id="BULK_PUMP")
    location_delete(site_id="BULK", location_id="BULK_BAY")
    location_delete(site_id="BULK", location_id="BULK_YARD")


def test_mcp_covers_the_areas_a_user_asks_for():
    """Create, edit, and delete the areas the agent previously could not finish."""
    from backend.mcp_server.tools.entity import entity_field_delete, entity_type_create, entity_type_delete
    from backend.mcp_server.tools.forms import forms_get
    from backend.mcp_server.tools.master_data import (
        classifications_create,
        classifications_delete,
        classifications_update,
        companies_create,
        companies_delete,
        companies_update,
        company_sets_create,
        company_sets_delete,
        escalations_create,
        escalations_delete,
        escalations_update,
        failure_codes_delete,
        failure_codes_update,
        failure_nodes_create,
        failure_nodes_delete,
        hazards_create,
        hazards_delete,
        hazards_update,
        lists_delete,
        lists_publish,
        lists_save,
        organizations_create,
        organizations_delete,
        organizations_update,
        roles_create,
        roles_delete,
        roles_update,
        safety_plans_create,
        safety_plans_delete,
        safety_plans_update,
        sites_create,
        sites_delete,
        sites_update,
    )
    from backend.mcp_server.tools.records import records_create, records_delete, records_get, records_update
    from backend.mcp_server.tools.reports import reports_rename, reports_save
    from backend.mcp_server.tools.workflow import workflow_publish, workflow_save_draft, workflow_validate

    created = entity_type_create("mcpfix_job", "MCP fix job")
    assert created["success"] is True, created
    removed = entity_field_delete("mcpfix_job", "title")
    assert removed["success"] is True, removed
    form = forms_get("mcpfix_job")
    names = {item.get("fieldName") or item.get("field_name") or item.get("i") for item in form["form"]["layout"]}
    assert "title" not in names

    draft = workflow_save_draft(
        "mcpfix_job",
        {
            "states": [{"id": "Draft", "label": "Draft"}, {"id": "Closed", "label": "Closed"}],
            "transitions": [{"from": "Draft", "event": "CLOSE", "to": "Closed"}],
        },
    )
    assert draft["success"] is True, draft
    assert draft["workflow"]["definition"]["states"] == ["Draft", "Closed"]
    workflow_id = draft["workflow"]["id"]
    checked = workflow_validate(workflow_id)
    assert checked["success"] is True and checked["valid"] is True, checked
    published = workflow_publish(workflow_id)
    assert published["success"] is True, published

    record = records_create("mcpfix_job", custom_fields={"description": "first"})
    assert record["success"] is True, record
    changed = records_update("mcpfix_job", record["id"], {"description": "changed"})
    assert changed["success"] is True, changed
    assert changed["record"]["custom_fields"]["description"] == "changed"
    deleted_record = records_delete("mcpfix_job", record["id"])
    assert deleted_record["success"] is True, deleted_record
    missing = records_get("mcpfix_job", record["id"])
    assert missing["success"] is False

    view = reports_save(
        "mcpfix_job",
        "MCP fix packet",
        [{"id": "h", "kind": "heading", "text": "Packet", "x": 0, "y": 0, "w": 12, "h": 1}],
    )
    assert view["success"] is True, view
    renamed = reports_rename(view["report"]["id"], "MCP fix packet edited")
    assert renamed["success"] is True
    assert renamed["report"]["name"] == "MCP fix packet edited"

    saved_list = lists_save("mcpfix_list", ["One", "Two"], description="Agent list")
    assert saved_list["success"] is True, saved_list
    published_list = lists_publish("mcpfix_list")
    assert published_list["success"] is True, published_list
    edited_list = lists_save("mcpfix_list", ["One", "Two", "Three"])
    assert edited_list["success"] is True, edited_list

    role = roles_create("MCP fix role", "EMAIL_ADDRESS", role_id="MCPFIX_ROLE", email_address="mcpfix@example.com")
    assert role["success"] is True, role
    role_edit = roles_update("MCPFIX_ROLE", name="MCP fix role edited")
    assert role_edit["success"] is True, role_edit

    watch = escalations_create("MCP fix watch", escalation_id="MCPFIX_WATCH", entity_type="mcpfix_job")
    assert watch["success"] is True, watch
    watch_edit = escalations_update("MCPFIX_WATCH", description="Edited watch")
    assert watch_edit["success"] is True, watch_edit

    company_set = company_sets_create("MCPFIX", "MCP fix set")
    assert company_set["success"] is True, company_set
    company = companies_create("MCPFIXCO", "MCPFIX", "MCP fix company")
    assert company["success"] is True, company
    company_edit = companies_update("MCPFIX", "MCPFIXCO", name="MCP fix company edited")
    assert company_edit["success"] is True, company_edit
    org = organizations_create("MCPFIX", "MCP fix org", "MCPFIX")
    assert org["success"] is True, org
    org_edit = organizations_update("MCPFIX", description="Edited org")
    assert org_edit["success"] is True, org_edit
    site = sites_create("MCPFIX", "MCPFIX", "MCP fix site")
    assert site["success"] is True, site
    site_edit = sites_update("MCPFIX", description="Edited site")
    assert site_edit["success"] is True, site_edit

    hazard = hazards_create("MCPFIX_HAZ", "MCP fix hazard", site_id="MCPFIX")
    assert hazard["success"] is True, hazard
    hazard_edit = hazards_update("MCPFIX_HAZ", description="Edited hazard")
    assert hazard_edit["success"] is True, hazard_edit
    plan = safety_plans_create("MCPFIX_PLAN", "MCPFIX", "MCP fix plan", hazard_ids=["MCPFIX_HAZ"])
    assert plan["success"] is True, plan
    plan_edit = safety_plans_update("MCPFIX_PLAN", description="Edited plan")
    assert plan_edit["success"] is True, plan_edit

    klass = classifications_create("MCPFIX", "MCP fix class", org_id="MCPFIX")
    assert klass["success"] is True, klass
    class_id = klass.get("classstructure_id") or "CS_MCPFIX"
    klass_edit = classifications_update(class_id, "MCP fix class edited")
    assert klass_edit["success"] is True, klass_edit

    failure = failure_nodes_create("MCPFIX", "MCPFIX", "MCP fix class", "class")
    assert failure["success"] is True, failure
    failure_edit = failure_codes_update("MCPFIX", "MCPFIX", "MCP fix class edited")
    assert failure_edit["success"] is True, failure_edit

    assert failure_nodes_delete(failure["id"])["success"] is True
    assert failure_codes_delete("MCPFIX", "MCPFIX")["success"] is True
    assert classifications_delete(class_id)["success"] is True
    assert safety_plans_delete("MCPFIX_PLAN")["success"] is True
    assert hazards_delete("MCPFIX_HAZ")["success"] is True
    assert sites_delete("MCPFIX")["success"] is True
    assert companies_delete("MCPFIX", "MCPFIXCO")["success"] is True
    assert organizations_delete("MCPFIX")["success"] is True
    assert company_sets_delete("MCPFIX")["success"] is True
    assert escalations_delete("MCPFIX_WATCH")["success"] is True
    assert roles_delete("MCPFIX_ROLE")["success"] is True
    assert lists_delete("mcpfix_list")["success"] is True
    assert entity_type_delete("mcpfix_job")["success"] is True


def test_agent_can_change_who_is_in_a_role():
    """The agent sees and changes the people of a role, and the history names whom it acted for."""
    from backend.mcp_server.tools.master_data import (
        people_without_role,
        roles_create,
        roles_delete,
        roles_history,
        roles_list,
        roles_people_add,
        roles_people_list,
        roles_people_remove,
        roles_update,
    )
    from backend.mcp_server.tools.people import people_delete

    for person_id in ("MCP.ONE", "MCP.TWO"):
        assert people_create(person_id=person_id, display_name=person_id.title())["success"] is True
    role = roles_create("MCP reviewers", "PERSON", role_id="MCP_REVIEWER", person_ids=["MCP.ONE"])
    assert role["success"] is True, role
    assert role["people_count"] == 1

    added = roles_people_add("MCP_REVIEWER", ["MCP.TWO"], on_behalf_of="diana.manager@compassx.io")
    assert added["success"] is True, added
    assert added["added"] == ["MCP.TWO"]
    assert [item["person_id"] for item in roles_people_list("MCP_REVIEWER")["items"]] == ["MCP.ONE", "MCP.TWO"]
    assert [item["id"] for item in roles_list(search="mcp.two")["items"]] == ["MCP_REVIEWER"]
    assert roles_update("MCP_REVIEWER", name="MCP lead reviewers")["people_count"] == 2

    removed = roles_people_remove("MCP_REVIEWER", "MCP.ONE")
    assert removed["success"] is True, removed
    assert roles_people_remove("MCP_REVIEWER", "MCP.ONE")["success"] is False
    assert people_get("MCP.ONE")["success"] is True
    assert [item["person_id"] for item in people_without_role(search="mcp.")["items"]] == ["MCP.ONE"]

    assert people_delete("MCP.TWO")["success"] is True
    assert roles_people_list("MCP_REVIEWER")["total"] == 0
    assert roles_delete("MCP_REVIEWER")["success"] is True
    assert [(row["action"], row["person_id"], row["changed_by"]) for row in roles_history("MCP_REVIEWER")["items"]] == [
        ("REMOVED", "MCP.TWO", "admin@compassx.io"),
        ("REMOVED", "MCP.ONE", "admin@compassx.io"),
        ("ADDED", "MCP.TWO", "diana.manager@compassx.io"),
        ("ADDED", "MCP.ONE", "admin@compassx.io"),
    ]


def test_agent_can_set_every_escalation_field():
    """The escalation tools accept the fields the runner and the form read."""
    from backend.mcp_server.tools.master_data import (
        escalations_create,
        escalations_delete,
        escalations_get,
        escalations_update,
    )

    assert "reference_date_field" in (escalations_create.__doc__ or "")
    assert "schedule_cron" in (escalations_update.__doc__ or "")

    missing = escalations_create(
        "Missing date",
        escalation_id="AGENT_ESC_BAD",
        entity_type="permit",
        points=[{"event_type": "EXPIRE", "status_filter": ["APPROVED"]}],
    )
    assert missing["success"] is False
    assert "reference_date_field" in missing["error"]

    created = escalations_create(
        "Permit auto expiry",
        escalation_id="AGENT_ESC",
        description="Expire submitted and approved permits when valid_to has passed",
        entity_type="permit",
        status="ACTIVE",
        applies_to="entity",
        condition_sql="status IN ('SUBMITTED','APPROVED')",
        points=[{
            "reference_date": "valid_to",
            "offset_minutes": 0,
            "status_filter": ["SUBMITTED", "APPROVED"],
            "schedule_cron": "* * * * *",
            "check_interval_seconds": 60,
            "event_type": "EXPIRE",
        }],
    )
    assert created["success"] is True, created
    assert created["schedule_cron"] == "* * * * *"
    assert created["check_interval_seconds"] == 60
    assert created["condition_sql"].startswith("status IN")
    assert "does not execute SQL" in created["notice"]
    point = created["points"][0]
    assert point["reference_date_field"] == "valid_to"
    assert point["elapsed_hours"] == 0
    assert point["filter_status"] == ["SUBMITTED", "APPROVED"]
    assert point["actions"] == [{"action_type": "TRANSITION_WORKFLOW", "event": "EXPIRE"}]
    assert "schedule_cron" not in point

    updated = escalations_update(
        "AGENT_ESC",
        schedule_cron="*/15 * * * *",
        check_interval_seconds=90,
        condition_id="permit_expiry_eligible",
        points=[{
            "reference_date_field": "valid_to",
            "elapsed_hours": 0,
            "filter_status": ["APPROVED"],
            "actions": [
                {"action_type": "SEND_NOTIFICATION", "title": "Expired", "message": "Permit expired", "target_role_id": "supervisor"},
                {"action_type": "UPDATE_FIELD", "field_name": "expiry_note", "field_value": "auto"},
            ],
        }],
    )
    assert updated["success"] is True, updated
    assert updated["schedule_cron"] == "*/15 * * * *"
    assert updated["check_interval_seconds"] == 90
    assert updated["condition_id"] == "permit_expiry_eligible"
    assert updated["points"][0]["filter_status"] == ["APPROVED"]
    assert len(updated["points"][0]["actions"]) == 2

    saved = escalations_get("AGENT_ESC")
    assert saved["schedule_cron"] == "*/15 * * * *"
    assert escalations_delete("AGENT_ESC")["success"] is True

    rejected = escalations_create(
        "Bad cron",
        escalation_id="AGENT_ESC_CRON",
        entity_type="permit",
        schedule_cron="every minute",
        points=[{"reference_date_field": "valid_to", "actions": [{"action_type": "TRANSITION_WORKFLOW", "event": "EXPIRE"}]}],
    )
    assert rejected["success"] is False
    assert "schedule_cron" in rejected["error"]


def test_choice_list_stays_on_the_form_and_many_choices_are_checkboxes():
    """A published list on the field is the form's list. Many choices are a checkbox group."""
    created = entity_type_create(
        name="choice_demo",
        display_name="Choice demo",
        fields=[
            {"field_name": "severity", "field_type": "select", "option_list_key": "permit_severity"},
            {
                "field_name": "hazards",
                "field_type": "select",
                "select_options": ["Fire", "Height"],
                "multiple": True,
            },
        ],
    )
    assert created["success"] is True, created

    form = forms_get("choice_demo")
    by_name = {item.get("fieldName"): item for item in form["form"]["layout"]}
    assert by_name["severity"]["fieldType"] == "dropdown"
    assert by_name["severity"]["optionsList"] == "permit_severity"
    assert by_name["severity"]["options"] == []
    assert by_name["hazards"]["fieldType"] == "checkbox_group"
    assert by_name["hazards"]["options"] == ["Fire", "Height"]

    saved = forms_save(
        "choice_demo",
        [
            {"i": "field:severity", "fieldName": "severity", "fieldType": "select", "x": 0, "y": 0, "w": 6, "h": 1},
            {"i": "field:hazards", "fieldName": "hazards", "fieldType": "select", "x": 0, "y": 1, "w": 6, "h": 1},
        ],
    )
    assert saved["success"] is True, saved
    again = {item.get("fieldName"): item for item in saved["form"]["layout"]}
    assert again["severity"]["fieldType"] == "dropdown"
    assert again["severity"]["optionsList"] == "permit_severity"
    assert again["hazards"]["fieldType"] == "checkbox_group"
    assert again["hazards"]["options"] == ["Fire", "Height"]
    assert again["hazards"]["h"] == 2

    added = entity_field_create(
        "choice_demo",
        "ppe",
        "multiselect",
        select_options=["Helmet", "Gloves"],
    )
    assert added["success"] is True, added
    assert added["field"]["field_type"] == "checkbox_group"

    placed = forms_save(
        "choice_demo",
        [
            {"i": "field:severity", "fieldName": "severity", "fieldType": "select", "x": 0, "y": 0, "w": 6, "h": 1},
            {"i": "field:ppe", "fieldName": "ppe", "fieldType": "select", "x": 0, "y": 1, "w": 6, "h": 1},
        ],
    )
    assert placed["success"] is True, placed
    ppe = next(item for item in placed["form"]["layout"] if item.get("fieldName") == "ppe")
    assert ppe["fieldType"] == "checkbox_group"
    assert ppe["options"] == ["Helmet", "Gloves"]

    updated = entity_field_update("choice_demo", "severity", multiple=True)
    assert updated["success"] is True, updated
    assert updated["field"]["field_type"] == "checkbox_group"
    latest = forms_get("choice_demo")
    severity = next(item for item in latest["form"]["layout"] if item.get("fieldName") == "severity")
    assert severity["fieldType"] == "checkbox_group"
    assert severity["optionsList"] == "permit_severity"

    assert entity_type_delete("choice_demo")["success"] is True


def test_forms_tab_create_places_fields_without_rewriting_the_layout():
    """A tab is added by name. The rest of the layout stays where it is."""
    created = entity_type_create(
        name="tab_demo",
        display_name="Tab demo",
        fields=[
            {"field_name": "permit_no", "field_type": "text"},
            {"field_name": "permit_type", "field_type": "text"},
            {"field_name": "job_description", "field_type": "text"},
        ],
    )
    assert created["success"] is True, created

    saved = forms_save(
        "tab_demo",
        [
            {"i": "field:permit_no", "fieldName": "permit_no", "fieldType": "text", "label": "Permit No.", "x": 0, "y": 0, "w": 6, "h": 1},
            {"i": "field:permit_type", "fieldName": "permit_type", "fieldType": "text", "label": "Type of Permit", "x": 6, "y": 0, "w": 6, "h": 1},
            {"i": "group:job", "isGroup": True, "isHeader": True, "label": "Job", "x": 0, "y": 1, "w": 12, "h": 1},
            {"i": "field:job_description", "fieldName": "job_description", "fieldType": "text", "label": "Job", "group_id": "group:job", "x": 0, "y": 2, "w": 12, "h": 1},
        ],
    )
    assert saved["success"] is True, saved

    first = forms_tab_create("tab_demo", "A Validity", field_names=["permit_no"])
    assert first["success"] is True, first
    assert first["tab"]["id"] == "a_validity"
    assert first["tab"]["is_default"] is True
    assert first["placed"] == ["permit_no"]

    second = forms_tab_create("tab_demo", "B Type of Permit", field_names=["permit_type"])
    assert second["success"] is True, second
    assert [tab["id"] for tab in second["tabs"]] == ["a_validity", "b_type_of_permit"]

    grouped = forms_tab_create("tab_demo", "C Job Details", field_names=["group:job"])
    assert grouped["success"] is True, grouped
    assert set(grouped["placed"]) == {"group:job", "job_description"}

    fetched = forms_get("tab_demo")
    by_i = {item["i"]: item for item in fetched["form"]["layout"]}
    assert by_i["field:permit_no"]["tab_id"] == "a_validity"
    assert by_i["field:permit_type"]["tab_id"] == "b_type_of_permit"
    assert by_i["field:job_description"]["tab_id"] == "c_job_details"
    assert len(fetched["form"]["tabs"]) == 3

    again = forms_save(
        "tab_demo",
        [
            {"i": "field:permit_no", "fieldName": "permit_no", "fieldType": "text", "x": 0, "y": 0, "w": 6, "h": 1},
            {"i": "field:permit_type", "fieldName": "permit_type", "fieldType": "text", "x": 6, "y": 0, "w": 6, "h": 1},
            {"i": "group:job", "isGroup": True, "isHeader": True, "label": "Job", "x": 0, "y": 1, "w": 12, "h": 1},
            {"i": "field:job_description", "fieldName": "job_description", "fieldType": "text", "group_id": "group:job", "x": 0, "y": 2, "w": 12, "h": 1},
        ],
    )
    assert again["success"] is True, again
    kept = {item["i"]: item for item in again["form"]["layout"]}
    assert kept["field:permit_no"]["tab_id"] == "a_validity"
    assert again["form"]["tabs"][0]["id"] == "a_validity"

    duplicate = forms_tab_create("tab_demo", "A Validity")
    assert duplicate["success"] is False
    missing = forms_tab_create("tab_demo", "D Nature of Work", field_names=["not_a_field"])
    assert missing["success"] is False
    absent = forms_tab_create("missing_form", "A Validity")
    assert absent["success"] is False

    assert entity_type_delete("tab_demo")["success"] is True


def test_forms_save_creates_real_tabs_from_tab_markers():
    """A layout that names tabs stores them as tabs, not as headings."""
    created = entity_type_create(
        name="tab_save_demo",
        display_name="Tab save demo",
        fields=[
            {"field_name": "permit_no", "field_type": "text"},
            {"field_name": "permit_type", "field_type": "text"},
        ],
    )
    assert created["success"] is True, created

    saved = forms_save(
        "tab_save_demo",
        [
            {
                "i": "tab:A",
                "isTab": True,
                "isGroup": True,
                "isHeader": True,
                "label": "A Validity",
                "tab_id": "A",
                "tabId": "A",
                "x": 0, "y": 0, "w": 12, "h": 1,
            },
            {
                "i": "field:permit_no",
                "fieldName": "permit_no",
                "fieldType": "text",
                "label": "Permit No.",
                "tab_id": "A",
                "tabId": "A",
                "tab_title": "A Validity",
                "x": 0, "y": 1, "w": 6, "h": 1,
            },
            {
                "i": "tab:B",
                "isTab": True,
                "label": "B Type of Permit",
                "tab_id": "B",
                "x": 0, "y": 2, "w": 12, "h": 1,
            },
            {
                "i": "field:permit_type",
                "fieldName": "permit_type",
                "fieldType": "text",
                "label": "Type of Permit",
                "tab_id": "B",
                "x": 6, "y": 2, "w": 6, "h": 1,
            },
        ],
    )
    assert saved["success"] is True, saved
    assert [tab["id"] for tab in saved["form"]["tabs"]] == ["A", "B"]
    assert [tab["label"] for tab in saved["form"]["tabs"]] == ["A Validity", "B Type of Permit"]
    assert saved["form"]["tabs"][0]["is_default"] is True
    by_i = {item["i"]: item for item in saved["form"]["layout"]}
    assert "tab:A" not in by_i
    assert "tab:B" not in by_i
    assert by_i["field:permit_no"]["tab_id"] == "A"
    assert by_i["field:permit_type"]["tab_id"] == "B"

    kept = forms_save(
        "tab_save_demo",
        [
            {"i": "field:permit_no", "fieldName": "permit_no", "fieldType": "text", "x": 0, "y": 0, "w": 6, "h": 1},
            {"i": "field:permit_type", "fieldName": "permit_type", "fieldType": "text", "x": 6, "y": 0, "w": 6, "h": 1},
        ],
    )
    assert kept["success"] is True, kept
    assert [tab["id"] for tab in kept["form"]["tabs"]] == ["A", "B"]
    kept_by_i = {item["i"]: item for item in kept["form"]["layout"]}
    assert kept_by_i["field:permit_no"]["tab_id"] == "A"

    assert entity_type_delete("tab_save_demo")["success"] is True
