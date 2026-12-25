from sqlalchemy import Column, DateTime, Integer, String

from backend.database import Base
from backend.models.base import utc_now


class RecordNumberSeries(Base):
    """Prefix and last number used for one record type, shared by every site.

    A record type without a row here is not numbered. The next record number is the
    prefix followed by last_number + 1, and last_number then becomes that number.
    """

    __tablename__ = "record_number_series"

    entity_type = Column(String(50), primary_key=True)
    prefix = Column(String(20), nullable=False)
    last_number = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
