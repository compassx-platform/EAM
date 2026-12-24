import base64
import re
from pathlib import Path

import pytest

from backend.services.report_header import FIELDS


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


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _data_url(content, kind="png"):
    return f"data:image/{kind};base64,{base64.b64encode(content).decode()}"


def _report(design=None, **box):
    """A print view whose header has a logo and a title. The title can be changed box by box."""
    logo = {"id": "logo", "kind": "image", "image": _data_url(PNG), "image_name": "logo.png", "x": 0, "y": 2.5, "w": 20, "h": 15}
    title = {"id": "title", "kind": "text", "align": "center", "text": "Permit {record_number}", "font_pt": 12,
             "x": 30.5, "y": 0, "w": 69.5, "h": 20, "line": "around"}
    design = design or {"lines": "box", "height_mm": 20, "items": [logo, {**title, **box}]}
    return {"entity_type": "permit", "name": "Free-form sheet", "blocks": [{"id": "head", "kind": "header", "design": design}]}


def test_a_header_keeps_its_design_and_its_logo(client, test_db):
    created = client.post("/api/reports", json=_report())
    assert created.status_code == 200, created.text
    report = client.get(f"/api/reports/{created.json()['id']}").json()
    header = report["blocks"][0]
    assert "text" not in header
    logo, title = header["design"]["items"]
    assert (logo["x"], logo["y"], logo["w"], logo["h"]) == (0, 2.5, 20, 15)
    assert (logo["image"], logo["image_name"]) == (_data_url(PNG), "logo.png")
    assert (title["text"], title["line"], title["align"]) == ("Permit {record_number}", "around", "center")

    again = client.put(f"/api/reports/{report['id']}", json=report)
    assert again.status_code == 200, again.text
    assert again.json()["blocks"] == report["blocks"]


def test_the_list_of_print_views_leaves_the_images_out(client, test_db):
    report_id = client.post("/api/reports", json=_report()).json()["id"]
    row = next(row for row in client.get("/api/reports?entity_type=permit").json() if row["id"] == report_id)
    logo = row["blocks"][0]["design"]["items"][0]
    assert logo["has_image"] is True
    assert "image" not in logo


def test_a_header_without_a_design_keeps_its_three_texts(client, test_db):
    words = {"id": "head", "kind": "header", "text": "Permit", "left": "Plant", "right": "No."}
    created = client.post("/api/reports", json={**_report(), "blocks": [words]})
    assert created.status_code == 200, created.text
    header = created.json()["blocks"][0]
    assert (header["left"], header["text"], header["right"]) == ("Plant", "Permit", "No.")
    assert "design" not in header


@pytest.mark.parametrize("box, message", [
    ({"x": 40}, "inside the header"),
    ({"y": 0.5}, "inside the header"),
    ({"x": -1}, "inside the header"),
    ({"w": 1}, "inside the header"),
    ({"id": "logo"}, "its own id"),
    ({"kind": "empty"}, "text, an image, a color, or tick boxes"),
    ({"text": " "}, "A text box needs words"),
    ({"text": "{record_numbr}"}, "{record_numbr}"),
    ({"text": "{field:missing}"}, "Field 'missing' is not on this entity"),
    ({"color": "red"}, "#rrggbb"),
    ({"fill": "#12345"}, "#rrggbb"),
    ({"line_color": "url(x)"}, "#rrggbb"),
    ({"line": "inside"}, "one side"),
    ({"line_style": "dotted"}, "thin, thick, or double"),
    ({"kind": "block", "line": "none"}, "a fill or a line"),
    ({"kind": "ticks"}, "field with choices"),
    ({"kind": "ticks", "field_name": "location"}, "field with choices"),
    ({"kind": "ticks", "field_name": "permit_type", "columns": 7}, "1 to 6 columns"),
    ({"kind": "ticks", "field_name": "permit_type", "tick_side": "top"}, "before or after"),
    ({"align": "middle"}, "left, center, or right"),
    ({"font_pt": 60}, "Text size"),
    ({"kind": "image", "image": _data_url(b"<svg/>", "svg+xml")}, "PNG, JPG, or WebP"),
    ({"kind": "image", "image": _data_url(b"not an image")}, "PNG, JPG, or WebP"),
    ({"kind": "image", "image": "https://example.com/logo.png"}, "PNG, JPG, or WebP"),
    ({"kind": "image", "image": _data_url(PNG + b"0" * (1024 * 1024))}, "up to 1 MB"),
], ids=["past-right", "past-bottom", "past-left", "too-narrow", "same-id", "empty", "blank-text", "unknown-field",
        "unknown-record-field", "color-name", "short-color", "css-color", "line-place", "line-style", "bare-block",
        "no-tick-field", "tick-field-without-choices", "tick-columns", "tick-side",
        "align", "text-size", "svg", "fake-png", "link", "too-big"])
def test_a_header_rejects_a_box_it_cannot_print(client, test_db, box, message):
    created = client.post("/api/reports", json=_report(**box))
    assert created.status_code == 400
    assert message in created.json()["detail"]


def test_a_header_design_needs_a_box(client, test_db):
    created = client.post("/api/reports", json=_report(design={"height_mm": 20, "items": []}))
    assert created.status_code == 400
    assert "1 to 20 boxes" in created.json()["detail"]


def test_a_header_keeps_every_field_the_editor_offers(client, test_db):
    source = Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "headerFields.ts"
    names = re.search(r"HEADER_FIELDS = \[(.*?)\]", source.read_text(encoding="utf-8"), re.DOTALL)
    offered = re.findall(r"'([a-z_]+)'", names.group(1))
    assert set(offered) == FIELDS
    text = "Copy {1} " + " ".join(f"{{{name}}}" for name in offered)
    created = client.post("/api/reports", json=_report(text=text))
    assert created.status_code == 200, created.text
    assert created.json()["blocks"][0]["design"]["items"][1]["text"] == text


def test_a_header_keeps_colors_lines_fields_and_ticks(client, test_db):
    place = {"x": 0, "y": 0, "w": 30, "h": 10}
    created = client.post("/api/reports", json=_report(design={
        "lines": "below", "line_style": "double", "line_color": "#AA0000", "height_mm": 20, "items": [
            {"id": "band", "kind": "block", "fill": "#E03A1E", **place},
            {"id": "site", "kind": "text", "text": "Site {field:location}", "color": "#ffffff", "line": "below", "line_style": "thick", **place},
            {"id": "type", "kind": "ticks", "field_name": "permit_type", "columns": 2, "tick_side": "right", "font_pt": 9, **place},
        ],
    }))
    assert created.status_code == 200, created.text
    design = created.json()["blocks"][0]["design"]
    assert (design["lines"], design["line_style"], design["line_color"]) == ("below", "double", "#aa0000")
    band, site, kind = design["items"]
    assert (band["fill"], band["line"]) == ("#e03a1e", "none")
    assert (site["text"], site["color"], site["line"], site["line_style"]) == ("Site {field:location}", "#ffffff", "below", "thick")
    assert "fill" not in site
    assert (kind["field_name"], kind["columns"], kind["tick_side"], kind["font_pt"]) == ("permit_type", 2, "right", 9)
