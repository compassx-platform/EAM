from fastapi.testclient import TestClient


def _bedford(client: TestClient) -> None:
    assert client.post("/api/company-sets", json={
        "set_id": "SET1",
        "description": "Test company set",
        "auto_add_companies": True,
        "status": "ACTIVE",
    }).status_code == 201
    assert client.post("/api/organizations", json={
        "org_id": "ORG1",
        "name": "Test Organization",
        "company_set_id": "SET1",
        "base_currency_1": "USD",
    }).status_code == 201
    assert client.post("/api/organizations/ORG1/sites", json={
        "site_id": "BEDFORD",
        "name": "Bedford Plant",
    }).status_code == 201


def test_location_csv_template_export_and_import(client: TestClient):
    _bedford(client)
    template = client.get("/api/bulk/locations/template")
    assert template.status_code == 200
    assert "location_id" in template.text

    csv_body = (
        "site_id,location_id,parent_location_id,description,type,status,gl_account\n"
        "BEDFORD,PLANT,,Main plant,OPERATING,OPERATING,\n"
        "BEDFORD,BOILER,PLANT,Boiler room,OPERATING,OPERATING,\n"
    )
    imported = client.post(
        "/api/bulk/locations/import",
        files={"file": ("locations.csv", csv_body, "text/csv")},
    )
    assert imported.status_code == 200
    payload = imported.json()
    assert payload["created"] == 2
    assert payload["errors"] == []

    exported = client.get("/api/bulk/locations/export")
    assert exported.status_code == 200
    assert "BOILER" in exported.text
    assert "PLANT" in exported.text

    blank_parent = (
        "site_id,location_id,parent_location_id,description,type,status,gl_account\n"
        "BEDFORD,BOILER,,Updated boiler,OPERATING,OPERATING,\n"
    )
    updated = client.post(
        "/api/bulk/locations/import",
        files={"file": ("locations.csv", blank_parent, "text/csv")},
    )
    assert updated.status_code == 200
    assert updated.json()["updated"] == 1
    boiler = client.get("/api/locations/BEDFORD/BOILER").json()
    assert boiler["parent_location_id"] == "PLANT"
    assert boiler["description"] == "Updated boiler"


def test_hierarchy_csv_import_creates_location_then_asset(client: TestClient):
    _bedford(client)
    csv_body = (
        "kind,site_id,location_id,parent_location_id,description,type,status,gl_account,asset_id,name,parent_asset_id,serial_num,manufacturer,model\n"
        "LOCATION,BEDFORD,YARD,,Yard,OPERATING,OPERATING,,,,,,,\n"
            "ASSET,BEDFORD,YARD,,,,,,INV-1,Inverter,,,,\n"
    )
    imported = client.post(
        "/api/bulk/hierarchy/import",
        files={"file": ("hierarchy.csv", csv_body, "text/csv")},
    )
    assert imported.status_code == 200
    payload = imported.json()
    assert payload["created"] == 2
    assets = client.get("/api/assets?site_id=BEDFORD").json()
    assert any(asset["asset_id"] == "INV-1" for asset in assets)

    blank_links = (
        "site_id,asset_id,name,location_id,parent_asset_id,description,serial_num,manufacturer,model,status\n"
        "BEDFORD,INV-1,Updated inverter,,,,,,,OPERATING\n"
    )
    updated = client.post(
        "/api/bulk/assets/import",
        files={"file": ("assets.csv", blank_links, "text/csv")},
    )
    assert updated.status_code == 200
    assert updated.json()["updated"] == 1
    inverter = client.get("/api/assets/BEDFORD/INV-1").json()
    assert inverter["location_id"] == "YARD"
    assert inverter["name"] == "Updated inverter"


