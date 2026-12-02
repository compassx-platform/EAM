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
        return {"success": True, "count": len(rows), "reports": [row.to_dict() for row in rows]}


def reports_get(report_id: str) -> Dict[str, Any]:
    """
    Get one print view, including paper, orientation, and blocks.

    Args:
        report_id: Print view id
    """
    with get_db_session() as db:
        row = db.query(ReportLayout).filter(ReportLayout.id == report_id).first()
        if not row:
            return {"success": False, "error": "Print view not found."}
        return {"success": True, "report": row.to_dict()}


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

    Args:
        entity_type: Entity this print view belongs to
        name: Print view name
        blocks: Layout blocks (kind, text, field_name, x, y, w, h, page_break)
        report_id: Existing print view to update, including a rename. Omit to create a new print view. Use reports_rename when only the name changes.
        is_default: Use this print view when the record is printed
        paper_size: a4 or letter
        orientation: portrait or landscape
    """
    try:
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
        return {"success": True, "report": row.to_dict()}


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
        return {"success": True, "report": row.to_dict()}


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
