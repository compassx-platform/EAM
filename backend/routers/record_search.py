"""Open a record from the short ID that people read out or type."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.entity_type import EntityTypeDefinition
from backend.services.record_number_service import find_by_number

router = APIRouter(prefix="/api/record-search", tags=["Record search"])


@router.get("")
def search_records(q: str = Query("", max_length=100), db: Session = Depends(get_db)):
    """Records whose ID is q, in every record type: 'WO-1001', 'wo1001', '1001', or the long ID."""
    names = dict(db.query(EntityTypeDefinition.name, EntityTypeDefinition.display_name).all())
    matches = [
        {**record.to_dict(), "type_name": names.get(record.entity_type, record.entity_type)}
        for record in find_by_number(db, q)
    ]
    return {"query": q, "matches": sorted(matches, key=lambda match: match["type_name"].lower())}
