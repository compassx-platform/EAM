"""
Print view tools for CompassX EAM.

A print view is the paged layout for one entity: paper size, orientation,
a header and footer that repeat, and the body blocks that flow onto pages.
"""

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from backend.mcp_server.context import get_db_session
from backend.models.report import ReportLayout
from backend.routers.reports import ReportBlockIn, ReportWrite, _apply_default, _clean_blocks, _paper, _require_entity
from backend.services.report_header import without_images


def _answer(row: ReportLayout) -> Dict[str, Any]:
    return {**row.to_dict(), "blocks": without_images(row.blocks or [])}


def _with_saved_images(report_id: str, blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """An image box sent without its image keeps the one that the same box has now."""
    with get_db_session() as db:
        row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
        images = {
            box["id"]: {"image": box["image"], "image_name": box.get("image_name")}
            for block in (row.blocks if row else None) or [] if block.get("design")
            for box in block["design"]["items"] if box.get("image")
        }
    filled = []
    for block in blocks:
        design = block.get("design")
        if design:
            items = [
                {**box, **images[box["id"]]} if box.get("kind") == "image" and not box.get("image") and box.get("id") in images else box
                for box in design.get("items", [])
            ]
            block = {**block, "design": {**design, "items": items}}
        filled.append(block)
    return filled


def reports_list(entity_type: Optional[str] = None) -> Dict[str, Any]:
    """
    List print views, optionally for one entity.

    Args:
        entity_type: Entity slug, such as 'work_order'
    """
    with get_db_session() as db:
        query = db.query(ReportLayout)
        if entity_type:
            query = query.filter(ReportLayout.entity_type == entity_type.strip().lower())
        rows = query.order_by(ReportLayout.entity_type, ReportLayout.name).all()
        return {"success": True, "count": len(rows), "reports": [_answer(row) for row in rows]}


def reports_get(report_id: str) -> Dict[str, Any]:
    """
    Get one print view, including paper, orientation, and blocks. An image box in a
    header shows has_image instead of the image.

    Args:
        report_id: Print view id
    """
    with get_db_session() as db:
        row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
        if not row:
            return {"success": False, "error": "Print view not found."}
        return {"success": True, "report": _answer(row)}


def reports_save(
    entity_type: str,
    name: str,
    blocks: List[Dict[str, Any]],
    report_id: Optional[str] = None,
    is_default: bool = False,
    paper_size: str = "a4",
    orientation: str = "portrait",
) -> Dict[str, Any]:
    """
    Create or update a print view.

    The header and footer blocks repeat on every page. A section can set
    page_break so the section starts on a new page. Paper is a4 or letter.
    Direction is portrait or landscape.

    A header block prints left, text, and right in three cells. To place anything
    anywhere in it, give the block a design instead: {lines, line_style, line_color,
    height_mm, items}. Lines is none, below, or box; height_mm is 8 to 100. Items are up
    to 20 boxes, drawn in the order given, so put color boxes first. Each box has an id,
    a kind, and a place: x and w in percent of the width, y and h in mm from the top.
    - text: text, font_pt, bold, align, color. A text can hold {report_name}
      {record_number} {record_title} {record_status} {print_date} {printed_by} {page}
      {pages}, and any field of the entity as {field:location}. Words that are too long
      for the box print smaller, down to 6 pt, and are then cut.
    - image: image as a PNG, JPG, or WebP data URL up to 1 MB. When you update a print
      view, leave image out to keep the image that the box has now.
    - block: a color or a line behind the other boxes.
    - ticks: field_name of a field with choices, columns (1 to 6), tick_side (left or
      right), font_pt, bold, color. The choice of the record is ticked.
    Every box can have a fill, and a line: none, around, above, below, left, or right,
    with line_style (thin, thick, or double) and line_color. Colors are #rrggbb.

    Args:
        entity_type: Entity this print view belongs to
        name: Print view name
        blocks: Layout blocks (kind, text, field_name, x, y, w, h, page_break, design)
        report_id: Existing print view to update, including a rename. Omit to create a new print view. Use reports_rename when only the name changes.
        is_default: Use this print view when the record is printed
        paper_size: a4 or letter
        orientation: portrait or landscape
    """
    try:
        if report_id:
            blocks = _with_saved_images(report_id, blocks)
        payload = ReportWrite(
            entity_type=entity_type,
            name=name,
            is_default=is_default,
            paper_size=paper_size,
            orientation=orientation,
            blocks=[ReportBlockIn.model_validate(block) for block in blocks],
        )
    except Exception as exc:
        return {"success": False, "error": str(exc)}

    with get_db_session() as db:
        try:
            key = _require_entity(db, payload.entity_type)
            size, direction = _paper(payload)
            cleaned = _clean_blocks(db, key, payload.blocks)
        except HTTPException as exc:
            return {"success": False, "error": str(exc.detail)}

        if report_id:
            row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
            if not row:
                return {"success": False, "error": "Print view not found."}
            row.entity_type = key
            row.name = payload.name.strip()
            row.paper_size = size
            row.orientation = direction
            row.blocks = cleaned
        else:
            row = ReportLayout(
                entity_type=key,
                name=payload.name.strip(),
                is_default=False,
                paper_size=size,
                orientation=direction,
                blocks=cleaned,
            )
            db.add(row)
            db.flush()
        _apply_default(db, key, row, payload.is_default)
        db.commit()
        db.refresh(row)
        return {"success": True, "report": _answer(row)}


def reports_rename(report_id: str, name: str) -> Dict[str, Any]:
    """
    Rename an existing print view. The layout stays as it is.

    Args:
        report_id: Print view id
        name: New print view name
    """
    cleaned = (name or "").strip()
    if not cleaned:
        return {"success": False, "error": "The print view needs a name."}
    with get_db_session() as db:
        row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
        if not row:
            return {"success": False, "error": "Print view not found."}
        row.name = cleaned
        db.commit()
        db.refresh(row)
        return {"success": True, "report": _answer(row)}


def reports_delete(report_id: str) -> Dict[str, Any]:
    """
    Delete a print view.

    Args:
        report_id: Print view id
    """
    with get_db_session() as db:
        row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
        if not row:
            return {"success": False, "error": "Print view not found."}
        db.delete(row)
        db.commit()
        return {"success": True, "deleted": report_id}
