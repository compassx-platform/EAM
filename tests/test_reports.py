def test_print_view_stores_paper_and_a_section_page_break(client, test_db):
    created = client.post("/api/reports", json={
        "entity_type": "permit",
        "name": "Permit sheet",
        "paper_size": "letter",
        "orientation": "landscape",
        "blocks": [
            {"id": "head", "kind": "header", "text": "Permit", "left": "Plant", "right": "No."},
            {"id": "foot", "kind": "footer", "text": "Plant copy", "left": "Uncontrolled", "right": "End"},
            {"id": "job", "kind": "section", "text": "The job", "page_break": True},
        ],
    })
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["paper_size"] == "letter"
    assert body["orientation"] == "landscape"
    section = next(block for block in body["blocks"] if block["kind"] == "section")
    assert section["page_break"] is True
    footer = next(block for block in body["blocks"] if block["kind"] == "footer")
    assert footer["text"] == "Plant copy"
    assert footer["left"] == "Uncontrolled"
    assert footer["right"] == "End"

    again = client.get(f"/api/reports/{body['id']}")
    assert again.status_code == 200
    assert again.json()["paper_size"] == "letter"


def test_print_view_rejects_an_unknown_paper_size(client, test_db):
    created = client.post("/api/reports", json={
        "entity_type": "permit",
        "name": "Permit sheet",
        "paper_size": "a3",
        "blocks": [{"id": "title", "kind": "heading", "text": "Permit"}],
    })
    assert created.status_code == 400
    assert "A4 or Letter" in created.json()["detail"]


def test_print_view_defaults_to_a4_portrait(client, test_db):
    created = client.post("/api/reports", json={
        "entity_type": "permit",
        "name": "Short sheet",
        "blocks": [{"id": "title", "kind": "heading", "text": "Permit"}],
    })
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["paper_size"] == "a4"
    assert body["orientation"] == "portrait"