def test_classification_and_person_csv_round_trip(client: TestClient):
    class_csv = (
        "classification_id,classstructure_id,parent_classstructure_id,description,use_with,status\n"
        "PUMP,,,Pumps,\"ASSET,LOCATIONS\",ACTIVE\n"
    )
    imported = client.post(
        "/api/bulk/classifications/import",
        files={"file": ("classifications.csv", class_csv, "text/csv")},
    )
    assert imported.status_code == 200
    assert imported.json()["created"] == 1
    exported = client.get("/api/bulk/classifications/export")
    assert "PUMP" in exported.text

    child_csv = (
        "classification_id,classstructure_id,parent_classstructure_id,description,use_with,status\n"
        "CENTRIFUGAL,CS_CENTRIFUGAL,CS_PUMP,Centrifugal pumps,\"ASSET,LOCATIONS\",ACTIVE\n"
    )
    child_import = client.post(
        "/api/bulk/classifications/import",
        files={"file": ("classifications.csv", child_csv, "text/csv")},
    )
    assert child_import.status_code == 200
    assert child_import.json()["created"] == 1
    blank_parent = (
        "classification_id,classstructure_id,parent_classstructure_id,description,use_with,status\n"
        "CENTRIFUGAL,CS_CENTRIFUGAL,,Updated centrifugal,\"ASSET,LOCATIONS\",ACTIVE\n"
    )
    blank_update = client.post(
        "/api/bulk/classifications/import",
        files={"file": ("classifications.csv", blank_parent, "text/csv")},
    )
    assert blank_update.status_code == 200
    assert blank_update.json()["updated"] == 1
    child = client.get("/api/classifications/CS_CENTRIFUGAL").json()
    assert child["parent_classstructure_id"] == "CS_PUMP"
    assert child["description"] == "Updated centrifugal"
    assert child.get("hierarchy_path") == "PUMP \\ CENTRIFUGAL"

    person_csv = (
        "person_id,display_name,first_name,last_name,primary_email,phone,site,supervisor_id,status\n"
        "CSV.BOSS,CSV Boss,CSV,Boss,csv.boss@example.com,,,,ACTIVE\n"
        "CSV.USER,CSV User,CSV,User,csv.user@example.com,,,CSV.BOSS,ACTIVE\n"
    )
    person_import = client.post(
        "/api/bulk/persons/import",
        files={"file": ("persons.csv", person_csv, "text/csv")},
    )
    assert person_import.status_code == 200
    assert person_import.json()["created"] == 2
    blank_supervisor = (
        "person_id,display_name,first_name,last_name,primary_email,phone,site,supervisor_id,status\n"
        "CSV.USER,CSV User Updated,CSV,User,csv.user@example.com,,,,ACTIVE\n"
    )
    person_update = client.post(
        "/api/bulk/persons/import",
        files={"file": ("persons.csv", blank_supervisor, "text/csv")},
    )
    assert person_update.status_code == 200
    assert person_update.json()["updated"] == 1
    person = client.get("/api/persons/CSV.USER").json()
    assert person["supervisor_id"] == "CSV.BOSS"
    assert person["display_name"] == "CSV User Updated"


def test_workorder_record_csv_import(client: TestClient):
    template = client.get("/api/bulk/records/template?entity_type=workorder")
    assert template.status_code == 200
    assert "title" in template.text

    csv_body = "id,status,title,description,priority,worktype\n,,Imported pump inspection,Created from CSV,Medium,CM\n"
    imported = client.post(
        "/api/bulk/records/import?entity_type=workorder",
        files={"file": ("workorders.csv", csv_body, "text/csv")},
    )
    assert imported.status_code == 200
    payload = imported.json()
    assert payload["created"] == 1
    records = client.get("/api/workorder").json()
    titles = [item["custom_fields"].get("title") for item in records["items"]]
    assert "Imported pump inspection" in titles

    missing = client.post(
        "/api/bulk/records/import?entity_type=workorder",
        files={"file": ("workorders.csv", "id,status,title\nMISSING-ID,,Should not create\n", "text/csv")},
    )
    assert missing.status_code == 200
    missing_payload = missing.json()
    assert missing_payload["created"] == 0
    assert missing_payload["skipped"] == 1
    assert any("MISSING-ID" in error for error in missing_payload["errors"])

    invalid = client.post(
        "/api/bulk/records/import?entity_type=workorder",
        files={"file": ("workorders.csv", "id,status,title,priority\n,, ,NotAPriority\n", "text/csv")},
    )
    assert invalid.status_code == 200
    assert invalid.json()["created"] == 0
    assert invalid.json()["skipped"] == 1


def test_csv_formula_prefix_round_trip_and_size_limit(client: TestClient):
    created = client.post(
        "/api/bulk/persons/import",
        files={"file": ("persons.csv", "person_id,display_name,phone,status\nCSV.PHONE,CSV Phone,+15551212,ACTIVE\n", "text/csv")},
    )
    assert created.status_code == 200
    exported = client.get("/api/bulk/persons/export")
    assert exported.status_code == 200
    assert "'+15551212" in exported.text
    reimported = client.post(
        "/api/bulk/persons/import",
        files={"file": ("persons.csv", exported.text, "text/csv")},
    )
    assert reimported.status_code == 200
    person = client.get("/api/persons/CSV.PHONE").json()
    assert person["phone"] == "+15551212"

    oversized = client.post(
        "/api/bulk/locations/import",
        files={"file": ("locations.csv", b"x" * (5 * 1024 * 1024 + 1), "text/csv")},
    )
    assert oversized.status_code == 400
    assert "5 MB" in oversized.json()["detail"]


def test_csv_import_rejects_parent_cycles_and_duplicate_emails(client: TestClient):
    _bedford(client)
    locations = client.post(
        "/api/bulk/locations/import",
        files={"file": ("locations.csv", (
            "site_id,location_id,parent_location_id,description,type,status,gl_account\n"
            "BEDFORD,AAA,,Alpha,OPERATING,OPERATING,\n"
            "BEDFORD,BBB,AAA,Beta,OPERATING,OPERATING,\n"
        ), "text/csv")},
    )
    assert locations.status_code == 200
    cycle = client.post(
        "/api/bulk/locations/import",
        files={"file": ("locations.csv", (
            "site_id,location_id,parent_location_id,description,type,status,gl_account\n"
            "BEDFORD,AAA,BBB,Alpha,OPERATING,OPERATING,\n"
        ), "text/csv")},
    )
    assert cycle.status_code == 200
    assert cycle.json()["updated"] == 0
    assert cycle.json()["skipped"] == 1
    assert any("cycle" in error for error in cycle.json()["errors"])
    assert client.get("/api/locations/BEDFORD/AAA").json()["parent_location_id"] in (None, "")

    assets = client.post(
        "/api/bulk/assets/import",
        files={"file": ("assets.csv", (
            "site_id,asset_id,name,location_id,parent_asset_id,description,serial_num,manufacturer,model,status\n"
            "BEDFORD,P1,Parent,AAA,, ,,,,\n"
            "BEDFORD,C1,Child,AAA,P1,,,,,\n"
        ), "text/csv")},
    )
    assert assets.status_code == 200
    asset_cycle = client.post(
        "/api/bulk/assets/import",
        files={"file": ("assets.csv", (
            "site_id,asset_id,name,location_id,parent_asset_id,description,serial_num,manufacturer,model,status\n"
            "BEDFORD,P1,Parent,AAA,C1,,,,,\n"
        ), "text/csv")},
    )
    assert asset_cycle.status_code == 200
    assert asset_cycle.json()["skipped"] == 1
    assert client.get("/api/assets/BEDFORD/P1").json()["parent_asset_id"] in (None, "")

    classifications = client.post(
        "/api/bulk/classifications/import",
        files={"file": ("classifications.csv", (
            "classification_id,classstructure_id,parent_classstructure_id,description,use_with,status\n"
            "AAA,CS_AAA,,Alpha,\"ASSET,LOCATIONS\",ACTIVE\n"
            "BBB,CS_BBB,CS_AAA,Beta,\"ASSET,LOCATIONS\",ACTIVE\n"
        ), "text/csv")},
    )
    assert classifications.status_code == 200
    class_cycle = client.post(
        "/api/bulk/classifications/import",
        files={"file": ("classifications.csv", (
            "classification_id,classstructure_id,parent_classstructure_id,description,use_with,status\n"
            "AAA,CS_AAA,CS_BBB,Alpha,\"ASSET,LOCATIONS\",ACTIVE\n"
        ), "text/csv")},
    )
    assert class_cycle.status_code == 200
    assert class_cycle.json()["skipped"] == 1
    detail = client.get("/api/classifications/CS_AAA")
    assert detail.status_code == 200
    assert detail.json()["parent_classstructure_id"] in (None, "")

    people = client.post(
        "/api/bulk/persons/import",
        files={"file": ("persons.csv", (
            "person_id,display_name,first_name,last_name,primary_email,phone,site,supervisor_id,status\n"
            "DUP.ONE,Dup One,Dup,One,dup@example.com,,,,ACTIVE\n"
            "DUP.TWO,Dup Two,Dup,Two,dup@example.com,,,,ACTIVE\n"
        ), "text/csv")},
    )
    assert people.status_code == 200
    assert people.json()["created"] == 1
    assert people.json()["skipped"] == 1


def test_emergency_workorder_csv_import_counts_created_record(client: TestClient):
    imported = client.post(
        "/api/bulk/records/import?entity_type=workorder",
        files={"file": ("workorders.csv", (
            "id,status,title,description,priority,worktype\n"
            ",,Imported emergency,Created from CSV,High,EM\n"
        ), "text/csv")},
    )
    assert imported.status_code == 200
    payload = imported.json()
    assert payload["created"] == 1
    assert payload["skipped"] == 0
    assert payload["errors"] == []
    records = client.get("/api/workorder").json()["items"]
    match = next(item for item in records if item["custom_fields"].get("title") == "Imported emergency")
    assert match["status"] == "INPRG"
